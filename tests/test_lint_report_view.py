"""Unit tests for scripts/lint_report_view.py and adt lint view output."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from io import StringIO
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.lint_report_view import (
    format_github_annotations,
    format_markdown_summary,
    format_sarif,
    format_text_summary,
    parse_report_text,
    run_lint_with_view,
)


class TestLintReportView(unittest.TestCase):
    """Verify lint report summarization and temporary report cleanup."""

    def test_parse_report_and_formatters(self) -> None:
        raw = "\n".join(
            [
                "Total violations: 2",
                "app/main.py:12 -> code=15 Comparison to None",
                "app/ui.py:44 -> Rule 23 Avoid hardcoded color",
            ]
        )
        parsed = parse_report_text(raw)
        self.assertEqual(parsed["total"], 2)
        self.assertEqual(parsed["files"], ["app/main.py", "app/ui.py"])
        self.assertEqual(parsed["rule_counts"], {"15": 1, "23": 1})

        text = format_text_summary(parsed)
        self.assertIn("app/main.py:12", text)
        self.assertIn("[Rule 15]", text)

        md = format_markdown_summary(parsed)
        self.assertIn("| `app/ui.py` | 44 | Rule 23 |", md)

        anns = format_github_annotations(parsed)
        self.assertEqual(len(anns), 2)
        self.assertTrue(anns[0].startswith("::error file=app/main.py,line=12::Rule 15:"))

    def test_run_lint_with_view_on_failing_and_clean_file(self) -> None:
        with tempfile.TemporaryDirectory(prefix="adt-lint-view-test-") as temp_dir:
            ws = Path(temp_dir)
            bad = ws / "bad.py"
            bad.write_text('"""Doc."""\n\ndef f(x: object) -> bool:\n    return x == None\n', encoding="utf-8")

            summary_path = ws / "gh_summary.md"
            buf = StringIO()
            with (
                patch.dict(os.environ, {"GITHUB_ACTIONS": "true", "GITHUB_STEP_SUMMARY": str(summary_path)}),
                patch("sys.stdout", buf),
            ):
                rc = run_lint_with_view([str(bad), "--level", "strict", "--no-ruff", "--no-cache"])

            self.assertEqual(rc, 1)
            output = buf.getvalue()
            self.assertNotIn("Report written to", output)
            self.assertIn("Lint Summary:", output)
            self.assertIn("::error file=", output)
            self.assertTrue(summary_path.is_file())
            self.assertIn("Rule 15", summary_path.read_text(encoding="utf-8"))
            self.assertEqual(list(ws.glob("lint_report*.txt")), [])

            good = ws / "good.py"
            good.write_text('"""Doc."""\n\ndef add_one(value: int) -> int:\n    return value + 1\n', encoding="utf-8")
            clean_buf = StringIO()
            with patch("sys.stdout", clean_buf):
                clean_rc = run_lint_with_view([str(good), "--level", "strict", "--no-ruff", "--no-cache"])
            self.assertEqual(clean_rc, 0)
            self.assertIn("None. Lint clean.", clean_buf.getvalue())

    def test_format_sarif_and_cli_sarif_output(self) -> None:
        sample = (
            "Total violations: 1\n"
            "app/main.py:12 -> code=15 Use 'is None'\n"
        )
        items = parse_report_text(sample)
        sarif_doc = format_sarif(items)
        self.assertEqual(sarif_doc["version"], "2.1.0")
        self.assertEqual(len(sarif_doc["runs"]), 1)
        rules = sarif_doc["runs"][0]["tool"]["driver"]["rules"]
        results = sarif_doc["runs"][0]["results"]
        self.assertIn("ADT015", {rule["id"] for rule in rules})
        self.assertEqual(results[0]["ruleId"], "ADT015")
        self.assertEqual(results[0]["locations"][0]["physicalLocation"]["artifactLocation"]["uri"], "app/main.py")
        self.assertEqual(results[0]["locations"][0]["physicalLocation"]["region"]["startLine"], 12)

        with tempfile.TemporaryDirectory(prefix="adt-lint-sarif-") as temp_dir:
            ws = Path(temp_dir)
            bad = ws / "bad.py"
            bad.write_text('"""Doc."""\n\ndef f(x: object) -> bool:\n    return x == None\n', encoding="utf-8")
            sarif_out = ws / "out.sarif"
            buf = StringIO()
            with patch("sys.stdout", buf):
                rc = run_lint_with_view([str(bad), "--level", "strict", "--no-ruff", "--no-cache", "--format", "sarif", "--sarif-out", str(sarif_out)])
            self.assertEqual(rc, 1)
            parsed = json.loads(buf.getvalue())
            self.assertEqual(parsed["version"], "2.1.0")
            self.assertTrue(sarif_out.is_file())
            self.assertEqual(json.loads(sarif_out.read_text(encoding="utf-8"))["version"], "2.1.0")


if __name__ == "__main__":
    unittest.main()
