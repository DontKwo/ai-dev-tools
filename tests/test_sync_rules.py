import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from adt.sync.sync_rules import (
    get_rule_targets,
    find_most_recent_source,
    expand_template_variables,
    sync_rules,

)

class TestSyncRules(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.mkdtemp()
        self.ws = Path(self.temp_dir) / "workspace"
        self.ws.mkdir()
        self.home = Path(self.temp_dir) / "home"
        self.home.mkdir()

    def tearDown(self) -> None:
        shutil.rmtree(self.temp_dir)

    @patch("adt.sync.sync_rules.get_user_home")
    def test_get_rule_targets(self, mock_home: MagicMock) -> None:
        mock_home.return_value = self.home
        targets = get_rule_targets(self.ws)

        # Verify supported tools
        self.assertIn("claude", targets)
        self.assertIn("antigravity", targets)
        self.assertIn("cursor", targets)
        self.assertIn("cline", targets)
        self.assertIn("codex", targets)
        self.assertIn("windsurf", targets)
        self.assertIn("copilot", targets)
        self.assertIn("aider", targets)
        self.assertIn("gemini", targets)
        self.assertIn("zed", targets)
        self.assertIn("kiro", targets)

        # Verify global vs workspace split for claude and adapter paths
        self.assertEqual(targets["claude"][0], self.home / ".claude" / "CLAUDE.md")
        self.assertEqual(targets["claude"][1], self.ws / "CLAUDE.md")
        self.assertIn(self.ws / ".rules", targets["zed"])
        self.assertIn(self.ws / ".kiro" / "steering" / "ai-dev-tools.md", targets["kiro"])

    @patch("adt.sync.sync_rules.get_user_home")
    def test_global_sync_keeps_personal_rules_and_skips_projects(self, mock_home: MagicMock) -> None:
        mock_home.return_value = self.home
        source = self.ws / "canonical.md"
        source.write_text("Canonical rules\n", encoding="utf-8")
        project = self.ws / "AGENTS.md"
        project.write_text("Project-specific rules\n", encoding="utf-8")
        personal = self.home / "AGENTS.md"
        personal.write_text("Personal rule\n", encoding="utf-8")
        (self.home / ".pi").mkdir()
        (self.home / ".codex").mkdir()
        with patch.dict(os.environ, {"CODEX_HOME": "", "CLAUDE_CONFIG_DIR": ""}):
            self.assertEqual(sync_rules(source, self.ws, True, global_only=True), 0)
            self.assertFalse((self.home / ".pi" / "agent").exists())
            self.assertEqual(sync_rules(source, self.ws, False, global_only=True), 0)
            self.assertEqual(sync_rules(source, self.ws, False, global_only=True), 0)
        for path in (personal, self.home / ".pi" / "agent" / "AGENTS.md", self.home / ".codex" / "AGENTS.md"):
            text = path.read_text(encoding="utf-8")
            self.assertEqual(text.count("Personal rule"), 1)
            self.assertEqual(text.count("Canonical rules"), 1)
        self.assertEqual(project.read_text(encoding="utf-8"), "Project-specific rules\n")

    def test_find_most_recent_source(self) -> None:
        file1 = self.ws / "file1.md"
        file2 = self.ws / "file2.md"
        file1.write_text("1")
        file2.write_text("2")

        # Set mtime to make file2 newer
        os.utime(file1, (1000, 1000))
        os.utime(file2, (2000, 2000))

        targets = {"tool1": [file1, file2]}
        recent = find_most_recent_source(targets)
        self.assertEqual(recent, file2)

        # Test empty targets
        targets_empty: dict[str, list[Path]] = {"tool1": [self.ws / "nonexistent.md"]}
        self.assertIsNone(find_most_recent_source(targets_empty))

    def test_expand_template_variables(self) -> None:
        content = "{{LINTER_COMMAND}} {{ENGINEERING_RULES_PATH}} {{PYTHON_RULES_PATH}} <project_root>"
        expanded = expand_template_variables(content)

        self.assertNotIn("{{LINTER_COMMAND}}", expanded)
        self.assertNotIn("{{ENGINEERING_RULES_PATH}}", expanded)
        self.assertNotIn("{{PYTHON_RULES_PATH}}", expanded)
        self.assertNotIn("<project_root>", expanded)
        self.assertIn(".", expanded)
        self.assertTrue("ai_linter.py" in expanded)

    @patch("adt.sync.sync_rules.get_rule_targets")
    def test_sync_rules_dry_run(self, mock_targets: MagicMock) -> None:
        source_file = self.ws / "source.md"
        source_file.write_text("Hello World", encoding="utf-8")

        target_file = self.ws / "target.md"
        mock_targets.return_value = {"tool1": [target_file]}

        # Run dry run
        exit_code = sync_rules(source_file, self.ws, True)
        self.assertEqual(exit_code, 0)
        self.assertFalse(target_file.exists())

    @patch("adt.sync.sync_rules.get_rule_targets")
    def test_sync_rules_write(self, mock_targets: MagicMock) -> None:
        source_file = self.ws / "source.md"
        source_file.write_text("Hello World", encoding="utf-8")

        target_file = self.ws / "target.md"
        mock_targets.return_value = {"tool1": [target_file]}

        # Run write
        exit_code = sync_rules(source_file, self.ws, False)
        self.assertEqual(exit_code, 0)
        self.assertTrue(target_file.exists())
        self.assertEqual(target_file.read_text(encoding="utf-8"), "Hello World")

    @patch("adt.sync.sync_rules.get_rule_targets")
    def test_sync_rules_no_source(self, mock_targets: MagicMock) -> None:
        mock_targets.return_value = {"tool1": [self.ws / "target.md"]}

        with patch("adt.sync.sync_rules.TEMPLATE_PATH", Path(self.temp_dir) / "nonexistent.md"):
            with patch("adt.sync.sync_rules.find_most_recent_source", return_value=None):
                exit_code = sync_rules(None, self.ws, False)
                self.assertEqual(exit_code, 1)

    @patch("adt.sync.sync_rules.get_user_home")
    def test_sync_propagates_repo_triage_rule(self, mock_home: MagicMock) -> None:
        mock_home.return_value = self.home
        targets = get_rule_targets(self.ws)
        all_paths = [p for paths in targets.values() for p in paths]
        for dest in all_paths:
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text("# Old rules\n", encoding="utf-8")

        exit_code = sync_rules(None, self.ws, False)
        self.assertEqual(exit_code, 0)
        for dest in all_paths:
            text = dest.read_text(encoding="utf-8")
            self.assertIn("# Repo Triage", text, f"Missing Repo Triage heading in {dest}")
            self.assertIn("invoke `repo-triage` BEFORE changing anything", text, f"Missing directive in {dest}")

if __name__ == "__main__":
    unittest.main()
