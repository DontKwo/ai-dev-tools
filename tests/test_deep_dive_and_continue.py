#!/usr/bin/env python3
"""Unit tests for deep_dive.py and continue_work.py CLI tools."""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from adt.triage.continue_work import RESUME_DIRECTIVE, collect_recovery_state, format_recovery_markdown
from adt.triage.deep_dive import collect_survey, format_markdown_report


class TestDeepDiveAndContinue(unittest.TestCase):
    """Verify deep-dive workspace surveys and cutoff recovery state reporting."""

    def setUp(self) -> None:
        self.temp_dir = Path(tempfile.mkdtemp(prefix="test_dd_cont_"))
        (self.temp_dir / "scripts").mkdir()
        (self.temp_dir / "tests").mkdir()
        (self.temp_dir / "scripts" / "worker.py").write_text(
            "def run_job() -> None:\n    try:\n        x = 1\n    except Exception:\n        pass\n",
            encoding="utf-8",
        )
        (self.temp_dir / "scripts" / "orphan.py").write_text(
            "def helper(value: int) -> int:\n    return value + 1\n",
            encoding="utf-8",
        )
        (self.temp_dir / "tests" / "test_worker.py").write_text(
            "import unittest\nclass T(unittest.TestCase):\n    def test_ok(self) -> None:\n        self.assertTrue(True)\n",
            encoding="utf-8",
        )

    def tearDown(self) -> None:
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_collect_survey_finds_hotspots_and_scaffolds(self) -> None:
        data = collect_survey(self.temp_dir, topic="Audit core")
        self.assertEqual(data["topic"], "Audit core")
        self.assertGreaterEqual(data["total_files"], 3)
        self.assertEqual(data["source_code_files"], 2)
        self.assertEqual(data["test_files"], 1)
        self.assertEqual(data["error_handling_hotspots"][0]["file"], "scripts/worker.py")

        md = format_markdown_report(data, include_scaffold=True)
        self.assertIn("## 1. Empirical Codebase Snapshot", md)
        self.assertIn("## 5. Implementation Plan & Verification Matrix", md)

    def test_continue_work_collects_dirty_files_and_directive(self) -> None:
        subprocess.run(["git", "init"], cwd=str(self.temp_dir), capture_output=True, check=False)
        (self.temp_dir / "scripts" / "lint_report_tmp.txt").write_text("Rule 11 line 1\n", encoding="utf-8")
        (self.temp_dir / ".ai_checkpoints" / "snap_1").mkdir(parents=True)

        state = collect_recovery_state(self.temp_dir, plan_summary="Complete audit")
        self.assertEqual(state["directive"], RESUME_DIRECTIVE)
        self.assertEqual(state["plan_summary"], "Complete audit")
        self.assertIn("scripts/lint_report_tmp.txt", state["pending_lint_reports"])
        self.assertEqual(state["checkpoints"], ["snap_1"])
        self.assertGreater(len(state["dirty_files"]), 0)

        md = format_recovery_markdown(state)
        self.assertIn(RESUME_DIRECTIVE, md)
        self.assertIn("Pending Lint Reports", md)

    def test_continue_accepts_a_report_in_the_external_report_directory(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            reports = Path(directory).resolve()
            external = reports / f"lint_report_{self.temp_dir.name}.txt"
            external.touch()
            with patch("adt.triage.continue_work.get_report_dir", return_value=reports):
                snapshot = collect_recovery_state(self.temp_dir)
            self.assertEqual(snapshot["pending_lint_reports"], [external.as_posix()])

    def test_cli_json_outputs_for_deep_dive_and_continue(self) -> None:
        dd_res = subprocess.run(
            ["uv", "run", "--no-project", "python", "-m", "adt.cli.main", "deep-dive", str(self.temp_dir), "--json"],
            capture_output=True,
            text=True,
            check=False,
            env={**__import__("os").environ, "PYTHONPATH": str(Path(__file__).resolve().parent.parent / "src")},
        )
        self.assertEqual(dd_res.returncode, 0, dd_res.stderr)
        dd_payload = json.loads(dd_res.stdout)
        self.assertIn("total_files", dd_payload)

        ct_res = subprocess.run(
            ["uv", "run", "--no-project", "python", "-m", "adt.cli.main", "continue", str(self.temp_dir), "--json"],
            capture_output=True,
            text=True,
            check=False,
            env={**__import__("os").environ, "PYTHONPATH": str(Path(__file__).resolve().parent.parent / "src")},
        )
        self.assertEqual(ct_res.returncode, 0, ct_res.stderr)
        ct_payload = json.loads(ct_res.stdout)
        self.assertEqual(ct_payload["directive"], RESUME_DIRECTIVE)


if __name__ == "__main__":
    unittest.main()
