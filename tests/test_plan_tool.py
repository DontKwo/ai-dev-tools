"""Tests for sequential temporary plan tool, CLI wiring, MCP integration, and cutoff recovery."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from adt.cli.main import main as adt_main
from adt.context.plan_tool import (
    add_plan_step,
    append_plan_note,
    create_plan_document,
    finish_plan,
    get_plan_dir,
    get_plan_path,
    grep_plan,
    list_active_plans,
    main as plan_main,
    mark_step_status,
    parse_plan_text,
    query_next_step,
    query_section,
    query_step_by_number,
)
from adt.mcp.server import handle_tool_call
from adt.triage.continue_work import collect_recovery_state


class TestPlanTool(unittest.TestCase):
    """Verify deterministic non-repo plans, sequential queries, markers, and cleanup."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="adt-plan-test-")
        self.base = Path(self.tmp.name).resolve()
        self.ws = self.base / "sample-repo"
        self.plan_store = self.base / "external-plans"
        self.ws.mkdir(parents=True)
        self.plan_store.mkdir(parents=True)
        self._orig_env = os.environ.get("ADT_PLAN_DIR")
        os.environ["ADT_PLAN_DIR"] = str(self.plan_store)

    def tearDown(self) -> None:
        if self._orig_env is None:
            os.environ.pop("ADT_PLAN_DIR", None)
        else:
            os.environ["ADT_PLAN_DIR"] = self._orig_env
        self.tmp.cleanup()

    def test_deterministic_non_repo_path(self) -> None:
        path1 = get_plan_path(self.ws)
        path2 = get_plan_path(self.ws)
        self.assertEqual(path1, path2)
        self.assertEqual(path1.parent, get_plan_dir())
        self.assertTrue(path1.name.startswith("sample-repo-"))
        self.assertFalse(str(path1).startswith(str(self.ws)))

        named = get_plan_path(self.ws, name="Refactor Auth")
        self.assertIn("--refactor-auth.md", named.name)

    def test_init_query_next_above_below_and_context(self) -> None:
        plan_file = create_plan_document(
            topic="Auth Refactor",
            workspace=self.ws,
            goal="Migrate auth tokens cleanly",
            context="Keep backward compatibility with local CLI tokens.",
            steps=[
                {"title": "Audit token loader", "verify": "Run auth unit tests", "files": "auth.py"},
                {"title": "Update refresh logic", "verify": "Run integration tests", "details": "Check expiry edge case"},
                {"title": "Remove stale temp state", "verify": "Linter clean"},
            ],
        )
        self.assertTrue(plan_file.is_file())
        parsed = parse_plan_text(plan_file.read_text(encoding="utf-8"))
        self.assertEqual(len(parsed.steps), 3)

        # First --next returns Step 1 (pending)
        first = query_next_step(parsed, include_context=True, above=1, below=1)
        self.assertFalse(first["complete"])
        self.assertEqual(first["step"]["number"], 1)
        self.assertIn("Migrate auth tokens cleanly", first["context"])
        self.assertIn("Step 1: Audit token loader [pending]", first["text"])
        self.assertNotIn("Step 3:", first["text"])

        # Mark Step 1 done, Step 2 in-progress -> --next prioritizes Step 2
        mark_step_status(plan_file, 1, "done", note="Audited auth.py")
        mark_step_status(plan_file, 2, "in-progress")
        updated = parse_plan_text(plan_file.read_text(encoding="utf-8"))
        second = query_next_step(updated, include_context=False, above=2, below=2)
        self.assertEqual(second["step"]["number"], 2)
        self.assertEqual(second["step"]["status"], "in-progress")
        self.assertIn("Step 2: Update refresh logic [in-progress]", second["text"])

        # Query specific step, section, and grep
        step3 = query_step_by_number(updated, 3, above=1, below=0)
        self.assertEqual(step3["step"]["number"], 3)
        sec = query_section(updated, "Context & Goal")
        self.assertIn("Keep backward compatibility", sec)
        hits = grep_plan(updated, "expiry", above=1, below=1)
        self.assertIn("expiry edge case", hits)

    def test_add_step_append_note_and_finish_cleanup(self) -> None:
        plan_file = create_plan_document(
            topic="Sequential Feature",
            workspace=self.ws,
            steps=[
                {"title": "Build parser", "verify": "Parser tests pass"},
                {"title": "Wire CLI", "verify": "CLI tests pass"},
            ],
        )
        add_plan_step(plan_file, "Add edge tests", verify="pytest passes", after_step=1)
        append_plan_note(plan_file, "Remember Windows path separator handling", to_context=True)
        parsed = parse_plan_text(plan_file.read_text(encoding="utf-8"))
        self.assertEqual([s.number for s in parsed.steps], [1, 2, 3])
        self.assertEqual(parsed.steps[1].title, "Add edge tests")
        self.assertIn("Windows path separator", "\n".join(parsed.context_lines))

        # Cannot finish while steps remain pending
        incomplete = finish_plan(plan_file, force=False)
        self.assertEqual(len(incomplete), 3)
        self.assertTrue(plan_file.is_file())

        mark_step_status(plan_file, 1, "verified")
        mark_step_status(plan_file, 2, "tested")
        mark_step_status(plan_file, 3, "done")
        remaining = finish_plan(plan_file, force=False)
        self.assertEqual(remaining, [])
        self.assertFalse(plan_file.exists())

    def test_cli_mcp_and_continue_integration(self) -> None:
        rc = adt_main([
            "plan", "init",
            "--workspace", str(self.ws),
            "--topic", "CLI Workflow",
            "--step", "Write module | Verify: pytest",
            "--step", "Verify lint | Verify: ailint",
        ])
        self.assertEqual(rc, 0)

        active = list_active_plans(workspace=self.ws)
        self.assertEqual(len(active), 1)
        self.assertEqual(active[0]["total_steps"], 2)

        recovery = collect_recovery_state(self.ws)
        self.assertIsNotNone(recovery["active_plan"])
        self.assertEqual(recovery["active_plan"]["progress"], "0/2")

        self.assertEqual(plan_main(["--next", "--workspace", str(self.ws), "--context"]), 0)
        self.assertEqual(plan_main(["mark", "1", "tested", "--workspace", str(self.ws)]), 0)
        self.assertEqual(plan_main(["finish", "--workspace", str(self.ws)]), 1)
        self.assertEqual(plan_main(["mark", "2", "verified", "--workspace", str(self.ws)]), 0)
        self.assertEqual(plan_main(["finish", "--workspace", str(self.ws)]), 0)
        self.assertEqual(list_active_plans(workspace=self.ws), [])

        with patch("adt.mcp.server.run_command_tool", return_value="Next: Step 1") as mock_run:
            res = handle_tool_call("manage_plan", {"action": "next", "workspace": str(self.ws), "context": True, "above": 2, "below": 3})
            self.assertIn("Next: Step 1", res[0]["text"])
            cmd = mock_run.call_args[0][0]
            self.assertIn("--context", cmd)
            self.assertIn("--above", cmd)
            self.assertIn("2", cmd)


if __name__ == "__main__":
    unittest.main()
