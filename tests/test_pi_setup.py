"""Pi setup integration tests exercising isolated home directories."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from adt.cli.pi import _wrapper, install_pi


class TestPiSetup(unittest.TestCase):
    """Exercise Pi setup across isolated home directories and wrappers."""

    def test_profile_setup_scopes_changes_to_pi_and_preserves_preferences(self) -> None:
        """Repeat setup with custom Pi files and verify other agent profiles by bytes."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            home = tmp_path / "home"
            agent = home / ".pi" / "agent"
            account = home / ".pi" / "accounts" / "profile"
            second_account = account.with_name("second")
            for directory in (agent, account, second_account):
                directory.mkdir(parents=True)
                (directory / "settings.json").write_text(
                    '{"defaultThinkingLevel":"low","theme":"light","extensions":["./custom.ts"]}',
                    encoding="utf-8",
                )
                (directory / "mcp.json").write_text('{"mcpServers":{"custom":{"command":"native"}}}', encoding="utf-8")
                (directory / "keybindings.json").write_text(
                    '{"app.clipboard.pasteImage":"ctrl+v","app.exit":"alt+q"}', encoding="utf-8"
                )
            (agent / "APPEND_SYSTEM.md").write_text("My Pi instructions\n", encoding="utf-8")
            outsiders = [home / ".codex" / "config.toml", home / ".gemini" / "settings.json", home / ".claude.json"]
            for path in outsiders:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"User-owned settings")

            install_pi(home, account, profile_only=True)
            install_pi(home, account, profile_only=True)

            self.assertTrue(all(path.read_bytes() == b"User-owned settings" for path in outsiders))
            self.assertTrue((home / ".pi" / "adt" / "skills" / "continue" / "SKILL.md").is_file())
            extension = home / ".pi" / "adt" / "continue-command.ts"
            self.assertTrue(extension.is_file())
            for directory in (agent, account, second_account):
                config = json.loads((directory / "settings.json").read_text(encoding="utf-8"))
                self.assertEqual(config["defaultThinkingLevel"], "low")
                self.assertEqual(config["theme"], "light")
                self.assertEqual(config["quietStartup"], "header")
                self.assertIs(config["fullscreenCopyOnSelect"], False)
                self.assertIs(config["showHardwareCursor"], True)
                self.assertIs(config["enableSkillCommands"], True)
                self.assertEqual(
                    json.loads((directory / "keybindings.json").read_text(encoding="utf-8")),
                    {
                        "app.clipboard.pasteImage": "ctrl+shift+v",
                        "tui.input.copy": "ctrl+shift+c",
                        "app.message.copy": "ctrl+shift+c",
                        "app.exit": "alt+q",
                        "tui.editor.undo": "ctrl+shift+z",
                        "app.suspend": [],
                    },
                )
                self.assertEqual(config["skills"], [str(home / ".pi" / "adt" / "skills")])
                self.assertEqual(config["extensions"], ["./custom.ts", str(extension)])
                self.assertEqual(
                    set(json.loads((directory / "mcp.json").read_text(encoding="utf-8"))["mcpServers"]),
                    {"ai-dev-tools", "custom"},
                )
            merged = (agent / "APPEND_SYSTEM.md").read_text(encoding="utf-8")
            self.assertTrue(merged.startswith("My Pi instructions\n"))
            self.assertEqual(merged.count("BEGIN AI-DEV-TOOLS PI"), 1)

    def test_profile_setup_keeps_invalid_config_in_place(self) -> None:
        """Fail visibly when the existing Pi preferences cannot be parsed."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            agent = tmp_path / ".pi" / "agent"
            agent.mkdir(parents=True)
            config = agent / "settings.json"
            config.write_text("broken", encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "Expecting value"):
                install_pi(tmp_path, agent, profile_only=True)

            self.assertEqual(config.read_text(encoding="utf-8"), "broken")

    def test_profile_setup_prunes_stale_temp_adt_paths_and_avoids_shared_collisions(self) -> None:
        """Prune stale sandbox .pi/adt entries and skip skills already in ~/.agents/skills."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            home = tmp_path / "home"
            account = home / ".pi" / "accounts" / "profile"
            shared_skill = home / ".agents" / "skills" / "continue"
            shared_skill.mkdir(parents=True)
            (shared_skill / "SKILL.md").write_text("---\nname: continue\ndescription: shared\n---\n", encoding="utf-8")
            account.mkdir(parents=True)
            stale_skill = str(tmp_path / "Temp" / "agent-launcher-agy-O31iBR" / ".pi" / "adt" / "skills")
            stale_ext = str(tmp_path / "Temp" / "agent-launcher-agy-O31iBR" / ".pi" / "adt" / "continue-command.ts")
            (account / "settings.json").write_text(
                json.dumps({"skills": ["./custom-skill", stale_skill], "extensions": ["./custom.ts", stale_ext]}),
                encoding="utf-8",
            )

            install_pi(home, account, profile_only=True)

            config = json.loads((account / "settings.json").read_text(encoding="utf-8"))
            self.assertNotIn(stale_skill, config["skills"])
            self.assertIn("./custom-skill", config["skills"])
            self.assertNotIn(str(home / ".pi" / "adt" / "skills"), config["skills"])
            self.assertNotIn(str(home / ".pi" / "adt" / "skills" / "continue"), config["skills"])
            self.assertEqual(config["extensions"], ["./custom.ts", str(home / ".pi" / "adt" / "continue-command.ts")])

    def test_profile_setup_rejects_sandbox_home(self) -> None:
        """Refuse to write persistent Pi config when home is an agy sandbox dir."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            sandbox = tmp_path / "agent-launcher-agy-O31iBR"
            sandbox.mkdir()
            with self.assertRaisesRegex(ValueError, "temporary agent-launcher sandbox"):
                install_pi(sandbox, tmp_path / "agent", profile_only=True)

    @unittest.skipIf(os.name != "nt" or not shutil.which("node"), "Requires the Windows batch launcher and Node.js")
    def test_windows_wrapper_replacement_during_run_does_not_restart_pi(self) -> None:
        """The active batch command runs once when setup replaces its wrapper."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            wrapper = tmp_path / "pi.cmd"
            sentry = tmp_path / "started"
            finish = tmp_path / "finish"
            original = tmp_path / "original.js"
            replacement = tmp_path / "replacement.js"
            original.write_text(
                'const fs = require("node:fs"); fs.writeFileSync(process.argv[4], "started"); '
                'const timer = setInterval(() => { if (fs.existsSync(process.argv[5])) { clearInterval(timer); process.exitCode = 7; } }, 20);',
                encoding="utf-8",
            )
            replacement.write_text("process.exitCode = 42;\n", encoding="utf-8")
            node = shutil.which("node")
            self.assertIsNotNone(node)
            assert node is not None
            _wrapper(wrapper, node, tmp_path, original)
            with subprocess.Popen(
                ["cmd.exe", "/d", "/c", wrapper.name, "-b", sentry.name, finish.name],
                cwd=tmp_path,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
            ) as launched:
                try:
                    deadline = time.monotonic() + 30
                    while not sentry.exists() and launched.poll() is None and time.monotonic() < deadline:
                        time.sleep(0.05)
                    if not sentry.exists():
                        out = launched.stdout.read() if launched.poll() is not None and launched.stdout else ""
                        self.fail(f"sentry missing (poll={launched.poll()}, out={out!r})")
                    _wrapper(wrapper, node, tmp_path, replacement)
                    finish.touch()
                    self.assertEqual(launched.wait(timeout=30), 7)
                finally:
                    if launched.poll() is None:
                        finish.touch()
                        launched.wait(timeout=30)
