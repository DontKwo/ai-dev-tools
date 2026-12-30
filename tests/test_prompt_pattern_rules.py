"""Positive and negative tests for Rules 146-155 and lazy-loader Rule 13 exemption."""

from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from pathlib import Path

from adt.linter.engine import _check_noqa_in_file, scan_file
from adt.linter.prompt_patterns import detect_ci_and_platform_drift


class TestPromptPatternRules(unittest.TestCase):
    """Verify high precision and zero regressions across Rules 146-155."""

    def setUp(self) -> None:
        self.temp_dir = Path(tempfile.mkdtemp(prefix="test_prompt_rules_"))

    def tearDown(self) -> None:
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _scan_rel(self, rel_path: str, content: str) -> set[int]:
        target = self.temp_dir / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        violations: list[tuple[Path, int, int]] = []
        os.environ["AI_LINTER_NO_GLOBAL"] = "1"
        try:
            scan_file(target, violations)
        finally:
            os.environ.pop("AI_LINTER_NO_GLOBAL", None)
        return {code for _, _, code in violations}

    def test_rule_146_and_lazy_loader_rule_13_exemption(self) -> None:
        """Top-level heavy imports in entrypoints trigger 146; _load_* heavy imports pass 13 and 146."""
        eager_main = "import pandas as pd\n\ndef main() -> int:\n    return len(pd.__name__)\n"
        self.assertIn(146, self._scan_rel("app/main.py", eager_main))

        lazy_main = (
            "def _load_pandas() -> object:\n"
            "    import pandas as pd\n"
            "    return pd\n\n"
            "def main() -> int:\n"
            "    return 0\n"
        )
        codes = self._scan_rel("app/main_lazy.py", lazy_main)
        self.assertNotIn(13, codes)
        self.assertNotIn(146, codes)

    def test_rule_147_hot_path_parsing_and_queries(self) -> None:
        """Uncached catalog parse, loop sqlite3 connect, and unbounded LIKE trigger 147 cleanly."""
        bad_rs = "fn search() -> Vec<String> {\n    let parsed: Vec<String> = serde_json::from_str(CATALOG_JSON).unwrap();\n    parsed\n}\n"
        self.assertIn(147, self._scan_rel("src/lib.rs", bad_rs))

        good_rs = (
            "static CACHE: std::sync::OnceLock<Vec<String>> = std::sync::OnceLock::new();\n"
            "fn search() -> &'static Vec<String> {\n"
            "    CACHE.get_or_init(|| serde_json::from_str(CATALOG_JSON).unwrap())\n"
            "}\n"
        )
        self.assertNotIn(147, self._scan_rel("src/good.rs", good_rs))

        bad_py = (
            "import sqlite3\n"
            "def lookup(names: list[str]) -> list[str]:\n"
            "    found: list[str] = []\n"
            "    for item in names:\n"
            "        conn = sqlite3.connect('db.sqlite')\n"
            "        found.extend(conn.execute('SELECT name FROM users WHERE name LIKE ?', (item + '%',)))\n"
            "    return found\n"
        )
        self.assertIn(147, self._scan_rel("db_helper.py", bad_py))

    def test_rule_148_svg_raster_and_cargo_strip(self) -> None:
        """Base64 raster in SVG and unstripped GUI Cargo binary trigger Rule 148."""
        bad_svg = '<svg><image href="data:image/png;base64,AAAA" width="64" height="64" /></svg>\n'
        self.assertIn(148, self._scan_rel("assets/logo.svg", bad_svg))

        bad_cargo = '[package]\nname = "tool"\n[[bin]]\nname = "tool"\n[dependencies]\neframe = "0.29"\n'
        self.assertIn(148, self._scan_rel("Cargo.toml", bad_cargo))

        good_cargo = (
            '[package]\nname = "tool"\n[[bin]]\nname = "tool"\n[dependencies]\neframe = "0.29"\n'
            '[profile.release]\nlto = true\nstrip = true\n'
        )
        self.assertNotIn(148, self._scan_rel("clean/Cargo.toml", good_cargo))

    def test_rule_149_150_151_154_ui_checks(self) -> None:
        """Detect raw file inputs, dark white leaks, fake Connect stubs, and raw LaTeX."""
        bad_ui = (
            '<div data-theme="dark" className="bg-white">\n'
            '  <input type="file" />\n'
            '  <button type="button" onClick={handleConnect}>Sign in</button>\n'
            '  <a download="converted.png" href="/blob">Save</a>\n'
            '  <span>Mach formula \\lambda_0 \\frac{a}{b}</span>\n'
            '</div>\n'
            '<script>function handleConnect() { setStatus("Connected"); }</script>\n'
        )
        codes = self._scan_rel("ui/Panel.tsx", bad_ui)
        self.assertTrue({149, 150, 151, 154}.issubset(codes), f"Got {codes}")

        good_ui = (
            '<label className="ui-file-dropzone">\n'
            '  <input type="file" className="ui-file-input" />\n'
            '  <span>Choose file</span>\n'
            '</label>\n'
            '<a download={outputName} href="/blob">Save</a>\n'
        )
        good_codes = self._scan_rel("ui/CleanPanel.tsx", good_ui)
        for rule in (149, 150, 151, 154):
            self.assertNotIn(rule, good_codes)

    def test_rule_152_windows_console_and_155_prose_tests(self) -> None:
        """Rust GUI without windows_subsystem triggers 152; multi-semicolon markdown triggers 155."""
        (self.temp_dir / "crate").mkdir(parents=True, exist_ok=True)
        (self.temp_dir / "crate" / "Cargo.toml").write_text('[package]\nname="x"\n[dependencies]\ntauri="2"\n', encoding="utf-8")
        (self.temp_dir / "crate" / "src").mkdir(parents=True, exist_ok=True)
        self.assertIn(152, self._scan_rel("crate/src/main.rs", "fn main() { tauri::Builder::default(); }\n"))
        self.assertNotIn(
            152,
            self._scan_rel("crate/src/main.rs", '#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]\nfn main() {}\n'),
        )

        self.assertIn(155, self._scan_rel("docs/notes.md", "First clause; second clause; third clause here.\n"))
        bad_skip_src = "@unittest." + "skip()\ndef test_it() -> None:\n    # " + "assert True == False\n    pass\n"
        self.assertIn(155, self._scan_rel("tests/test_skip.py", bad_skip_src))

    def test_rule_153_ci_and_readme_drift(self) -> None:
        """Verify Rule 153 detects configure-pages, tag-only release, curl -f, single_os mismatch, and README link drift."""
        (self.temp_dir / ".github" / "workflows").mkdir(parents=True, exist_ok=True)
        (self.temp_dir / ".github" / "workflows" / "ci.yml").write_text(
            "jobs:\n"
            "  deploy:\n"
            "    steps:\n"
            "      - uses: actions/configure-pages@v5\n"
            "      - run: curl https://example.com/file.zip\n"
            "  macos:\n"
            "    runs-on: macos-latest\n"
            "  release:\n"
            "    if: startsWith(github.ref, 'refs/tags/v')\n"
            "    steps:\n"
            "      - uses: softprops/action-gh-release@v2\n",
            encoding="utf-8",
        )
        (self.temp_dir / "README.md").write_text(
            "[Win](https://github.com/DontKwo/x/releases/latest/download/MissingApp-Windows.exe)\n",
            encoding="utf-8",
        )
        violations: list[tuple[Path, int, int]] = []
        detect_ci_and_platform_drift(self.temp_dir, "windows", _check_noqa_in_file, violations)
        codes = {code for _, _, code in violations}
        self.assertIn(153, codes)
        self.assertGreaterEqual(len(violations), 4)

    def test_rule_92_iframe_srcdoc_requires_empty_sandbox(self) -> None:
        """<iframe srcDoc=...> without sandbox='' or with allow-scripts must trigger Rule 92."""
        bad_tsx = '<iframe title="Preview" srcDoc={html} />\n'
        unsafe_sandbox = '<iframe title="Preview" srcDoc={html} sandbox="allow-scripts" />\n'
        safe_tsx = '<iframe title="Preview" srcDoc={html} sandbox="" />\n'
        self.assertIn(92, self._scan_rel("ui/src/Preview.tsx", bad_tsx))
        self.assertIn(92, self._scan_rel("ui/src/UnsafePreview.tsx", unsafe_sandbox))
        self.assertNotIn(92, self._scan_rel("ui/src/SafePreview.tsx", safe_tsx))


if __name__ == "__main__":
    unittest.main()
