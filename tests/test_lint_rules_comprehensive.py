#!/usr/bin/env python3
"""Exhaustive positive and negative unit tests for ai_linter and polyglot_rules."""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from adt.linter.engine import LEVEL_RULES, _check_noqa_in_file, noqa_codes, run_standard_linter, scan_file
from adt.linter.polyglot_rules import detect_polyglot_unused_imports
from adt.linter.ui_config import UiConfig
from adt.linter.ui_engine import evaluate_static_rules
from adt.linter.ui_models import UiManifest


class TestComprehensiveLintRules(unittest.TestCase):
    """Verify edge-case coverage across Python, polyglot, Markdown, and security rules."""

    def setUp(self) -> None:
        self.temp_dir = Path(tempfile.mkdtemp(prefix="test_lint_comp_"))

    def tearDown(self) -> None:
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _lint(self, rel_path: str, content: str, level: str = "full") -> list[tuple[Path, int, int]]:
        target = self.temp_dir / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        allowed = LEVEL_RULES[level]
        violations: list[tuple[Path, int, int]] = []
        os.environ["AI_LINTER_NO_GLOBAL"] = "1"
        try:
            scan_file(target, violations)
            detect_polyglot_unused_imports([target], _check_noqa_in_file, violations)
        finally:
            os.environ.pop("AI_LINTER_NO_GLOBAL", None)
        return [item for item in violations if item[2] in allowed]

    def _codes(self, rel_path: str, content: str, level: str = "full") -> set[int]:
        return {code for _, _, code in self._lint(rel_path, content, level=level)}

    def test_python_async_def_and_annotations_and_stubs(self) -> None:
        """AsyncFunctionDef must trigger Rules 10, 11, and 38; Protocol/abstractmethod stubs must pass Rule 10."""
        bad_async = "async def handle(tmp):\n    ...\n"
        codes = self._codes("bad_async.py", bad_async)
        self.assertTrue({10, 11, 38}.issubset(codes), f"Got {codes}")

        good_protocol = (
            "from abc import abstractmethod\n"
            "from typing import Protocol\n\n"
            "class Store(Protocol):\n"
            "    def get(self, key: str) -> str:\n"
            "        ...\n\n"
            "class Base:\n"
            "    @abstractmethod\n"
            "    def run(self, item: str) -> None:\n"
            "        pass\n"
        )
        self.assertNotIn(10, self._codes("good_proto.py", good_protocol))

    def test_top_level_rule_13_and_kw_defaults_and_yoda_none(self) -> None:
        """Catch non-top imports (13), keyword-only mutable defaults (14), and Yoda None (15)."""
        src = (
            "def f(a: int = 1, *, items: list[int] = [], mapping: dict[str, int] = dict()) -> int:\n"
            "    import json\n"
            "    if None == a:\n"
            "        return len(items) + len(mapping) + len(json.dumps(1))\n"
            "    return a\n"
        )
        codes = self._codes("defaults.py", src)
        self.assertTrue({13, 14, 15}.issubset(codes), f"Got {codes}")

    def test_rule_17_line_above_long_comment_ok(self) -> None:
        """# long-comment-ok on the line above a multi-line comment exempts the block."""
        flagged = "# line 1\n# line 2\n# line 3\nvalue: int = 1\n"
        self.assertIn(17, self._codes("c_bad.py", flagged))

        allowed = "# long-comment-ok\n# line 1\n# line 2\n# line 3\nvalue: int = 1\n"
        self.assertNotIn(17, self._codes("c_ok.py", allowed))

    def test_rule_22_nested_try_and_rule_27_nested_except(self) -> None:
        """Imports inside nested try/if blocks fail Rule 22; unchained raises in nested except fail Rule 27."""
        src = (
            "def load() -> int:\n"
            "    try:\n"
            "        if True:\n"
            "            import json\n"
            "            return int(json.dumps(1))\n"
            "    except ValueError as err:\n"
            "        if bool(err):\n"
            "            raise RuntimeError('bad')\n"
            "    return 0\n"
        )
        codes = self._codes("try_raise.py", src)
        self.assertIn(22, codes)
        self.assertIn(27, codes)

    def test_rule_42_nested_comprehension_complexity(self) -> None:
        """Deeply nested list/set/dict comprehensions trigger Rule 42."""
        src = "items: list[int] = [num for sub in [[1, 2]] for inner in [sub] for num in inner]\n"
        self.assertIn(42, self._codes("nested_comp.py", src))

    def test_rule_94_local_sql_taint_and_dot_format(self) -> None:
        """Constructing SQL in a variable then passing to execute triggers Rule 94."""
        src = (
            "def find_user(cursor: object, name: str) -> None:\n"
            "    query = 'SELECT * FROM users WHERE name = {}'.format(name)\n"
            "    cursor.execute(query)\n"
        )
        self.assertIn(94, self._codes("sql_taint.py", src))

    def test_rule_113_prose_tells_and_bold_lead_lists(self) -> None:
        """Markdown files with 5+ consecutive bold-lead items, staged openers, or triads trigger Rule 113."""
        bad_md = (
            "# Title\n\n"
            "Let us begin with a look at the core pipeline.\n\n"
            "- **Alpha**: item one.\n"
            "- **Beta**: item two.\n"
            "- **Gamma**: item three.\n"
            "- **Delta**: item four.\n"
            "- **Epsilon**: item five.\n"
        )
        codes = self._codes("docs/sample.md", bad_md)
        self.assertIn(113, codes)

        good_md = (
            "# Title\n\n"
            "- **Alpha**: item one.\n"
            "- **Beta**: item two.\n"
            "- **Gamma**: item three.\n"
            "- **Delta**: item four.\n"
        )
        self.assertNotIn(113, self._codes("docs/short_list.md", good_md))

    def test_rule_114_assertionless_python_tests(self) -> None:
        """Test functions without assertions fail Rule 114; tests with assert or pytest.raises pass."""
        bad_test = "def test_nothing() -> None:\n    value = 1 + 1\n"
        self.assertIn(114, self._codes("tests/test_empty_case.py", bad_test))

        good_test = "def test_adds() -> None:\n    value = 1 + 1\n    assert value == 2\n"
        self.assertNotIn(114, self._codes("tests/test_good_case.py", good_test))

    def test_polyglot_ts_rust_jsx_and_fetch_rules(self) -> None:
        """Verify TS generics parameter split, Rust let mut single letters, JSX key, and unchecked fetch."""
        ts_code = (
            "import { unusedThing, usedFn } from './mod';\n"
            "export function combine(items: Record<string, number>, label: string): number {\n"
            "  return usedFn(items[label]);\n"
            "}\n"
            "export const unannotated = (count) => count + 1;\n"
            "export async function loadData(): Promise<void> {\n"
            "  const res = await fetch('/api/items');\n"
            "}\n"
        )
        ts_codes = self._codes("app.ts", ts_code)
        self.assertIn(11, ts_codes)
        self.assertIn(21, ts_codes)
        self.assertIn(115, ts_codes)

        jsx_code = (
            "export function ListView(rows: string[]): string {\n"
            "  return rows.map((row) => <li className='row'>{row}</li>).join('');\n"
            "}\n"
        )
        self.assertIn(98, self._codes("list_view.tsx", jsx_code))

        rs_code = "fn calc() {\n    let mut stuff = 0;\n    stuff += 1;\n}\n"
        self.assertIn(38, self._codes("calc.rs", rs_code))

    def test_polyglot_multiline_catch_and_missing_test_asserts(self) -> None:
        """Multi-line empty catch block triggers Rule 9 and assertionless JS test triggers Rule 114."""
        js_code = (
            "function safeRun() {\n"
            "  try {\n"
            "    doWork();\n"
            "  } catch (err) {\n"
            "  }\n"
            "}\n"
            "it('smoke runs without assertion', () => {\n"
            "  const sum = 2 + 2;\n"
            "});\n"
        )
        js_codes = self._codes("smoke.test.js", js_code)
        self.assertIn(9, js_codes)
        self.assertIn(114, js_codes)

    def test_strict_level_promotes_typing_dups_ui_and_new_rules(self) -> None:
        """Verify strict level includes Rules 11, 20, 21, 28, 31-35, 55-79, and 113-115."""
        strict_set = LEVEL_RULES["strict"]
        for rule_code in (11, 20, 21, 23, 28, 31, 35, 55, 79, 113, 114, 115):
            self.assertIn(rule_code, strict_set)

    def test_noqa_hardening_and_safe_level_isolation(self) -> None:
        """String literals must not suppress, external noqa codes stay isolated, and safe profile omits style rules."""
        self.assertIsNone(noqa_codes('note = "# noqa: 11"'))
        self.assertEqual(noqa_codes("x = 1  # noqa: E501"), set())
        self.assertEqual(noqa_codes("def f(x):  # noqa: 11 -- legacy"), {11})
        self.assertEqual(noqa_codes("def f(x):  # noqa"), "ALL")

        safe_set = LEVEL_RULES["safe"]
        for sec_code in (9, 14, 91, 92, 93, 94):
            self.assertIn(sec_code, safe_set)
        for style_code in (1, 11, 20, 25, 38):
            self.assertNotIn(style_code, safe_set)

    def test_python_multiline_noqa_import_tracking_and_trystar(self) -> None:
        """Verify multi-line signature suppression, from-import taint tracking, and TryStar detection."""
        suppressed_sig = (
            "def compute(\n"
            "    value,  # noqa: 11\n"
            "):\n"
            "    return value\n"
        )
        self.assertNotIn(11, self._codes("sig_suppressed.py", suppressed_sig))

        from_import_vulns = (
            "from subprocess import run\n"
            "from yaml import load\n"
            "class Repo:\n"
            "    def query(self, uid: str) -> None:\n"
            '        run("ls " + uid, shell=True)\n'
            "        load(uid)\n"
            '        self.conn.execute(f"SELECT * FROM users WHERE id = {uid}")\n'
        )
        codes = self._codes("from_import_vulns.py", from_import_vulns)
        self.assertIn(92, codes)
        self.assertIn(93, codes)
        self.assertIn(94, codes)

        if sys.version_info >= (3, 11):
            trystar_src = (
                "def risky() -> None:\n"
                "    try:\n"
                "        import some_optional_pkg\n"
                "    except* ImportError:\n"
                "        pass\n"
            )
            self.assertIn(22, self._codes("trystar_case.py", trystar_src))

    def test_polyglot_comments_multiline_ts_shell_sql_and_fetch_guards(self) -> None:
        """Verify block comment exemption, multi-line TS typing, shell eval, polyglot SQL, and Rule 115."""
        block_comment_ts = (
            "export function ok(value: number): number {\n"
            "  /* TODO left in block comment must be skipped */\n"
            "  return value + 1;\n"
            "}\n"
        )
        self.assertNotIn(7, self._codes("commented.ts", block_comment_ts))

        multiline_ts = (
            "export function processItems(\n"
            "  items,\n"
            "): number {\n"
            "  return 1;\n"
            "}\n"
        )
        self.assertIn(11, self._codes("untyped_multiline.ts", multiline_ts))

        shell_bad = '#!/usr/bin/env bash\nuser_cmd="$1"\neval "$user_cmd"\n'
        self.assertIn(92, self._codes("danger.sh", shell_bad))

        go_sql = (
            "package main\n"
            "import \"fmt\"\n"
            "func q(db DB, id string) {\n"
            '    db.Exec(fmt.Sprintf("SELECT * FROM users WHERE id = %s", id))\n'
            "}\n"
        )
        self.assertIn(94, self._codes("query.go", go_sql))

        java_sql = (
            "class Dao {\n"
            "  void run(java.sql.Statement st, String uid) throws Exception {\n"
            '    st.executeQuery("SELECT * FROM users WHERE id = " + uid);\n'
            "  }\n"
            "}\n"
        )
        self.assertIn(94, self._codes("Dao.java", java_sql))

        rust_sql = (
            "fn build_q(uid: &str) {\n"
            '    sql_query(format!("SELECT * FROM users WHERE id = {}", uid));\n'
            "}\n"
        )
        self.assertIn(94, self._codes("query.rs", rust_sql))

        dart_bad = "Future<void> load(http.Client c) async {\n  final r = await http.get(Uri.parse('https://x'));\n}\n"
        self.assertIn(115, self._codes("api.dart", dart_bad))

        swift_bad = "func fetch() async throws {\n  let (d, _) = try await URLSession.shared.data(from: url)\n}\n"
        self.assertIn(115, self._codes("api.swift", swift_bad))

        cs_bad = "async Task Load(HttpClient c) {\n  var r = await c.GetAsync(\"https://x\");\n}\n"
        self.assertIn(115, self._codes("Api.cs", cs_bad))

    def test_ui_engine_destructive_confirm_hex_contrast_and_mobile_a11y(self) -> None:
        """Verify UI engine static checks for Rules 55, 56, 57, and 67 across Web/Android/Swift/Flutter."""
        ui_root = self.temp_dir / "ui_proj"
        ui_root.mkdir()
        (ui_root / "package.json").write_text('{"dependencies": {"react": "18.0.0"}}', encoding="utf-8")
        (ui_root / "AndroidManifest.xml").write_text("<manifest/>", encoding="utf-8")
        (ui_root / "Package.swift").write_text("// swift-tools-version:5.7", encoding="utf-8")
        (ui_root / "pubspec.yaml").write_text("name: demo\ndependencies:\n  flutter:\n    sdk: flutter\n", encoding="utf-8")
        tokens_css = ui_root / "tokens.css"
        tokens_css.write_text(
            ":root {\n  --bg: #fff;\n  --text: #ddd;\n}\n",
            encoding="utf-8",
        )
        guarded_tsx = ui_root / "GuardedDelete.tsx"
        guarded_tsx.write_text(
            "export function Panel() {\n"
            "  return (\n"
            "    <button onClick={() => {\n"
            '      if (window.confirm("Delete item?")) { removeItem(); }\n'
            "    }}>Delete</button>\n"
            "  );\n"
            "}\n",
            encoding="utf-8",
        )
        unguarded_tsx = ui_root / "DangerDelete.tsx"
        unguarded_tsx.write_text(
            "export function DangerPanel() {\n"
            "  return <button onClick={deleteAllNow}>Delete All</button>;\n"
            "}\n",
            encoding="utf-8",
        )
        android_xml = ui_root / "btn_layout.xml"
        android_xml.write_text(
            '<LinearLayout xmlns:android="http://schemas.android.com/apk/res/android">\n'
            '  <Button android:layout_width="32dp" android:layout_height="32dp" />\n'
            "</LinearLayout>\n",
            encoding="utf-8",
        )
        kotlin_ui = ui_root / "Screen.kt"
        kotlin_ui.write_text("Icon(imageVector = Icons.Default.Add)\n", encoding="utf-8")
        swift_ui = ui_root / "Screen.swift"
        swift_ui.write_text(
            'Button(action: {}) { Image(systemName: "trash") }\n'
            "  .frame(width: 24, height: 24)\n",
            encoding="utf-8",
        )
        dart_ui = ui_root / "screen.dart"
        dart_ui.write_text(
            "Widget build() => SizedBox(width: 24, height: 24,\n"
            "  child: ElevatedButton(onPressed: () {}, child: Text('X')));\n",
            encoding="utf-8",
        )

        files = [tokens_css, guarded_tsx, unguarded_tsx, android_xml, kotlin_ui, swift_ui, dart_ui]
        hits = evaluate_static_rules(ui_root, UiManifest(), UiConfig(), files=files)
        by_file = {}
        for fpath, _, code in hits:
            by_file.setdefault(fpath.name, set()).add(code)

        self.assertIn(57, by_file.get("tokens.css", set()))
        self.assertNotIn(67, by_file.get("GuardedDelete.tsx", set()))
        self.assertIn(67, by_file.get("DangerDelete.tsx", set()))
        self.assertIn(56, by_file.get("btn_layout.xml", set()))
        self.assertIn(55, by_file.get("Screen.kt", set()))
        self.assertIn(55, by_file.get("Screen.swift", set()))
        self.assertIn(56, by_file.get("Screen.swift", set()))
        self.assertIn(56, by_file.get("screen.dart", set()))

    def test_run_standard_linter_parses_ruff_concise_output(self) -> None:
        """Verify run_standard_linter requests concise Ruff format and maps findings to Rule 40."""
        sample = self.temp_dir / "mod.py"
        sample.write_text("x = 1\n", encoding="utf-8")
        mock_proc = MagicMock(stdout=f"{sample}:1:1: F841 Local variable `x` is assigned to but never used\n")
        with patch("shutil.which", side_effect=lambda name: "/usr/bin/ruff" if name == "ruff" else None):
            with patch("subprocess.run", return_value=mock_proc) as mock_run:
                res = run_standard_linter(self.temp_dir, py_files=[sample])
        self.assertEqual(len(res), 1)
        self.assertEqual(res[0][2], 40)
        cmd = mock_run.call_args[0][0]
        self.assertIn("--output-format", cmd)
        self.assertIn("concise", cmd)


if __name__ == "__main__":
    unittest.main()
