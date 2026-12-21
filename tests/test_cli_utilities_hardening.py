"""Comprehensive hardening regression tests for all 16 secondary CLI utilities."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from adt.tools import boost_types
from adt.tools import check_dependencies
from adt.triage import continue_work
from adt.triage import deep_dive
from adt.tools import diagram_generator
from adt.tools import humanizer_tool
from adt.context import memory_tool
from adt.tools import prune_dead_code
from adt.cli import standardize as repo_standardizer
from adt.cli import rollback
from adt.tools import secret_sanitizer
from adt.context import token_budget
from adt.tools import type_coverage


class TestCliUtilitiesHardening(unittest.TestCase):
    """Stress-test secondary CLI tools on edge inputs, symlinks, non-UTF-8, traversal, and exit codes."""

    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory(prefix="adt-hardening-")
        self.ws = Path(self.tmp_dir.name).resolve()

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    _SCRIPT_TO_MODULE = {
        "fast_search.py": "adt.context.fast_search",
        "slice_file.py": "adt.context.slice_file",
        "redact_diff.py": "adt.context.redact_diff",
        "pack_context.py": "adt.context.pack_context",
        "token_budget.py": "adt.context.token_budget",
        "clean_encoding.py": "adt.tools.clean_encoding",
        "rollback.py": "adt.cli.rollback",
        "type_coverage.py": "adt.tools.type_coverage",
        "ast_complexity.py": "adt.tools.ast_complexity",
        "check_variable_names.py": "adt.tools.check_variable_names",
        "spell_checker.py": "adt.tools.spell_checker",
        "todo_finder.py": "adt.tools.todo_finder",
        "dead_assets.py": "adt.tools.dead_assets",
        "unused_symbols.py": "adt.tools.unused_symbols",
        "env_validator.py": "adt.tools.env_validator",
        "format_tables.py": "adt.tools.format_tables",
        "schema_validator.py": "adt.tools.schema_validator",
        "minify_instructions.py": "adt.context.minify_instructions",
        "git_summary.py": "adt.context.git_summary",
        "grep_keywords.py": "adt.context.grep_keywords",
        "dir_overview.py": "adt.context.dir_overview",
        "import_graph.py": "adt.tools.import_graph",
        "branch_auditor.py": "adt.context.branch_auditor",
        "changelog_generator.py": "adt.context.changelog_generator",
        "benchmark_runner.py": "adt.cli.benchmark",
        "repo_standardizer.py": "adt.cli.standardize",
        "check_dependencies.py": "adt.tools.check_dependencies",
        "secret_sanitizer.py": "adt.tools.secret_sanitizer",
        "prune_dead_code.py": "adt.tools.prune_dead_code",
        "boost_types.py": "adt.tools.boost_types",
        "repo_map.py": "adt.context.repo_map",
    }

    def _run_script(self, script_name: str, args: list[str], cwd: Path | None = None, stdin_text: str | None = None) -> subprocess.CompletedProcess[str]:
        mod = self._SCRIPT_TO_MODULE.get(script_name, f"adt.tools.{Path(script_name).stem}")
        env = dict(os.environ)
        env["PYTHONPATH"] = str(REPO_ROOT / "src") + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
        return subprocess.run(
            [sys.executable, "-m", mod] + args,
            cwd=str(cwd or self.ws),
            env=env,
            input=stdin_text,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            check=False,
        )

    def _try_symlink(self, link_path: Path, target_path: Path) -> bool:
        try:
            link_path.symlink_to(target_path)
            return True
        except (OSError, NotImplementedError):
            return False

    def test_fast_search_hardening(self) -> None:
        """fast_search: missing path exit 1, bad args exit 1, CRLF/binary/non-UTF-8, names-only max-results."""
        self.assertEqual(self._run_script("fast_search.py", ["needle", str(self.ws / "missing")]).returncode, 1)
        self.assertEqual(self._run_script("fast_search.py", ["needle", str(self.ws), "-C", "-1"]).returncode, 1)
        self.assertEqual(self._run_script("fast_search.py", ["needle", str(self.ws), "-m", "0"]).returncode, 1)

        (self.ws / "crlf.py").write_bytes(b"hit = 'needle'\r\nother = 1\r\n")
        (self.ws / "latin1.txt").write_bytes(b"\xff\xfe needle line\n")
        (self.ws / "bin.dat").write_bytes(b"\x00\x01needle\x00")
        (self.ws / "extra1.py").write_text("needle\n", encoding="utf-8")
        (self.ws / "extra2.py").write_text("needle\n", encoding="utf-8")

        res = self._run_script("fast_search.py", ["needle", str(self.ws), "--names-only", "-m", "2"])
        self.assertEqual(res.returncode, 0)
        listed_files = [ln for ln in res.stdout.splitlines() if ln.strip() and not ln.startswith("[!]")]
        self.assertEqual(len(listed_files), 2)
        self.assertNotIn("bin.dat", res.stdout)

    def test_dir_overview_hardening(self) -> None:
        """dir_overview: empty dir, --ext filter connectors, broken/cyclic symlinks, missing target."""
        empty = self.ws / "empty"
        empty.mkdir()
        res_empty = self._run_script("dir_overview.py", [str(empty)])
        self.assertEqual(res_empty.returncode, 0)
        self.assertIn("empty/", res_empty.stdout)

        self.assertEqual(self._run_script("dir_overview.py", [str(self.ws / "nope")]).returncode, 1)

        (self.ws / "keep.py").write_text("x = 1\n", encoding="utf-8")
        (self.ws / "skip.txt").write_text("ignored\n", encoding="utf-8")
        self._try_symlink(self.ws / "broken_link", self.ws / "does_not_exist")
        self._try_symlink(self.ws / "loop_dir", self.ws)

        res = self._run_script("dir_overview.py", [str(self.ws), "--ext", "py", "--stats"])
        self.assertEqual(res.returncode, 0)
        self.assertIn("keep.py", res.stdout)
        self.assertNotIn("skip.txt", res.stdout)

    def test_token_budget_hardening(self) -> None:
        """token_budget: empty file tokens==0, missing target exit 1, negative threshold exit 1."""
        self.assertEqual(token_budget.estimate_tokens("")["tokens"], 0)
        self.assertEqual(self._run_script("token_budget.py", [str(self.ws / "missing")]).returncode, 1)
        self.assertEqual(self._run_script("token_budget.py", [str(self.ws), "--threshold", "-5"]).returncode, 1)

        (self.ws / "empty.txt").write_text("", encoding="utf-8")
        (self.ws / "bin.bin").write_bytes(b"\x00\x01\x02")
        res = self._run_script("token_budget.py", [str(self.ws), "--chart"])
        self.assertEqual(res.returncode, 0)

    def test_rollback_hardening(self) -> None:
        """rollback: traversal rejection, corrupt checkpoint diff/restore exit 1, posix paths."""
        (self.ws / "app.py").write_text("val = 1\n", encoding="utf-8")
        with self.assertRaises(ValueError):
            rollback.save_checkpoint(self.ws, "../escape")

        bad_save = self._run_script("rollback.py", ["save", "../escape"])
        self.assertEqual(bad_save.returncode, 1)

        cp_dir = self.ws / ".ai_checkpoints"
        cp_dir.mkdir(exist_ok=True)
        (cp_dir / "evil.json").write_text(
            json.dumps({"name": "evil", "files": {"../../outside.txt": "pwn"}}),
            encoding="utf-8",
        )
        self.assertFalse(rollback.restore_checkpoint(self.ws, "evil"))
        self.assertEqual(self._run_script("rollback.py", ["restore", "evil"]).returncode, 1)

        (cp_dir / "corrupt.json").write_text("{not valid json", encoding="utf-8")
        self.assertEqual(self._run_script("rollback.py", ["diff", "corrupt"]).returncode, 1)

        saved = rollback.save_checkpoint(self.ws, "clean_snap")
        self.assertEqual(saved, "clean_snap")
        (self.ws / "app.py").write_text("val = 2\n", encoding="utf-8")
        self.assertEqual(self._run_script("rollback.py", ["diff", "clean_snap"]).returncode, 0)
        self.assertTrue(rollback.restore_checkpoint(self.ws, "clean_snap"))
        self.assertEqual((self.ws / "app.py").read_text(encoding="utf-8"), "val = 1\n")

    def test_secret_sanitizer_hardening(self) -> None:
        """secret_sanitizer: --exclude applies to scan_directory, findings mask raw secret, --mask rejects dir."""
        ex_dir = self.ws / "ignored_dir"
        ex_dir.mkdir()
        fake_key = "ghp_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8"
        (ex_dir / "leak.py").write_text(f"TOKEN = '{fake_key}'\n", encoding="utf-8")

        res_excluded = self._run_script("secret_sanitizer.py", [str(self.ws), "--exclude", "ignored_dir"])
        self.assertEqual(res_excluded.returncode, 0)

        res_found = self._run_script("secret_sanitizer.py", [str(self.ws)])
        self.assertEqual(res_found.returncode, 1)
        self.assertNotIn(fake_key, res_found.stdout)

        self.assertEqual(self._run_script("secret_sanitizer.py", [str(self.ws), "--mask"]).returncode, 1)
        self.assertEqual(secret_sanitizer.scan_directory(self.ws, excludes={"ignored_dir"}), {})

    def test_check_dependencies_hardening(self) -> None:
        """check_dependencies: inline comments & != in requirements, pip flags, no substring false negatives."""
        self.assertEqual(check_dependencies.clean_package_name("requests!=2.1.0 # pinned"), "requests")
        req = self.ws / "requirements.txt"
        req.write_text("--extra-index-url https://example.com\nrequests!=2.0.0 # inline\n", encoding="utf-8")
        self.assertEqual(check_dependencies.parse_requirements_file(req), {"requests"})

        (self.ws / "app.py").write_text("import fake_json_sub\n", encoding="utf-8")
        res = check_dependencies.scan_dependencies(self.ws, project_root=self.ws)
        self.assertIn("fake_json_sub", res["hallucinated"])

    def test_prune_dead_code_preserves_aliases_and_non_utf8(self) -> None:
        """prune_dead_code: keeps 'as alias' on partial prune and skips non-UTF-8 files safely."""
        mod = self.ws / "aliases.py"
        mod.write_text("from math import sqrt as s, sin as unused_sin\nprint(s(9))\n", encoding="utf-8")
        changed, _ = prune_dead_code.prune_unused_imports_in_file(mod, dry_run=False)
        self.assertEqual(changed, 1)
        self.assertEqual(mod.read_text(encoding="utf-8"), "from math import sqrt as s\nprint(s(9))\n")

        raw_bad = b"import unused_mod\n# \xff\xfe\n"
        bad_file = self.ws / "nonutf8.py"
        bad_file.write_bytes(raw_bad)
        self.assertEqual(prune_dead_code.prune_unused_imports_in_file(bad_file, dry_run=False), (0, []))
        self.assertEqual(bad_file.read_bytes(), raw_bad)

    def test_boost_types_posonly_kwonly_and_future_imports(self) -> None:
        """boost_types: preserves posonly '/', kwonly '*', ':=' string defaults, and __future__ order."""
        src = (
            '"""Doc."""\n'
            "from __future__ import annotations\n\n"
            "def f(a=1, /, b=':)', *, flag=True, items=None):\n"
            "    if flag:\n"
            "        return items\n"
            "    return None\n"
        )
        target = self.ws / "sig.py"
        target.write_text(src, encoding="utf-8")
        count, _ = boost_types.boost_file(target, fix=True, fallback_any=True)
        self.assertGreater(count, 0)
        updated = target.read_text(encoding="utf-8")
        self.assertIn("from typing import Any", updated)
        self.assertLess(updated.index("from __future__ import annotations"), updated.index("from typing import Any"))
        self.assertIn("a: int = 1, /, b: str = ':)', *, flag: bool = True, items: Any | None = None", updated)

    def test_type_coverage_missing_and_corrupt_files(self) -> None:
        """type_coverage: missing path exits 1; skips corrupt/non-UTF-8 files without crashing."""
        self.assertEqual(type_coverage.main([str(self.ws / "missing")]), 1)
        (self.ws / "good.py").write_text("def ok(val: int) -> int:\n    return val\n", encoding="utf-8")
        (self.ws / "bad.py").write_bytes(b"def broken(\xff\xfe):\n")
        self.assertEqual(type_coverage.main([str(self.ws)]), 0)

    def test_link_checker_hardening(self) -> None:
        """link_checker: ignores inline backticks, handles query & URL encoding, exits 1 on missing path."""
        self.assertEqual(self._run_script("link_checker.py", [str(self.ws / "missing")]).returncode, 1)
        doc_dir = self.ws / "docs"
        doc_dir.mkdir()
        (doc_dir / "my guide.md").write_text("# My Section\n\nOk.\n", encoding="utf-8")
        readme = self.ws / "README.md"
        readme.write_text(
            "Inline `[broken](missing.md)` ignored.\n"
            "Real [guide](docs/my%20guide.md?raw=1#my-section).\n"
            "Phone [call](tel:+15551234).\n",
            encoding="utf-8",
        )
        self.assertEqual(self._run_script("link_checker.py", [str(self.ws)]).returncode, 0)

    def test_humanizer_preserves_code_and_trailing_newline(self) -> None:
        """humanizer_tool: ignores fenced & inline code tells, preserves trailing newline, rejects binary."""
        doc = self.ws / "guide.md"
        doc.write_text(
            "This `pivotal` word is in code.\n"
            "```markdown\nIn today's fast-paced world, this is pivotal — ignore.\n```\n"
            "This serves as a pivotal example\u2014fix this.\n",
            encoding="utf-8",
        )
        violations = humanizer_tool.audit_ai_tells(doc.read_text(encoding="utf-8"))
        self.assertTrue(all(v[2] == 5 for v in violations), f"Unexpected code block violations: {violations}")
        self.assertEqual(self._run_script("humanizer_tool.py", [str(doc), "--fix"]).returncode, 0)
        fixed = doc.read_text(encoding="utf-8")
        self.assertTrue(fixed.endswith("\n"))
        self.assertIn("In today's fast-paced world, this is pivotal", fixed)

        bin_f = self.ws / "bin.dat"
        bin_f.write_bytes(b"\x00\x01\x02")
        self.assertEqual(self._run_script("humanizer_tool.py", [str(bin_f)]).returncode, 1)

    def test_diagram_generator_xml_validity_and_errors(self) -> None:
        """diagram_generator: quadrant & escaped node IDs parse as valid XML; invalid --data exits 1."""
        for dtype in diagram_generator.DIAGRAM_TYPES:
            res = self._run_script("diagram_generator.py", [dtype])
            self.assertEqual(res.returncode, 0, res.stderr)
            ET.fromstring(res.stdout)

        svg_flow = diagram_generator.generate_flowchart([('a"b<c>', "Label & <1>")], [], title="T & Q")
        ET.fromstring(svg_flow)
        self.assertEqual(self._run_script("diagram_generator.py", ["flow", "--data", "{bad"]).returncode, 1)

    def test_memory_tool_traversal_and_validation(self) -> None:
        """memory_tool: rejects path traversal project names and blank topic/note."""
        orig_dir = memory_tool.MEMORY_DIR
        memory_tool.MEMORY_DIR = self.ws / "mem"
        try:
            with self.assertRaises(ValueError):
                memory_tool.record_memory("topic", "note", project_name="../escape")
            with self.assertRaises(ValueError):
                memory_tool.record_memory("   ", "note")
            memory_tool.record_memory("arch", "Use stdlib", project_name="demo")
            self.assertTrue((memory_tool.MEMORY_DIR / "projects" / "demo.md").is_file())
            self.assertIn("demo.md", memory_tool.get_memory_summary())
        finally:
            memory_tool.MEMORY_DIR = orig_dir

    def test_deep_dive_continue_and_standardizer(self) -> None:
        """deep_dive, continue_work, and repo_standardizer handle temp workspaces and bad targets."""
        test_parent = self.ws / "test_project_root"
        test_parent.mkdir()
        (test_parent / "app.py").write_text("def run() -> int:\n    return 1\n", encoding="utf-8")
        survey = deep_dive.collect_survey(test_parent)
        self.assertEqual(survey["source_code_files"], 1)
        self.assertEqual(survey["test_files"], 0)
        self.assertEqual(deep_dive.main([str(self.ws / "missing")]), 1)

        cp_dir = test_parent / ".ai_checkpoints"
        cp_dir.mkdir()
        (cp_dir / "snap_one.json").write_text("{}", encoding="utf-8")
        (test_parent / "lint_report_demo.txt").write_text("report", encoding="utf-8")
        state = continue_work.collect_recovery_state(test_parent)
        self.assertIn("snap_one", state["checkpoints"])
        self.assertIn("lint_report_demo.txt", state["pending_lint_reports"])
        self.assertEqual(continue_work.main([str(self.ws / "missing")]), 1)

        self.assertEqual(repo_standardizer.run_status_all(self.ws / "no_such_dir"), 1)
        actions = repo_standardizer.standardize_repo(test_parent, "DemoApp", dry_run=True)
        self.assertGreater(len(actions), 0)


if __name__ == "__main__":
    unittest.main()
