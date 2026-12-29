"""Unit tests for unified WebView setup_gui model, HTTP server, and self-test."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

from adt.tools.setup_gui import SetupGuiModel, SetupGuiServer, run_self_test
from adt.sync.apply_config import build_plan_from_config
from adt.context.token_budget import estimate_tokens


class TestSetupGui(unittest.TestCase):
    """Validates SetupGuiModel state transitions, WebView API server, and self-test."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.ws_dir = Path(self.temp_dir.name)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_default_model_state(self) -> None:
        model = SetupGuiModel(workspace=str(self.ws_dir))
        self.assertEqual(model.write_mode, "append")
        self.assertEqual(model.profile_level, "strict")
        self.assertEqual(model.scope, "workspace")
        self.assertEqual(model.skip_rules, "")
        self.assertEqual(model.mcp_server_name, "ai-dev-tools")
        self.assertTrue(model.mcp_enabled)
        self.assertTrue(model.skills_enabled)
        self.assertTrue(model.git_hook_enabled)
        self.assertTrue(model.git_pre_push_enabled)
        self.assertTrue(model.tools["claude"])
        self.assertTrue(model.tools["cursor"])
        self.assertTrue(model.targets["claude_md"])

    def test_model_to_config_dict(self) -> None:
        model = SetupGuiModel(
            workspace=str(self.ws_dir),
            scope="global",
            profile_level="standard",
            write_mode="overwrite",
            skip_rules="10, 38",
            mcp_server_name="custom-mcp",
            git_hook_command="custom hook cmd",
        )
        model.targets["claude_md"] = False
        cfg = model.to_config_dict()
        self.assertEqual(cfg["version"], 1)
        self.assertEqual(cfg["scope"], "global")
        self.assertEqual(cfg["write_mode"], "overwrite")
        self.assertEqual(cfg["profile"]["level"], "standard")
        self.assertEqual(cfg["profile"]["skip_rules"], [10, 38])
        self.assertEqual(cfg["mcp"]["server_name"], "custom-mcp")
        self.assertEqual(cfg["hooks"]["command"], "custom hook cmd")
        self.assertFalse(cfg["targets"]["claude_md"])
        self.assertTrue(cfg["tools"]["claude"])

    def test_load_from_config_dict(self) -> None:
        model = SetupGuiModel(workspace=str(self.ws_dir))
        custom_cfg = {
            "scope": "global",
            "write_mode": "skip",
            "profile": {"level": "safe", "skip_rules": [12, 44]},
            "tools": {"claude": True, "cursor": False},
            "targets": {"claude_md": True, "cursorrules": False},
            "mcp": {"enabled": False, "server_name": "corp-mcp"},
            "skills": {"enabled": False, "bundle": "core"},
            "hooks": {"git_pre_commit": False, "command": "python test.py"},
        }
        model.load_from_config_dict(custom_cfg)
        self.assertEqual(model.scope, "global")
        self.assertEqual(model.write_mode, "skip")
        self.assertEqual(model.profile_level, "safe")
        self.assertEqual(model.skip_rules, "12, 44")
        self.assertFalse(model.tools["cursor"])
        self.assertFalse(model.targets["cursorrules"])
        self.assertFalse(model.mcp_enabled)
        self.assertEqual(model.mcp_server_name, "corp-mcp")
        self.assertFalse(model.skills_enabled)
        self.assertFalse(model.git_hook_enabled)
        self.assertEqual(model.git_hook_command, "python test.py")

    def test_load_presets(self) -> None:
        model = SetupGuiModel(workspace=str(self.ws_dir))
        model.load_preset("safe")
        self.assertEqual(model.profile_level, "safe")
        self.assertFalse(model.git_hook_enabled)

        model.load_preset("full")
        self.assertEqual(model.profile_level, "strict")
        self.assertTrue(model.git_hook_enabled)

    def test_calculate_plan_from_model(self) -> None:
        model = SetupGuiModel(workspace=str(self.ws_dir))
        plan = model.calculate_plan()
        self.assertEqual(plan.profile_name, "strict")
        self.assertEqual(plan.workspace_path, str(self.ws_dir.resolve()))
        self.assertGreater(len(plan.rule_actions), 0)

    def test_auto_detect_model(self) -> None:
        (self.ws_dir / ".cursor").mkdir()
        model = SetupGuiModel(workspace=str(self.ws_dir))
        reasons = model.auto_detect()
        self.assertTrue(model.tools["cursor"])
        self.assertFalse(model.tools["windsurf"])
        self.assertIn("cursor", reasons)

    def test_webview_self_test_and_endpoints(self) -> None:
        self.assertEqual(run_self_test(), 0)
        srv = SetupGuiServer(SetupGuiModel(workspace=str(self.ws_dir)))
        srv.start()
        try:
            with urllib.request.urlopen(srv.url, timeout=5.0) as css_resp:
                css_txt = css_resp.read().decode("utf-8")
                self.assertIn("--ui-accent", css_txt)
                self.assertIn(":focus-visible", css_txt)
                self.assertIn("46px", css_txt)

            bad_json_req = urllib.request.Request(
                f"{srv.url}api/preset",
                data=b"{invalid json",
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with self.assertRaises(urllib.error.HTTPError) as json_ctx:
                urllib.request.urlopen(bad_json_req, timeout=5.0)
            self.assertEqual(json_ctx.exception.code, 400)
            self.assertIn("error", json.loads(json_ctx.exception.read().decode("utf-8")))
            req = urllib.request.Request(
                f"{srv.url}api/preset",
                data=json.dumps({"name": "safe", "state": srv.model.to_state_dict()}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=5.0) as res:
                payload = json.loads(res.read().decode("utf-8"))
                self.assertEqual(payload["state"]["profile_level"], "safe")

            bad_req = urllib.request.Request(
                f"{srv.url}api/preview",
                data=json.dumps({"workspace": str(self.ws_dir / "missing_dir")}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(bad_req, timeout=5.0)
            self.assertEqual(ctx.exception.code, 400)
            err_payload = json.loads(ctx.exception.read().decode("utf-8"))
            self.assertIn("does not exist", err_payload.get("error", ""))

            with urllib.request.urlopen(srv.url, timeout=5.0) as ui_resp:
                html_txt = ui_resp.read().decode("utf-8")
                self.assertIn("AI-Dev-Tools Setup Assistant", html_txt)
                self.assertIn("155 Rules", html_txt)
                self.assertIn("role", html_txt)
                self.assertIn("tablist", html_txt)
                self.assertIn("tabpanel", html_txt)

            bad_preset_req = urllib.request.Request(
                f"{srv.url}api/preset",
                data=json.dumps({"name": "../../etc/passwd"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with self.assertRaises(urllib.error.HTTPError) as preset_ctx:
                urllib.request.urlopen(bad_preset_req, timeout=5.0)
            self.assertEqual(preset_ctx.exception.code, 400)

            csrf_req = urllib.request.Request(
                f"{srv.url}api/preset",
                data=json.dumps({"name": "safe"}).encode("utf-8"),
                headers={"Content-Type": "application/json", "Origin": "http://evil.example"},
                method="POST",
            )
            with self.assertRaises(urllib.error.HTTPError) as csrf_ctx:
                urllib.request.urlopen(csrf_req, timeout=5.0)
            self.assertEqual(csrf_ctx.exception.code, 403)

            with urllib.request.urlopen(f"{srv.url}api/state", timeout=5.0) as state_resp:
                state_payload = json.loads(state_resp.read().decode("utf-8"))
                self.assertIn("browse_available", state_payload)
                self.assertIn("gemini", state_payload["state"]["tools"])
                self.assertIn("zed", state_payload["state"]["tools"])
                self.assertIn("kiro", state_payload["state"]["tools"])
        finally:
            srv.stop()

    def test_starter_template_mode_is_compact(self) -> None:
        model = SetupGuiModel(workspace=str(self.ws_dir))
        model.tools = {"claude": True}
        plan = build_plan_from_config(model.to_config_dict(), self.ws_dir, template_name="starter")
        claude_actions = [a for a in plan.rule_actions if a.tool_key == "claude" and a.target_path.endswith("CLAUDE.md")]
        self.assertTrue(claude_actions)
        tokens = estimate_tokens(claude_actions[0].content)["tokens"]
        self.assertLessEqual(tokens, 300)

    def test_instruction_editor_diff_and_explain_endpoints(self) -> None:
        claude_file = self.ws_dir / "CLAUDE.md"
        claude_file.write_text("# Old Rules\n- Be careful.\n", encoding="utf-8")
        srv = SetupGuiServer(SetupGuiModel(workspace=str(self.ws_dir)))
        srv.start()
        try:
            with urllib.request.urlopen(f"{srv.url}api/instructions?tool=claude", timeout=5.0) as list_resp:
                list_data = json.loads(list_resp.read().decode("utf-8"))
                self.assertTrue(list_data["ok"])
                self.assertTrue(any(f["filename"] == "CLAUDE.md" and f["exists"] for f in list_data["files"]))

            read_req = urllib.request.Request(
                f"{srv.url}api/instructions/read",
                data=json.dumps({"workspace": str(self.ws_dir), "path": str(claude_file)}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(read_req, timeout=5.0) as read_resp:
                read_data = json.loads(read_resp.read().decode("utf-8"))
                self.assertIn("Old Rules", read_data["content"])

            save_req = urllib.request.Request(
                f"{srv.url}api/instructions/save",
                data=json.dumps({"workspace": str(self.ws_dir), "path": str(claude_file), "content": "# New Rules\n- Plan first.\n"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(save_req, timeout=5.0) as save_resp:
                save_data = json.loads(save_resp.read().decode("utf-8"))
                self.assertTrue(save_data["ok"])
                self.assertIn("New Rules", claude_file.read_text(encoding="utf-8"))

            diff_req = urllib.request.Request(
                f"{srv.url}api/diff",
                data=json.dumps({"workspace": str(self.ws_dir), "kind": "template", "path": str(claude_file)}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(diff_req, timeout=5.0) as diff_resp:
                diff_data = json.loads(diff_resp.read().decode("utf-8"))
                self.assertTrue(diff_data["ok"])
                self.assertFalse(diff_data["diff"]["identical"])

            with urllib.request.urlopen(f"{srv.url}api/explain", timeout=5.0) as exp_resp:
                exp_data = json.loads(exp_resp.read().decode("utf-8"))
                self.assertTrue(exp_data["ok"])
                self.assertGreaterEqual(len(exp_data["explanation"]["behavior_cards"]), 4)
        finally:
            srv.stop()


if __name__ == "__main__":
    unittest.main()
