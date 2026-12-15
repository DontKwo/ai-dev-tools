"""Unit tests for non-interactive safety and exit codes in scripts/doctor.py."""

from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import MagicMock, patch

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts import doctor


class TestDoctorNonInteractive(unittest.TestCase):
    """Verify doctor prompt defaults, non-TTY safety, and return codes."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="adt-doctor-ni-")
        self.home = Path(self.tmp.name).resolve()
        self.claude_cfg = self.home / ".claude" / "CLAUDE.md"
        self.claude_cfg.parent.mkdir(parents=True, exist_ok=True)
        self.claude_cfg.write_text(
            "# Old\nRun python /nonexistent/old/ai_linter.py before commit.\n",
            encoding="utf-8",
        )

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _run_with_home(
        self,
        *,
        auto_heal: bool = False,
        isatty: bool = False,
        input_side_effect: object = None,
    ) -> tuple[int, str]:
        buf = io.StringIO()
        fake_stdin = MagicMock()
        fake_stdin.isatty.return_value = isatty

        with (
            patch("scripts.doctor.get_user_home", return_value=self.home),
            patch("scripts.doctor.get_all_config_paths", return_value=[("Claude Code", self.claude_cfg)]),
            patch("scripts.doctor.check_installed_skills", return_value={}),
            patch("scripts.doctor.check_ci_workflows", return_value={"has_workflows": False, "warnings": [], "ok": []}),
            patch("scripts.doctor.check_git_tracking", return_value={"has_git": False, "is_repo": False, "has_tracking": False, "branch": ""}),
            patch("sys.stdin", fake_stdin),
            redirect_stdout(buf),
        ):
            if input_side_effect is not None:
                with patch("builtins.input", side_effect=input_side_effect):
                    code = doctor.run_diagnostics(auto_heal=auto_heal)
            else:
                with patch("builtins.input", side_effect=AssertionError("input() must not be called when non-TTY")):
                    code = doctor.run_diagnostics(auto_heal=auto_heal)
        return code, buf.getvalue()

    def test_nontty_skips_prompt_and_leaves_file_untouched(self) -> None:
        original = self.claude_cfg.read_text(encoding="utf-8")
        code, output = self._run_with_home(auto_heal=False, isatty=False)
        self.assertEqual(code, 1)
        self.assertEqual(self.claude_cfg.read_text(encoding="utf-8"), original)
        self.assertIn("Non-interactive stdin detected", output)

    def test_tty_empty_answer_defaults_to_no(self) -> None:
        original = self.claude_cfg.read_text(encoding="utf-8")
        prompts: list[str] = []

        def fake_input(prompt: str) -> str:
            prompts.append(prompt)
            return ""

        code, _ = self._run_with_home(auto_heal=False, isatty=True, input_side_effect=fake_input)
        self.assertEqual(code, 1)
        self.assertEqual(len(prompts), 1)
        self.assertIn("[y/N]", prompts[0])
        self.assertEqual(self.claude_cfg.read_text(encoding="utf-8"), original)

    def test_tty_eof_defaults_to_no(self) -> None:
        original = self.claude_cfg.read_text(encoding="utf-8")
        code, _ = self._run_with_home(auto_heal=False, isatty=True, input_side_effect=EOFError)
        self.assertEqual(code, 1)
        self.assertEqual(self.claude_cfg.read_text(encoding="utf-8"), original)

    def test_auto_heal_repairs_without_prompt_and_returns_zero(self) -> None:
        code, _ = self._run_with_home(auto_heal=True, isatty=False)
        self.assertEqual(code, 0)
        healed = self.claude_cfg.read_text(encoding="utf-8")
        self.assertIn("ai_linter.py", healed)
        self.assertNotIn("/nonexistent/old/ai_linter.py", healed)

    def test_healthy_home_returns_zero(self) -> None:
        self.claude_cfg.unlink()
        buf = io.StringIO()
        fake_stdin = MagicMock()
        fake_stdin.isatty.return_value = False
        with (
            patch("scripts.doctor.get_user_home", return_value=self.home),
            patch("scripts.doctor.get_all_config_paths", return_value=[("Claude Code", self.claude_cfg)]),
            patch("scripts.doctor.check_installed_skills", return_value={}),
            patch("scripts.doctor.check_ci_workflows", return_value={"has_workflows": False, "warnings": [], "ok": []}),
            patch("scripts.doctor.check_git_tracking", return_value={"has_git": False, "is_repo": False, "has_tracking": False, "branch": ""}),
            patch("sys.stdin", fake_stdin),
            redirect_stdout(buf),
        ):
            code = doctor.run_diagnostics()
        self.assertEqual(code, 0)


if __name__ == "__main__":
    unittest.main()
