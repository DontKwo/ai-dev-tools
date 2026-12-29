"""Tests for AI instruction discovery, safe editing, diff engine, and plain-English explainer."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from adt.cli.main import main as adt_main
from adt.tools.instruction_inspector import (
    compute_diff_payload,
    discover_instruction_files,
    explain_ai_setup,
    main as inspect_main,
    read_instruction_file,
    restore_instruction_backup,
    save_instruction_file,
)


class TestInstructionInspector(unittest.TestCase):
    """Verify discovery by AI assistant, safe edit/backup/restore, diffing, and plain summary."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="adt-inspect-test-")
        self.base = Path(self.tmp.name).resolve()
        self.ws = self.base / "workspace"
        self.home = self.base / "home"
        self.plan_dir = self.base / "plans"
        self.ws.mkdir(parents=True)
        self.home.mkdir(parents=True)
        self.plan_dir.mkdir(parents=True)
        (self.ws / "CLAUDE.md").write_text("# Custom Claude Rules\n- Always write tests.\n", encoding="utf-8")
        (self.home / ".gemini" / "antigravity" / "rules").mkdir(parents=True)
        (self.home / ".gemini" / "antigravity" / "rules" / "user_rules.md").write_text(
            "# Style\n- Use adt plan init first.\n", encoding="utf-8"
        )
        (self.ws / ".aitools.toml").write_text('[linter]\nprofile = "standard"\ndisable = [24]\n', encoding="utf-8")
        (self.ws / "linter_custom.yaml").write_text("remove:\n  - pattern: secret_word\n", encoding="utf-8")
        self._orig_plan_env = os.environ.get("ADT_PLAN_DIR")
        os.environ["ADT_PLAN_DIR"] = str(self.plan_dir)

    def tearDown(self) -> None:
        if self._orig_plan_env is None:
            os.environ.pop("ADT_PLAN_DIR", None)
        else:
            os.environ["ADT_PLAN_DIR"] = self._orig_plan_env
        self.tmp.cleanup()

    def test_discover_and_filter_by_tool(self) -> None:
        with patch("adt.tools.instruction_inspector.get_user_home", return_value=self.home), \
             patch("adt.sync.configure_registry.get_user_home", return_value=self.home):
            claude_files = discover_instruction_files(self.ws, tool_filter="claude")
            self.assertTrue(any(f["exists"] and f["filename"] == "CLAUDE.md" and f["scope"] == "workspace" for f in claude_files))
            self.assertTrue(all(f["tool_key"] == "claude" for f in claude_files))

            agy_files = discover_instruction_files(self.ws, tool_filter="antigravity", existing_only=True)
            self.assertEqual(len(agy_files), 1)
            self.assertEqual(agy_files[0]["scope"], "global")

    def test_read_save_backup_restore_and_path_guard(self) -> None:
        with patch("adt.tools.instruction_inspector.get_user_home", return_value=self.home), \
             patch("adt.sync.configure_registry.get_user_home", return_value=self.home):
            target = str(self.ws / "CLAUDE.md")
            read_res = read_instruction_file(target, self.ws)
            self.assertTrue(read_res["exists"])
            self.assertIn("Custom Claude Rules", read_res["content"])

            save_res = save_instruction_file(target, "# Updated Rules\n- Work sequentially.\n", self.ws)
            self.assertTrue(save_res["ok"])
            self.assertIsNotNone(save_res["backup_path"])
            self.assertTrue(Path(save_res["backup_path"]).is_file())
            self.assertIn("Updated Rules", (self.ws / "CLAUDE.md").read_text(encoding="utf-8"))

            restore_res = restore_instruction_backup(target, self.ws)
            self.assertTrue(restore_res["ok"])
            self.assertIn("Custom Claude Rules", (self.ws / "CLAUDE.md").read_text(encoding="utf-8"))

            # Arbitrary path outside known instruction targets must be rejected
            with self.assertRaises(ValueError):
                save_instruction_file(str(self.ws / "random_secret.py"), "oops", self.ws)

    def test_diff_templates_custom_rules_and_profile(self) -> None:
        with patch("adt.tools.instruction_inspector.get_user_home", return_value=self.home), \
             patch("adt.sync.configure_registry.get_user_home", return_value=self.home):
            tpl_diff = compute_diff_payload(self.ws, "template", target_path=str(self.ws / "CLAUDE.md"))
            self.assertFalse(tpl_diff["identical"])
            self.assertGreater(tpl_diff["stats"]["removed"] + tpl_diff["stats"]["added"], 0)

            custom_diff = compute_diff_payload(self.ws, "linter_custom")
            self.assertFalse(custom_diff["identical"])
            self.assertEqual(custom_diff["custom_summary"]["remove_count"], 1)

            profile_diff = compute_diff_payload(self.ws, "profile_rules")
            self.assertGreater(len(profile_diff["rule_breakdown"]), 10)
            states_by_code = {r["code"]: r["state"] for r in profile_diff["rule_breakdown"]}
            self.assertEqual(states_by_code.get(24), "disabled_by_you")

    def test_plain_english_explainer_and_cli(self) -> None:
        with patch("adt.tools.instruction_inspector.get_user_home", return_value=self.home), \
             patch("adt.sync.configure_registry.get_user_home", return_value=self.home), \
             patch("adt.sync.mcp_registry.get_user_home", return_value=self.home), \
             patch("adt.sync.skills_manager.get_user_home", return_value=self.home):
            summary = explain_ai_setup(self.ws)
            self.assertEqual(summary["profile"], "standard")
            self.assertGreaterEqual(len(summary["behavior_cards"]), 4)
            by_key = {a["tool_key"]: a for a in summary["assistants"]}
            self.assertEqual(by_key["claude"]["status_kind"], "workspace")
            self.assertEqual(by_key["antigravity"]["status_kind"], "global")

        self.assertEqual(adt_main(["inspect", "summary", "--workspace", str(self.ws)]), 0)
        self.assertEqual(inspect_main(["diff", "--workspace", str(self.ws), "--kind", "linter_custom"]), 0)


if __name__ == "__main__":
    unittest.main()
