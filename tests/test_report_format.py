"""Unit tests for token-efficient dictionary-interned report formatting."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from adt.linter.catalog import LEGEND
from adt.linter.report_view import format_sarif, parse_report_text
from adt.report_format import compact_path, format_keyed_findings, format_lint_report


class TestReportFormat(unittest.TestCase):
    """Verify dictionary-interned lint and CLI reports shrink output and round-trip cleanly."""

    def test_lint_report_interns_paths_and_roundtrips(self) -> None:
        with tempfile.TemporaryDirectory(prefix="adt-fmt-") as temp_dir:
            root = Path(temp_dir).resolve()
            file_a = root / "src" / "deeply" / "nested" / "module_alpha.py"
            file_b = root / "src" / "deeply" / "nested" / "module_beta.py"
            violations = [
                (file_a, 10, 15),
                (file_a, 24, 15),
                (file_a, 30, 25),
                (file_b, 8, 15),
                (file_b, 14, 15),
            ]
            compact = format_lint_report(violations, root=root, legend=LEGEND)
            expanded = format_lint_report(violations, root=root, legend=LEGEND, verbose=True)

            self.assertLess(len(compact), len(expanded))
            self.assertIn("FILES", compact)
            self.assertIn("F1 = src/deeply/nested/module_alpha.py", compact)
            self.assertIn("F2 = src/deeply/nested/module_beta.py", compact)
            self.assertEqual(compact.count("module_alpha.py"), 1)
            self.assertIn("F1: 15@10,24 25@30", compact)
            self.assertIn("F2: 15@8,14", compact)

            parsed = parse_report_text(compact)
            self.assertEqual(parsed["total"], 5)
            self.assertEqual(parsed["rule_counts"], {"15": 4, "25": 1})
            self.assertEqual(
                parsed["files"],
                ["src/deeply/nested/module_alpha.py", "src/deeply/nested/module_beta.py"],
            )

            sarif = format_sarif(parsed, base_dir=root)
            self.assertEqual(len(sarif["runs"][0]["results"]), 5)

    def test_keyed_findings_interns_repeated_messages_and_files(self) -> None:
        with tempfile.TemporaryDirectory(prefix="adt-keys-") as temp_dir:
            root = Path(temp_dir).resolve()
            fpath = root / "app" / "handlers" / "very_long_handler_name.py"
            msg = "Variable name 'tmp' is non-descriptive or generic."
            rows = [
                (fpath, 12, "tmp", msg),
                (fpath, 44, "tmp", msg),
                (fpath, 91, "foo", "Variable name 'foo' is too short or vague."),
            ]
            out = format_keyed_findings(rows, root=root, header="Findings: 3")
            self.assertEqual(out.count("very_long_handler_name.py"), 1)
            self.assertEqual(out.count(msg), 1)
            self.assertIn("DICT", out)
            self.assertIn("D1 = ", out)
            self.assertIn("F1@12,44 [tmp] D1", out)

    def test_compact_path_handles_relative_and_external_paths(self) -> None:
        with tempfile.TemporaryDirectory(prefix="adt-path-") as temp_dir:
            root = Path(temp_dir).resolve()
            inside = root / "sub" / "mod.py"
            self.assertEqual(compact_path(inside, root), "sub/mod.py")
            self.assertNotIn("\\", compact_path("a\\b\\c.py", None))


if __name__ == "__main__":
    unittest.main()
