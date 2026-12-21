"""Benchmark and false-positive regression suite across a 7-language synthetic monorepo."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from adt.linter import engine as ai_linter
from adt.context import code_review_graph  # noqa: 12


def _init_git_repo(repo_dir: Path) -> None:
    subprocess.run(["git", "init"], cwd=str(repo_dir), capture_output=True, text=True, check=True)
    subprocess.run(["git", "config", "user.email", "bench@example.com"], cwd=str(repo_dir), check=True)
    subprocess.run(["git", "config", "user.name", "Benchmark"], cwd=str(repo_dir), check=True)
    subprocess.run(["git", "add", "."], cwd=str(repo_dir), check=True)
    subprocess.run(["git", "commit", "-m", "initial"], cwd=str(repo_dir), capture_output=True, text=True, check=True)


def create_synthetic_monorepo(root_dir: Path, modules_per_lang: int = 20) -> dict[str, Path]:
    """Generate a clean 7-language monorepo (Python, TS/React, Rust, Go, C++, Android, Flutter)."""
    anchors: dict[str, Path] = {}

    # 1. Python package
    py_dir = root_dir / "services" / "py_core"
    py_dir.mkdir(parents=True, exist_ok=True)
    (py_dir / "__init__.py").write_text("", encoding="utf-8")
    anchors["python"] = py_dir / "py_mod_0.py"
    for idx in range(modules_per_lang):
        if idx == 0:
            code = (
                "def py_core_transform(value: float) -> float:\n"
                "    return value * 2.0\n"
            )
        else:
            code = (
                "from services.py_core.py_mod_0 import py_core_transform\n\n\n"
                f"def py_worker_{idx}(amount: float) -> float:\n"
                f"    scaled = py_core_transform(amount + {idx}.0)\n"
                "    return scaled\n"
            )
        (py_dir / f"py_mod_{idx}.py").write_text(code, encoding="utf-8")
    (py_dir / "py_runner.py").write_text(
        "\n".join(
            f"from services.py_core.py_mod_{idx} import py_worker_{idx}"
            for idx in range(1, modules_per_lang)
        )
        + "\n\n\ndef dispatch_all(base_value: float) -> float:\n    values = [\n        "
        + ",\n        ".join(f"py_worker_{idx}(base_value)" for idx in range(1, modules_per_lang))
        + ",\n    ]\n    return sum(values)\n",
        encoding="utf-8",
    )

    # 2. TypeScript / React monorepo workspace
    ts_dir = root_dir / "packages" / "web-ui" / "src"
    ts_dir.mkdir(parents=True, exist_ok=True)
    (root_dir / "packages" / "web-ui" / "tsconfig.json").write_text(
        json.dumps({"compilerOptions": {"strict": True, "target": "ES2022"}}),
        encoding="utf-8",
    )
    anchors["typescript"] = ts_dir / "ts_core_0.ts"
    for idx in range(modules_per_lang):
        if idx == 0:
            code = (
                "export function tsCoreCompute(factor: number): number {\n"
                "  return factor + 1;\n"
                "}\n"
            )
            (ts_dir / "ts_core_0.ts").write_text(code, encoding="utf-8")
        else:
            code = (
                "import { tsCoreCompute } from './ts_core_0';\n\n"
                f"export function tsFeature_{idx}(inputCount: number): number {{\n"
                f"  return tsCoreCompute(inputCount + {idx});\n"
                "}\n"
            )
            (ts_dir / f"ts_mod_{idx}.tsx").write_text(code, encoding="utf-8")
    (ts_dir / "ts_index.ts").write_text(
        "\n".join(f"import {{ tsFeature_{idx} }} from './ts_mod_{idx}';" for idx in range(1, modules_per_lang))
        + "\nexport const totalFeatures = (): number => "
        + " + ".join(f"tsFeature_{idx}(1)" for idx in range(1, modules_per_lang))
        + ";\n",
        encoding="utf-8",
    )

    # 3. Rust crate
    rs_dir = root_dir / "crates" / "engine" / "src"
    rs_dir.mkdir(parents=True, exist_ok=True)
    (root_dir / "crates" / "engine" / "Cargo.toml").write_text(
        '[package]\nname = "engine"\nversion = "0.1.0"\nedition = "2021"\n',
        encoding="utf-8",
    )
    anchors["rust"] = rs_dir / "rs_mod_0.rs"
    lib_mods = ["pub mod rs_mod_0;"]
    for idx in range(modules_per_lang):
        if idx == 0:
            code = (
                "pub fn rs_core_step(delta: f64) -> f64 {\n"
                "    delta * 1.5\n"
                "}\n"
            )
        else:
            lib_mods.append(f"pub mod rs_mod_{idx};")
            code = (
                "use crate::rs_mod_0::rs_core_step;\n\n"
                f"pub fn rs_compute_{idx}(offset: f64) -> f64 {{\n"
                f"    rs_core_step(offset + {idx}.0)\n"
                "}\n"
            )
        (rs_dir / f"rs_mod_{idx}.rs").write_text(code, encoding="utf-8")
    (rs_dir / "lib.rs").write_text(
        "\n".join(lib_mods)
        + "\n\npub fn rs_entry(seed: f64) -> f64 {\n    "
        + " + ".join(f"rs_mod_{idx}::rs_compute_{idx}(seed)" for idx in range(1, modules_per_lang))
        + "\n}\n",
        encoding="utf-8",
    )

    # 4. Go service
    go_dir = root_dir / "services" / "gateway"
    go_pkg_dir = go_dir / "corepkg"
    go_pkg_dir.mkdir(parents=True, exist_ok=True)
    (go_dir / "go.mod").write_text("module example.com/gateway\n\ngo 1.22\n", encoding="utf-8")
    anchors["go"] = go_pkg_dir / "go_core_0.go"
    (go_pkg_dir / "go_core_0.go").write_text(
        "package corepkg\n\n"
        "func GoCoreSum(alpha int) int {\n"
        "\treturn alpha + 10\n"
        "}\n",
        encoding="utf-8",
    )
    for idx in range(1, modules_per_lang):
        handler_dir = go_dir / f"handler_{idx}"
        handler_dir.mkdir(parents=True, exist_ok=True)
        (handler_dir / f"go_mod_{idx}.go").write_text(
            f"package handler_{idx}\n\n"
            'import "example.com/gateway/corepkg"\n\n'
            f"func GoHandle_{idx}(count int) int {{\n"
            f"\treturn corepkg.GoCoreSum(count + {idx})\n"
            "}\n",
            encoding="utf-8",
        )

    # 5. C++ solver
    cpp_inc = root_dir / "native" / "solver" / "include"
    cpp_src = root_dir / "native" / "solver" / "src"
    cpp_inc.mkdir(parents=True, exist_ok=True)
    cpp_src.mkdir(parents=True, exist_ok=True)
    anchors["cpp"] = cpp_inc / "cpp_core_0.hpp"
    (cpp_inc / "cpp_core_0.hpp").write_text(
        "#pragma once\n\n"
        "inline double cpp_core_norm(double magnitude) {\n"
        "    return magnitude * 0.5;\n"
        "}\n",
        encoding="utf-8",
    )
    for idx in range(1, modules_per_lang):
        (cpp_src / f"cpp_mod_{idx}.cpp").write_text(
            '#include "cpp_core_0.hpp"\n\n'
            f"double cpp_eval_{idx}(double scalar) {{\n"
            f"    return cpp_core_norm(scalar + {idx}.0);\n"
            "}\n",
            encoding="utf-8",
        )

    # 6. Android (Kotlin / Java)
    android_dir = root_dir / "mobile" / "android" / "app" / "src" / "main" / "java" / "com" / "example" / "app"
    android_dir.mkdir(parents=True, exist_ok=True)
    anchors["android"] = android_dir / "AndroidCore.kt"
    (android_dir / "AndroidCore.kt").write_text(
        "package com.example.app\n\n"
        "object AndroidCore {\n"
        "    fun scaleValue(inputVal: Int): Int {\n"
        "        return inputVal * 3\n"
        "    }\n"
        "}\n",
        encoding="utf-8",
    )
    for idx in range(1, modules_per_lang):
        (android_dir / f"AndroidScreen{idx}.kt").write_text(
            "package com.example.app\n\n"
            "import com.example.app.AndroidCore\n\n"
            f"class AndroidScreen{idx} {{\n"
            f"    fun renderMetric(counter: Int): Int {{\n"
            f"        return AndroidCore.scaleValue(counter + {idx})\n"
            "    }\n"
            "}\n",
            encoding="utf-8",
        )

    # 7. Flutter (Dart)
    flutter_dir = root_dir / "mobile" / "flutter" / "lib"
    flutter_dir.mkdir(parents=True, exist_ok=True)
    (root_dir / "mobile" / "flutter" / "pubspec.yaml").write_text(
        "name: demo_flutter\nversion: 1.0.0\n",
        encoding="utf-8",
    )
    anchors["flutter"] = flutter_dir / "flutter_core.dart"
    (flutter_dir / "flutter_core.dart").write_text(
        "class FlutterCore {\n"
        "  static int computeMetric(int units) {\n"
        "    return units + 5;\n"
        "  }\n"
        "}\n",
        encoding="utf-8",
    )
    for idx in range(1, modules_per_lang):
        (flutter_dir / f"flutter_view_{idx}.dart").write_text(
            "import 'flutter_core.dart';\n\n"
            f"class FlutterView{idx} {{\n"
            f"  int evaluate(int stepCount) {{\n"
            f"    return FlutterCore.computeMetric(stepCount + {idx});\n"
            "  }\n"
            "}\n",
            encoding="utf-8",
        )

    # Configure repo branding rules (101-110) out of synthetic third-party monorepo fixture
    # while keeping all code, AST, security, and UI rules (1-100, 111-115) strictly active.
    (root_dir / ".aitools.toml").write_text(
        '[linter]\nprofile = "strict"\nskip = [101, 102, 103, 104, 105, 106, 107, 108, 109, 110]\n',
        encoding="utf-8",
    )

    return anchors


def _run_linter(repo_dir: Path, report_file: Path, cache_file: Path, extra_args: list[str]) -> tuple[int, float, str]:
    argv = ["ai_linter.py", str(repo_dir), "--level", "strict", "--no-ruff", "--report", str(report_file)] + extra_args
    start = time.perf_counter()
    with patch("adt.linter.engine.CACHE_PATH", cache_file):
        with patch.object(sys, "argv", argv):
            exit_code = ai_linter.main()
    elapsed = time.perf_counter() - start
    report_text = report_file.read_text(encoding="utf-8") if report_file.is_file() else ""
    return exit_code, elapsed, report_text


class TestMonorepoBenchmark(unittest.TestCase):
    """Benchmark and false-positive regression checks across 7-language monorepos."""

    def setUp(self) -> None:
        self.temp_dir = Path(tempfile.mkdtemp()).resolve()
        self.repo_dir = self.temp_dir / "monorepo"
        self.repo_dir.mkdir(parents=True, exist_ok=True)
        self.anchors = create_synthetic_monorepo(self.repo_dir, modules_per_lang=20)
        _init_git_repo(self.repo_dir)
        self.report_file = self.temp_dir / "bench_report.txt"
        self.cache_file = self.temp_dir / "bench_cache.json"
        self.bench_results: dict[str, float] = {}

    def tearDown(self) -> None:
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_monorepo_lint_zero_false_positives_and_speedups(self) -> None:
        cold_code, cold_sec, cold_report = _run_linter(
            self.repo_dir,
            self.report_file,
            self.cache_file,
            ["--full"],
        )
        self.assertEqual(cold_code, 0, f"Unexpected cold lint violations:\n{cold_report}")

        warm_code, warm_sec, warm_report = _run_linter(
            self.repo_dir,
            self.report_file,
            self.cache_file,
            ["--full"],
        )
        self.assertEqual(warm_code, 0, f"Unexpected warm lint violations:\n{warm_report}")
        self.assertLess(warm_sec, cold_sec, f"Warm cached lint ({warm_sec:.3f}s) should beat cold ({cold_sec:.3f}s)")

        # Modify a single TypeScript file cleanly and benchmark default --diff run.
        ts_mod_1 = self.repo_dir / "packages" / "web-ui" / "src" / "ts_mod_1.tsx"
        ts_mod_1.write_text(
            "import { tsCoreCompute } from './ts_core_0';\n\n"
            "export function tsFeature_1(inputCount: number): number {\n"
            "  return tsCoreCompute(inputCount + 2);\n"
            "}\n",
            encoding="utf-8",
        )
        diff_code, diff_sec, diff_report = _run_linter(
            self.repo_dir,
            self.report_file,
            self.cache_file,
            ["--diff"],
        )
        self.assertEqual(diff_code, 0, f"Unexpected diff lint violations:\n{diff_report}")
        self.assertLess(diff_sec, cold_sec, f"Diff lint ({diff_sec:.3f}s) should beat cold full ({cold_sec:.3f}s)")
        self.bench_results["cold_sec"] = cold_sec
        self.bench_results["warm_sec"] = warm_sec
        self.bench_results["diff_sec"] = diff_sec

    def test_code_review_graph_seven_languages_and_scaling(self) -> None:
        t0 = time.perf_counter()
        graph = code_review_graph.build_code_graph(self.repo_dir, multi_language=True)
        graph_1x_sec = time.perf_counter() - t0

        self.assertGreaterEqual(len(graph), 140)
        for lang_name, anchor_path in self.anchors.items():
            rel_anchor = anchor_path.resolve().relative_to(self.repo_dir.resolve()).as_posix()
            self.assertIn(rel_anchor, graph, f"Missing {lang_name} anchor {rel_anchor}")
            self.assertGreater(
                len(graph[rel_anchor]["dependents"]),
                5,
                f"Expected direct dependents in graph for {lang_name}, got {graph[rel_anchor]}",
            )
        blast = code_review_graph.analyze_blast_radius(
            self.repo_dir,
            self.anchors["python"],
            multi_language=True,
        )
        self.assertGreater(
            len(blast["transitive_dependents"]),
            10,
            f"Expected transitive dependents in blast radius, got {blast}",
        )

        # Compare O(N) scaling cleanly across 214 (1x) vs 424 (2x) multi-language files.
        repo_1x_bench = self.temp_dir / "monorepo_1x_bench"
        repo_1x_bench.mkdir(parents=True, exist_ok=True)
        create_synthetic_monorepo(repo_1x_bench, modules_per_lang=30)

        repo_2x = self.temp_dir / "monorepo_2x"
        repo_2x.mkdir(parents=True, exist_ok=True)
        create_synthetic_monorepo(repo_2x, modules_per_lang=60)

        code_review_graph.build_code_graph(repo_1x_bench, multi_language=True)
        code_review_graph.build_code_graph(repo_2x, multi_language=True)

        timings_1x: list[float] = []
        timings_2x: list[float] = []
        graph_1x_warm: dict[str, dict] = {}
        graph_2x: dict[str, dict] = {}
        for _ in range(3):
            t0_warm = time.perf_counter()
            graph_1x_warm = code_review_graph.build_code_graph(repo_1x_bench, multi_language=True)
            timings_1x.append(time.perf_counter() - t0_warm)

            t1 = time.perf_counter()
            graph_2x = code_review_graph.build_code_graph(repo_2x, multi_language=True)
            timings_2x.append(time.perf_counter() - t1)

        graph_1x_sec = min(timings_1x)
        graph_2x_sec = min(timings_2x)

        self.assertGreaterEqual(len(graph_1x_warm), 210)
        self.assertGreaterEqual(len(graph_2x), 420)
        ratio = graph_2x_sec / max(graph_1x_sec, 0.02)
        self.assertLess(ratio, 3.5, f"Graph build scaled superlinearly: 1x={graph_1x_sec:.3f}s, 2x={graph_2x_sec:.3f}s")
        self.bench_results["graph_1x_sec"] = graph_1x_sec
        self.bench_results["graph_2x_sec"] = graph_2x_sec


def run_benchmark_report() -> int:
    """Execute benchmark suite and report measured timings to stdout."""
    temp_dir = Path(tempfile.mkdtemp()).resolve()
    try:
        repo_1x = temp_dir / "monorepo_1x"
        repo_1x.mkdir(parents=True, exist_ok=True)
        create_synthetic_monorepo(repo_1x, modules_per_lang=20)
        _init_git_repo(repo_1x)
        report_file = temp_dir / "bench_report.txt"
        cache_file = temp_dir / "bench_cache.json"

        _, cold_sec, _ = _run_linter(repo_1x, report_file, cache_file, ["--full"])
        _, warm_sec, _ = _run_linter(repo_1x, report_file, cache_file, ["--full"])
        ts_mod_1 = repo_1x / "packages" / "web-ui" / "src" / "ts_mod_1.tsx"
        ts_mod_1.write_text(
            "import { tsCoreCompute } from './ts_core_0';\n\n"
            "export function tsFeature_1(inputCount: number): number {\n"
            "  return tsCoreCompute(inputCount + 3);\n"
            "}\n",
            encoding="utf-8",
        )
        _, diff_sec, _ = _run_linter(repo_1x, report_file, cache_file, ["--diff"])

        code_review_graph.build_code_graph(repo_1x, multi_language=True)
        t0 = time.perf_counter()
        graph_1x = code_review_graph.build_code_graph(repo_1x, multi_language=True)
        graph_1x_sec = time.perf_counter() - t0

        repo_2x = temp_dir / "monorepo_2x"
        repo_2x.mkdir(parents=True, exist_ok=True)
        create_synthetic_monorepo(repo_2x, modules_per_lang=40)
        code_review_graph.build_code_graph(repo_2x, multi_language=True)
        t1 = time.perf_counter()
        graph_2x = code_review_graph.build_code_graph(repo_2x, multi_language=True)
        graph_2x_sec = time.perf_counter() - t1

        summary = {
            "files_1x": len(graph_1x),
            "files_2x": len(graph_2x),
            "lint_cold_sec": round(cold_sec, 4),
            "lint_warm_sec": round(warm_sec, 4),
            "lint_diff_sec": round(diff_sec, 4),
            "graph_1x_sec": round(graph_1x_sec, 4),
            "graph_2x_sec": round(graph_2x_sec, 4),
        }
        print(json.dumps(summary, indent=2))  # noqa: 25
        return 0
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


if __name__ == "__main__":
    if "--report-timings" in sys.argv:
        sys.exit(run_benchmark_report())
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(TestMonorepoBenchmark)
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    sys.exit(0 if result.wasSuccessful() else 1)
