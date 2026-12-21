"""End-to-end functional correctness and performance regression tests for core tools."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

import urllib.request

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from adt.cli.main import main as cli_main
from adt.context.repo_map import generate_map
from adt.tools.setup_gui import SetupGuiModel, SetupGuiServer
from adt.tools.ui_ux_search import search_all_design_knowledge, search_csv_data


class TestPerformanceAndE2E(unittest.TestCase):
    """Verify end-to-end CLI/GUI/search correctness and regression speed bounds."""

    def test_ui_ux_search_cached_and_lossless_datasets(self) -> None:
        first = search_all_design_knowledge("dark")
        self.assertIn("styles", first)
        self.assertGreater(len(first["styles"]), 0)
        self.assertGreater(len(first["colors"]), 0)
        self.assertGreater(len(first["impeccable_verbs"]), 0)

        t0 = time.perf_counter()
        for _ in range(100):
            again = search_all_design_knowledge("dark")
            self.assertEqual(len(again["styles"]), len(first["styles"]))
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        self.assertLess(elapsed_ms / 100.0, 2.0)

        fonts = search_csv_data("inter", "typography.csv")
        self.assertTrue(any("inter" in json.dumps(row).lower() for row in fonts))

    def test_cli_end_to_end_dispatch(self) -> None:
        code_help = cli_main(["--help"])
        self.assertEqual(code_help, 0)

        res = subprocess.run(
            [sys.executable, "-m", "adt.cli.main", "design", "dark mode", "--json"],
            cwd=str(REPO_ROOT),
            env={**__import__("os").environ, "PYTHONPATH": str(REPO_ROOT / "src")},
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(res.returncode, 0)
        payload = json.loads(res.stdout)
        self.assertIn("styles", payload)

    def test_repo_map_fast_generation(self) -> None:
        t0 = time.perf_counter()
        text = generate_map(REPO_ROOT / "src" / "adt", max_lines=600)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        self.assertIn("cli/main.py", text)
        self.assertLess(elapsed_ms, 5000.0)

    def test_setup_gui_e2e_lifecycle(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / ".git" / "hooks").mkdir(parents=True)
            model = SetupGuiModel(workspace=str(ws), scope="workspace", profile_level="strict")
            model.tools["claude"] = True
            plan = model.calculate_plan()
            self.assertGreater(len(plan.rule_actions), 0)

            server = SetupGuiServer(model=model)
            server.start()
            try:
                with urllib.request.urlopen(f"{server.url}api/state", timeout=5.0) as resp:
                    self.assertEqual(resp.status, 200)
                    data = json.loads(resp.read().decode("utf-8"))
                    self.assertEqual(data["state"]["profile_level"], "strict")
            finally:
                server.stop()

    def test_android_template_not_raw_uncompilable_java(self) -> None:
        bad_java = REPO_ROOT / "templates" / "android_shell" / "app" / "src" / "main" / "java" / "org" / "dontkwo" / "template" / "MainActivity.java"
        self.assertFalse(bad_java.exists(), "Raw template placeholders must use .java.tmpl for CodeQL")


if __name__ == "__main__":
    unittest.main()
