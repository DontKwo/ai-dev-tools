"""Unit tests for context_mode.py (bounded exec, FTS5 search, and compaction continuity)."""

from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest

from adt.context.context_mode import (
    build_continuity_summary,
    ctx_exec_script,
    ctx_execute,
    index_workspace,
    record_session_event,
    search_index,
)


class TestContextMode(unittest.TestCase):

    def test_ctx_execute_bounds_and_compresses(self) -> None:
        script = "for idx in range(120): print(f'row_{idx}_unique')"
        result = ctx_execute([sys.executable, "-c", script], max_lines=16)
        self.assertEqual(result["exit_code"], 0)
        self.assertIn("omitted by ctx_execute", result["summary"])

    def test_fts5_index_and_bm25_search(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "aerospace.py").write_text(
                "def nozzle_expansion_ratio(pressure_bar: float) -> float:\n    return pressure_bar * 2.5\n",
                encoding="utf-8",
            )
            (root / "README.md").write_text("# Demo Guide\nUse nozzle_expansion_ratio for engine sizing.\n", encoding="utf-8")
            db_path = root / "test_ctx.sqlite"
            stats = index_workspace(root, db_path=db_path)
            self.assertEqual(stats["indexed"], 2)

            second = index_workspace(root, db_path=db_path)
            self.assertEqual(second["indexed"], 0)
            self.assertEqual(second["unchanged"], 2)

            hits = search_index("nozzle_expansion_ratio", root, db_path=db_path)
            self.assertGreaterEqual(len(hits), 1)
            punct_hits = search_index("nozzle-expansion!?", root, db_path=db_path)
            self.assertIsInstance(punct_hits, list)

    def test_session_continuity_recovery(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            db_path = root / "test_ctx.sqlite"
            record_session_event(root, "edit", "Refactored token compressor", files=["scripts/token_compressor.py"], db_path=db_path)
            summary = build_continuity_summary(root, db_path=db_path)
            self.assertIn("Refactored token compressor", summary)
            self.assertIn("scripts/token_compressor.py", summary)

    def test_search_index_incremental_refresh_and_missing_exec(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            target = root / "module.py"
            target.write_text("def initial_symbol() -> int:\n    return 1\n", encoding="utf-8")
            db_path = root / "test_ctx.sqlite"
            index_workspace(root, db_path=db_path)

            target.write_text("def updated_turbine_symbol() -> int:\n    return 2\n", encoding="utf-8")
            hits = search_index("updated_turbine_symbol", root, db_path=db_path)
            self.assertTrue(any("module.py" in item["path"] for item in hits))

        err_res = ctx_execute(["definitely_nonexistent_command_xyz_123"])
        self.assertEqual(err_res["exit_code"], 1)
        self.assertIn("execution failed", err_res["summary"].lower())

    def test_unicode_query_search_and_readonly_missing_db(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            missing_db = root / "missing.sqlite"
            hits = search_index("naïve café", root, db_path=missing_db, auto_index=False)
            self.assertEqual(hits, [])
            self.assertFalse(missing_db.exists())
            (root / "notes.md").write_text("# Notes\nSupport café tokenization cleanly.\n", encoding="utf-8")
            found = search_index("café", root, db_path=missing_db, auto_index=True)
            self.assertTrue(any("notes.md" in item["path"] for item in found))

    def test_prefix_fts5_fallback_and_exec_script(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "symbols.py").write_text("def compress_command_output() -> str:\n    return 'ok'\n", encoding="utf-8")
            db_path = root / "prefix.sqlite"
            hits = search_index("compress_comm", root, db_path=db_path)
            self.assertTrue(any("symbols.py" in item["path"] for item in hits))

        py_res = ctx_exec_script("python", "print(sum(range(5)))")
        self.assertEqual(py_res["exit_code"], 0)
        self.assertEqual(py_res["summary"].strip(), "10")

        bad_lang = ctx_exec_script("brainfuck", "+++")
        self.assertEqual(bad_lang["exit_code"], 1)
        self.assertIn("Unsupported script language", bad_lang["summary"])


if __name__ == "__main__":
    unittest.main()
