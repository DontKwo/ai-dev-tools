"""Unit tests for token_compressor.py."""

from __future__ import annotations

import io
import json
import subprocess
import sys
import unittest
from unittest.mock import patch

from adt.context.token_compressor import (
    _compress_git_diff,
    compress_caveman,
    compress_command_output,
    compress_compiler_warnings,
    compress_git_log,
    compress_git_status,
    compress_json_output,
    compress_test_output,
    main as compressor_main,
    run_and_compress,
    stdin_has_data,
)


class TestTokenCompressor(unittest.TestCase):

    def test_compress_git_status_verbose_and_short(self) -> None:
        raw_status = (
            "On branch main\n"
            "Changes not staged for commit:\n"
            "\tmodified:   app.py\n"
            "\tmodified:   config.json\n"
            "Untracked files:\n"
            "\tLICENSE\n"
        )
        res = compress_git_status(raw_status)
        self.assertIn("Branch: main", res)
        self.assertIn("app.py", res)
        self.assertIn("LICENSE", res)

        short_res = compress_git_status("## main...origin/main\n M src/ui.py\n?? README.md\n")
        self.assertIn("Branch: main", short_res)
        self.assertIn("src/ui.py", short_res)
        self.assertIn("README.md", short_res)

    def test_compress_test_output_pass_and_ansi_strip(self) -> None:
        raw_output = (
            "\x1b[32m............................................\x1b[0m\n"
            "----------------------------------------------------------------------\n"
            "Ran 44 tests in 0.814s\n\nOK\n"
        )
        res = compress_test_output(raw_output)
        self.assertIn("[PASS]", res)
        self.assertIn("Ran 44 tests in 0.814s", res)
        self.assertNotIn("\x1b[32m", res)

    def test_compress_test_output_failure(self) -> None:
        raw_output = (
            "....F....\n"
            "FAIL: test_something (tests.test_app)\n"
            "Traceback (most recent call last):\n"
            "  File 'test.py', line 10, in test_something\n"
            "    self.assertEqual(1, 2)\n"
            "AssertionError: 1 != 2\n"
            "FAILED (failures=1)\n"
        )
        res = compress_test_output(raw_output)
        self.assertIn("FAIL: test_something", res)
        self.assertIn("AssertionError", res)

    def test_compress_compiler_warnings_dedupes(self) -> None:
        raw_warnings = (
            "src/a.rs:10:5: warning: unused variable `x`\n"
            "src/b.rs:24:9: warning: unused variable `x`\n"
            "src/c.rs:3:1: warning: unused variable `x`\n"
        )
        res = compress_compiler_warnings(raw_warnings)
        self.assertIn("(x3)", res)

    def test_compress_json_output_folds_large_arrays(self) -> None:
        rows = [{"id": idx, "name": f"item-{idx}", "status": "ok"} for idx in range(30)]
        raw_json = json.dumps(rows)
        folded = compress_json_output(raw_json)
        self.assertIsNotNone(folded)
        assert folded is not None
        self.assertIn("_folded_array_len", folded)
        self.assertIn("_schema_keys", folded)
        compressed, ratio = compress_command_output("curl api", raw_json)
        self.assertGreater(ratio, 0.3)
        self.assertIn("30", compressed)

    def test_compress_command_output_savings_and_run_cli(self) -> None:
        long_pass = ".\n" * 200 + "Ran 200 tests in 2.0s\nOK\n"
        compressed, savings = compress_command_output("pytest", long_pass)
        self.assertIn("[PASS]", compressed)
        self.assertGreater(savings, 0.5)

        out_buf = io.StringIO()
        with patch.object(sys, "stdout", out_buf):
            code = compressor_main(["--run", "--", sys.executable, "-c", "print('ok\\nok')"])
        self.assertEqual(code, 0)
        self.assertIn("RTK-Filter", out_buf.getvalue())

    def test_compress_git_log(self) -> None:
        raw_log = (
            "commit 9f8e7d6c5b4a321\n"
            "Author: Jane Doe <jane@example.com>\n"
            "Date:   Mon Nov 30 11:00:00 2026\n"
            "\n"
            "    feat: add ultra-fast tokenizer\n"
        )
        res = compress_git_log(raw_log)
        self.assertIn("9f8e7d6c", res)
        self.assertIn("Jane Doe", res)
        self.assertIn("feat: add ultra-fast tokenizer", res)

    def test_compress_piped_filter_cli(self) -> None:
        out_buf = io.StringIO()
        fake_stdin = io.StringIO("On branch main\nnothing to commit, working tree clean\n")
        with patch.object(sys, "stdout", out_buf), patch.object(sys, "stdin", fake_stdin):
            code = compressor_main(["-", "git status"])
        self.assertEqual(code, 0)
        self.assertIn("Working tree clean.", out_buf.getvalue())

    def test_stdin_has_data_callable(self) -> None:
        self.assertIsInstance(stdin_has_data(), bool)

    def test_compress_git_diff_reduction(self) -> None:
        diff_text = (
            "diff --git a/app.py b/app.py\n"
            "index 123..456 100644\n"
            "--- a/app.py\n"
            "+++ b/app.py\n"
            "@@ -1,4 +1,4 @@\n"
            "-old_line\n"
            "+new_line\n"
            " unchanged_context\n"
        )
        res = _compress_git_diff(diff_text)
        self.assertIn("-old_line", res)
        self.assertIn("+new_line", res)
        self.assertNotIn("unchanged_context", res)

        compressed, savings = compress_command_output("git diff", diff_text)
        self.assertIn("+new_line", compressed)
        self.assertGreater(savings, 0.0)

    def test_compress_compiler_command(self) -> None:
        output = (
            "src/main.rs:1:1: warning: unused variable `a`\n"
            "src/lib.rs:2:2: warning: unused variable `a`\n"
            "Finished dev build\n"
        )
        compressed, savings = compress_command_output("cargo check", output)
        self.assertIn("(x2)", compressed)
        self.assertIn("Finished dev build", compressed)

    def test_compress_caveman_mode(self) -> None:
        sample = "Sure thing! As requested, keep in mind that the server is ready."
        res = compress_caveman(sample)
        self.assertEqual(res, "the server is ready.")

    def test_stdin_has_data_mocked_unix_select(self) -> None:
        with patch("sys.platform", "linux"), patch("select.select", return_value=([sys.stdin], [], [])):
            self.assertTrue(stdin_has_data())
        with patch("sys.platform", "linux"), patch("select.select", return_value=([], [], [])):
            self.assertFalse(stdin_has_data())

    def test_pytest_failures_preserved_and_binary_safe(self) -> None:
        raw_pytest = (
            "===== test session starts =====\n"
            + "\n".join(f"tests/test_ok_{idx}.py::test_pass PASSED" for idx in range(15))
            + "\n===== FAILURES =====\n"
            "_____ test_boom _____\n"
            "    assert 1 == 2\n"
            "E   AssertionError: assert 1 == 2\n"
            "===== 1 failed, 15 passed in 0.42s =====\n"
        )
        compressed = compress_test_output(raw_pytest)
        self.assertIn("FAILURES", compressed)
        self.assertIn("AssertionError", compressed)

        binary_out, _ = compress_command_output("cat blob.bin", "\x00\x01\x02binary")
        self.assertIn("Binary output omitted", binary_out)

    def test_run_and_compress_handles_timeout_and_missing_executable(self) -> None:
        with patch("subprocess.run", side_effect=subprocess.TimeoutExpired(cmd="slow", timeout=5)):
            code, out, _ = run_and_compress(["slow"], timeout_sec=5)
            self.assertEqual(code, 124)
            self.assertIn("timed out", out)

        with patch("subprocess.run", side_effect=FileNotFoundError("no such binary")):
            code, out, _ = run_and_compress(["missing-bin"])
            self.assertEqual(code, 1)
            self.assertIn("execution failed", out.lower())

    def test_vitest_failure_and_caveman_compress(self) -> None:
        vitest_fail = " Test Files  1 failed (1)\n Tests  1 failed | 2 passed\nSyntaxError: Unexpected token\n"
        res = compress_test_output(vitest_fail)
        self.assertFalse(res.startswith("[PASS]"))
        self.assertIn("failed", res)
        caveman_out, _ = compress_command_output("echo", "Certainly! Keep in mind that ok.", caveman=True)
        self.assertEqual(caveman_out.strip(), "ok.")


if __name__ == "__main__":
    unittest.main()
