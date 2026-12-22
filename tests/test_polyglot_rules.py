"""Comprehensive table-driven tests for universal polyglot and multi-framework UI rules."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from adt.linter import engine as ai_linter
from adt.linter import custom_linter
from adt.cli import doctor
from adt.linter import fixer as lint_fixer
from adt.linter.polyglot_rules import (
    detect_polyglot_module_graph_issues,
    detect_polyglot_unused_imports,
    extract_brace_function_bodies,
)
from adt.linter.ui_adapters import detect_adapters, get_adapter
from adt.linter.ui_config import UiConfig
from adt.linter.ui_engine import evaluate_static_rules
from adt.linter.ui_models import UiManifest


class TestPolyglotRules(unittest.TestCase):
    def _scan(self, filename: str, content: str) -> list[int]:
        with tempfile.TemporaryDirectory() as tmpdir:
            fpath = Path(tmpdir) / filename
            fpath.parent.mkdir(parents=True, exist_ok=True)
            fpath.write_text(content, encoding="utf-8")
            violations: list[tuple[Path, int, int]] = []
            ai_linter.scan_file(fpath, violations)
            return [code for _, _, code in violations]

    def test_universal_noqa_formats(self) -> None:
        self.assertEqual(ai_linter.noqa_codes("/* noqa: 9, 15 */"), {9, 15})
        self.assertEqual(ai_linter.noqa_codes("-- noqa: 24"), {24})
        self.assertEqual(ai_linter.noqa_codes("<!-- noqa: 98 -->"), {98})
        self.assertEqual(ai_linter.noqa_codes("/* noqa */"), "ALL")
        self.assertNotIn(15, self._scan("clean.ts", "if (val == null) {} /* noqa: 15, 9 */\n"))
        self.assertNotIn(24, self._scan("query.sql", "SELECT 1; -- TODO: x -- noqa: 24\n"))

    def test_polyglot_core_rules_table(self) -> None:
        cases: list[tuple[str, str, int]] = [
            ("err.ts", "try { work(); } catch (e) {}\n", 9),
            ("err.rs", "match res { Ok(v) => v, Err(_) => {} }\n", 9),
            ("err.go", "if err != nil {}\n", 9),
            ("stub.js", "function placeholder() {}\n", 10),
            ("stub.rs", "fn placeholder() {}\n", 10),
            ("stub.cpp", "void placeholder() {}\n", 10),
            ("sig.ts", "export function compute(x: any): number { return x; }\n", 11),
            ("sig2.tsx", "export function renderItem(label) { return label; }\n", 11),
            ("order.ts", "const x = 1;\nimport { foo } from './bar';\n", 12),
            ("inner.cpp", "void init() {\n#include <vector>\n}\n", 13),
            ("tryreq.js", "try {\nconst fs = require('fs');\n} catch (err) { log(err); }\n", 22),
            ("null.ts", "if (user == null) { check(); }\n", 15),
            ("null.cpp", "if (ptr == NULL) { abort(); }\n", 15),
            ("fmt.c", "void f(char *b) { sprintf(b, \"%d\", 1); }\n", 16),
            ("fmt.js", "const s = util.format('%s', name);\n", 16),
            ("blk.css", "/* line 1\n * line 2\n * line 3 */\nbody { margin: 0; }\n", 17),
            ("blk.sql", "-- line 1\n-- line 2\n-- line 3\nSELECT 1;\n", 17),
            ("dbg.java", "class A { void f() { System.out.println(\"hi\"); } }\n", 25),
            ("dbg.cs", "class A { void F() { Console.WriteLine(\"hi\"); } }\n", 25),
            ("dbg.rs", "fn main() { println!(\"hi\"); }\n", 25),
            ("dbg.go", "func main() { fmt.Println(\"hi\") }\n", 25),
            ("dbg.php", "<?php var_dump($x); ?>\n", 25),
            ("path.cpp", 'const char *p = "/Us' + 'ers/demo/data.txt";\n', 26),
            ("rethrow.ts", "try { run(); } catch (err) { throw new Error('failed'); }\n", 27),
            ("col.scss", ".card { color: #ff00aa; }\n", 28),
            ("osapi.cpp", "#include <windows.h>\nvoid launch() { CreateProcessA(0,0,0,0,0,0,0,0,0,0); }\n", 32),
            ("vars.ts", "const temp = 42;\n", 38),
            ("vars.go", "var dummy = 7\n", 38),
            ("eq.cpp", "double calc(double a, double b, double c, double d, double e) { return a + b * c / d - e; }\n", 39),
            ("ban.cpp", "// ==========================================\nint x = 1;\n", 41),
            ("dup.css", ".btn {\n  color: red;\n  color: blue;\n}\n", 43),
            ("dup.js", "const cfg = {\n  timeout: 10,\n  timeout: 20\n};\n", 43),
            ("brk.ts", "const total =\n  alpha +\n  beta;\n", 44),
            ("sec.ts", "const fn = new Function('return 1');\n", 92),
            ("sec.c", "void run(char *in) { system(in); }\n", 92),
            ("deser.java", "ObjectInputStream ois = new ObjectInputStream(in);\n", 93),
            ("sql.ts", "db.query(`SELECT * FROM users WHERE id = ${uid}`);\n", 94),
            ("spec.test.ts", "test('ok', () => { expect(true).toBe(true); });\n", 96),
            ("spec_test.rs", "#[test] fn t() { assert!(true); }\n", 96),
            ("hal.cpp", "#include <iostream.h>\n", 100),
            ("hal.ts", "import { useFetch } from 'react';\n", 100),
        ]
        for filename, content, expected_code in cases:
            with self.subTest(filename=filename, expected_code=expected_code):
                codes = self._scan(filename, content)
                self.assertIn(expected_code, codes)

    def test_polyglot_duplicate_unused_and_graph(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            a_ts = root / "a.ts"
            b_ts = root / "b.ts"
            orphan_ts = root / "orphan.ts"
            dup_body = (
                "export function computeScore(items: number[]): number {\n"
                "  let total = 0;\n"
                "  return total + items.length;\n"
                "}\n"
            )
            a_ts.write_text("import { unusedThing } from './b';\nimport { used } from './b';\n" + dup_body + "used();\n", encoding="utf-8")
            b_ts.write_text("import './a';\nexport function used(): void {}\n" + dup_body, encoding="utf-8")
            orphan_ts.write_text("export const isolated = 1;\n", encoding="utf-8")

            funcs = {
                a_ts: extract_brace_function_bodies(a_ts, a_ts.read_text(encoding="utf-8")),
                b_ts: extract_brace_function_bodies(b_ts, b_ts.read_text(encoding="utf-8")),
            }
            dup_v: list[tuple[Path, int, int]] = []
            ai_linter.detect_duplicate_code(funcs, dup_v)
            self.assertTrue(any(code == 20 for _, _, code in dup_v))

            unused_v: list[tuple[Path, int, int]] = []
            detect_polyglot_unused_imports([a_ts, b_ts], lambda _p, _l, _c: False, unused_v)
            self.assertTrue(any(code == 21 for _, _, code in unused_v))

            graph_v: list[tuple[Path, int, int]] = []
            detect_polyglot_module_graph_issues([a_ts, b_ts, orphan_ts], lambda _p, _l, _c: False, graph_v)
            codes = {code for _, _, code in graph_v}
            self.assertIn(29, codes)
            self.assertIn(30, codes)

    def test_custom_banned_imports_all_languages(self) -> None:
        cfg = custom_linter.CustomLinterConfig(
            banned_imports=[
                custom_linter.BannedImportRule(module="lodash"),
                custom_linter.BannedImportRule(module="QtWidgets"),
                custom_linter.BannedImportRule(module="std::fs"),
                custom_linter.BannedImportRule(module="fmt"),
            ]
        )
        samples = [
            ("app.ts", "import _ from 'lodash';\n"),
            ("ui.cpp", "#include <QtWidgets/QWidget>\n"),
            ("io.rs", "use std::fs::File;\n"),
            ("main.go", 'import "fmt"\n'),
        ]
        for fname, src in samples:
            with self.subTest(fname=fname):
                res = custom_linter.scan_custom_rules_for_file(
                    Path(fname), src, src.splitlines(), cfg, ai_linter.suppressed
                )
                self.assertEqual([c for _, _, c in res], [91])

    def test_universal_ui_adapters_and_engine(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            cpp_file = root / "Dialog.cpp"
            cpp_file.write_text(
                '#include <QPushButton>\n#include <QSpinBox>\n'
                'auto btn = new QPushButton("Delete Item");\n'
                'btn->setToolTip("Inline tip");\n'
                'auto spin = new QSpinBox();\n'
                'spin->setDecimals(2);\n'
                'label->setWordWrap(true);\n'
                'btn->setFixedSize(100, 30);\n'
                'font.setPointSize(9);\n'
                'QMessageBox::critical(this, "Err", e.what());\n',
                encoding="utf-8",
            )
            rs_file = root / "panel.rs"
            rs_file.write_text(
                'use egui::Color32;\n'
                'if ui.button("Save").on_hover_text("Inline").clicked() {}\n'
                'ui.add(DragValue::new(&mut val).max_decimals(1));\n'
                'let color = Color32::from_rgb(10, 20, 30);\n'
                'FontId::proportional(9.0);\n',
                encoding="utf-8",
            )
            vue_file = root / "Card.vue"
            vue_file.write_text(
                '<template><div onClick="save()"><img src="a.png" /><button><svg></svg></button></div></template>\n'
                '<style>.x { font-size: 9px; }</style>\n',
                encoding="utf-8",
            )
            dart_file = root / "dialog.dart"
            dart_file.write_text(
                "AlertDialog(content: Text('msg', style: TextStyle(fontSize: 9)));\n"
                "IconButton(onPressed: () {}, icon: Icon(Icons.add));\n",
                encoding="utf-8",
            )

            cpp_codes = self._scan("Dialog.cpp", cpp_file.read_text(encoding="utf-8"))
            for expected in (23, 31, 33, 34, 54, 85):
                self.assertIn(expected, cpp_codes)

            rs_codes = self._scan("panel.rs", rs_file.read_text(encoding="utf-8"))
            for expected in (23, 28, 31, 34, 85):
                self.assertIn(expected, rs_codes)

            vue_codes = self._scan("Card.vue", vue_file.read_text(encoding="utf-8"))
            for expected in (35, 64, 85, 98):
                self.assertIn(expected, vue_codes)

            dart_codes = self._scan("dialog.dart", dart_file.read_text(encoding="utf-8"))
            for expected in (33, 35, 85):
                self.assertIn(expected, dart_codes)

            detected = [a.name for a in detect_adapters(root)]
            self.assertIn("cpp_gui", detected)
            self.assertIsNotNone(get_adapter("rust_gui"))

            # Polyglot UI test assertion (Rule 49) and blocking handler (Rule 62)
            test_ts = root / "tests" / "ui" / "app.test.ts"
            test_ts.parent.mkdir(parents=True)
            test_ts.write_text("test('clicks', async () => {\n  await btn.click();\n});\n", encoding="utf-8")
            slot_ts = root / "src" / "Panel.tsx"
            slot_ts.parent.mkdir(parents=True)
            slot_ts.write_text(
                "function onSaveClick() {\n  fs.readFileSync('x');\n}\n"
                "<button type='button' data-testid='panel.save'>Save</button>\n",
                encoding="utf-8",
            )
            static_v = evaluate_static_rules(root, UiManifest(), UiConfig(frameworks=["web"], ui_globs=["tests/ui/**"]), files=[test_ts, slot_ts])
            static_codes = [code for _, _, code in static_v]
            self.assertIn(49, static_codes)
            self.assertIn(62, static_codes)

    def test_lint_fixer_banner_all_languages(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            css_file = Path(tmpdir) / "app.css"
            fixed, changes = lint_fixer.fix_line("/* ================== */\n", 1, css_file, False)
            self.assertEqual(fixed, "/* --- */\n")
            self.assertTrue(changes)

    def test_doctor_heals_legacy_linter_name(self) -> None:
        old_name = "claudemd" + "_linter.py"
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg = Path(tmpdir) / "CLAUDE.md"
            cfg.write_text(f"Run: uv run --no-project python scripts/{old_name} . --level strict\n", encoding="utf-8")
            info = doctor.inspect_config_file("Claude", cfg)
            self.assertTrue(info["has_linter_ref"])
            self.assertTrue(info["has_stale_ref"])
            self.assertTrue(doctor.heal_config_file(info))
            self.assertIn("ai_linter.py", cfg.read_text(encoding="utf-8"))
            self.assertNotIn(old_name, cfg.read_text(encoding="utf-8"))

    def test_false_positive_and_noqa_guards(self) -> None:
        self.assertEqual(ai_linter.noqa_codes("# noqa E501"), set())
        self.assertEqual(ai_linter.noqa_codes("# noqa: 25 - port 92"), {25})
        css_codes = self._scan("theme.css", "@media (min-width: 768px) { #card-header:hover { color: var(--fg); } }\n")
        self.assertNotIn(43, css_codes)
        self.assertNotIn(2, css_codes)
        jsx_codes = self._scan("Btn.tsx", "<button type='button' onClick={() => run(items.map((it) => <span key={it.id}>x</span>))}>Go</button>\n")
        self.assertNotIn(98, jsx_codes)
        rust_codes = self._scan("math_test.rs", "#[test]\nfn adds() {\n    assert_eq!(1 + 1, 2);\n}\n")
        self.assertNotIn(114, rust_codes)


if __name__ == "__main__":
    unittest.main()
