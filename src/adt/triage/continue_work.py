"""Cutoff recovery inspection tool for resuming interrupted tasks."""

from __future__ import annotations

from adt.context.plan_tool import COMPLETE_STATUSES, list_active_plans, parse_plan_text, query_next_step
from adt.paths import get_report_dir

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

RESUME_DIRECTIVE = (
    "Quota cut you off mid-task. Re-check the current state of the files, "
    "then finish whatever's left from the original plan."
)
MAX_EVENTS_READ_BYTES = 1024 * 1024


def _run_git(root: Path, args: list[str]) -> str:
    try:
        res = subprocess.run(["git", *args], cwd=str(root), capture_output=True, text=True, check=False, timeout=10)
        return res.stdout.strip() if res.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def collect_recovery_state(target: Path, plan_summary: str = "") -> dict[str, Any]:
    """Gather modified files, lint reports, checkpoints, and session events for task recovery."""
    root = target.resolve() if target.is_dir() else target.resolve().parent
    status_lines = [ln for ln in _run_git(root, ["status", "--short"]).splitlines() if ln.strip()]
    diff_stat = _run_git(root, ["diff", "--stat"])
    branch = _run_git(root, ["rev-parse", "--abbrev-ref", "HEAD"])

    report_candidates: list[Path] = []
    if (root / "scripts").is_dir():
        report_candidates.extend((root / "scripts").glob("lint_report_*.txt"))
    report_candidates.extend(root.glob("lint_report_*.txt"))
    report_candidates.extend(get_report_dir().glob(f"lint_report_{root.name}.txt"))
    report_files = sorted({(p.relative_to(root) if p.is_relative_to(root) else p).as_posix()
                           for p in report_candidates if p.is_file()})

    checkpoint_dir = root / ".ai_checkpoints"
    checkpoints: list[str] = []
    if checkpoint_dir.is_dir():
        cp_names: set[str] = set()
        for entry in checkpoint_dir.iterdir():
            if entry.is_dir():
                cp_names.add(entry.name)
            elif entry.is_file() and entry.suffix == ".json":
                cp_names.add(entry.stem)
        checkpoints = sorted(cp_names)

    events_file = root / ".ai_context_events.jsonl"
    recent_events: list[str] = []
    if events_file.is_file():
        try:
            if events_file.stat().st_size <= MAX_EVENTS_READ_BYTES:
                raw_lines = [ln.strip() for ln in events_file.read_text(encoding="utf-8", errors="ignore").splitlines() if ln.strip()]
                recent_events = raw_lines[-5:]
        except OSError:
            recent_events = []

    active_plans = list_active_plans(workspace=root)
    active_plan_info: dict[str, Any] | None = None
    if active_plans:
        first_plan = active_plans[0]
        plan_path = Path(first_plan["path"])
        next_info = query_next_step(parse_plan_text(plan_path.read_text(encoding="utf-8", errors="replace")), include_context=False)
        active_plan_info = {
            "path": first_plan["path"],
            "title": first_plan["title"],
            "progress": f"{first_plan['completed_steps']}/{first_plan['total_steps']}",
            "next_step": next_info.get("step"),
        }

    return {
        "directive": RESUME_DIRECTIVE,
        "workspace": str(root),
        "branch": branch or "(non-git)",
        "plan_summary": plan_summary.strip(),
        "active_plan": active_plan_info,
        "dirty_files": status_lines,
        "diff_stat": diff_stat,
        "pending_lint_reports": report_files,
        "checkpoints": checkpoints,
        "recent_events": recent_events,
    }


def format_recovery_markdown(state: dict[str, Any]) -> str:
    """Format recovery snapshot as actionable Markdown instructions."""
    lines = [
        "# Cutoff Recovery Snapshot",
        "",
        f"> {state['directive']}",
        "",
        f"- Workspace: `{state['workspace']}` (branch: `{state['branch']}`)",
    ]
    if state["plan_summary"]:
        lines.append(f"- Plan context: {state['plan_summary']}")
    if state.get("active_plan"):
        ap = state["active_plan"]
        lines.append(f"- Active sequential plan: `{ap['path']}` ({ap['progress']} complete) -> query next step via `adt plan next`")

    lines.extend(["", "## Current Git State"])
    if state["dirty_files"]:
        lines.append("```text")
        lines.extend(state["dirty_files"][:40])
        lines.append("```")
    else:
        lines.append("Working tree clean.")

    if state["diff_stat"]:
        lines.extend(["", "## Diff Summary", "```text", state["diff_stat"], "```"])

    if state["pending_lint_reports"]:
        lines.extend(["", "## Pending Lint Reports"])
        for rep in state["pending_lint_reports"]:
            lines.append(f"- `{rep}`")

    if state["checkpoints"]:
        lines.extend(["", "## Available Checkpoints"])
        lines.append(", ".join(f"`{cp}`" for cp in state["checkpoints"]))

    lines.extend([
        "",
        "## Recovery Steps",
        "1. Re-read modified and untracked files to verify actual on-disk state.",
        "2. Compare existing disk changes against the original plan and open checklist items.",
        "3. Complete every remaining implementation item cleanly.",
        "4. Run unit tests and `ai_linter.py . --level strict` until clean.",
    ])
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect workspace state to resume work after cutoff.")
    parser.add_argument("target", nargs="?", default=".", help="Workspace root directory")
    parser.add_argument("--plan", default="", help="Optional original plan summary")
    parser.add_argument("--json", action="store_true", help="Emit JSON snapshot")
    args = parser.parse_args(argv)

    target_path = Path(args.target).resolve()
    if not target_path.exists():
        sys.stderr.write(f"Error: Target path does not exist: {target_path}\n")
        return 1

    state = collect_recovery_state(target_path, plan_summary=args.plan)
    if args.json:
        sys.stdout.write(json.dumps(state, indent=2) + "\n")
    else:
        sys.stdout.write(format_recovery_markdown(state))
    return 0


if __name__ == "__main__":
    sys.exit(main())
