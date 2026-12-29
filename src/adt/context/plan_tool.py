"""Sequential temporary plan manager with deterministic non-repo storage and slice queries."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from adt.sync.apply_safety import atomic_write_text
from adt.utils import get_user_home

VALID_STATUSES: tuple[str, ...] = (
    "pending",
    "in-progress",
    "done",
    "tested",
    "verified",
    "blocked",
    "skipped",
)
COMPLETE_STATUSES: frozenset[str] = frozenset({"done", "tested", "verified", "skipped"})
STATUS_ALIASES: dict[str, str] = {
    "todo": "pending",
    "open": "pending",
    "queued": "pending",
    "wip": "in-progress",
    "active": "in-progress",
    "working": "in-progress",
    "in_progress": "in-progress",
    "complete": "done",
    "completed": "done",
    "pass": "tested",
    "passed": "tested",
}

STEP_HEADING_RE = re.compile(
    r"^(#{2,4})\s+Step\s+(\d+)\s*:\s*(.+?)(?:\s*\[([A-Za-z_-]+)\])?\s*$"
)
CHECKBOX_STEP_RE = re.compile(r"^-\s*\[([ xX~!])\]\s*(?:Step\s+(\d+)\s*:\s*)?(.+?)$")
HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$")


@dataclass
class PlanStep:
    """Single sequential step inside a temporary plan document."""

    number: int
    title: str
    status: str
    start_line: int
    end_line: int
    body_lines: list[str] = field(default_factory=list)


@dataclass
class ParsedPlan:
    """Parsed structure of a sequential plan document."""

    title: str
    workspace: str
    status: str
    context_lines: list[str]
    steps: list[PlanStep]
    raw_lines: list[str]


def normalize_status(raw: str) -> str:
    """Normalize a step status marker to a canonical status string."""
    cleaned = raw.strip().lower().replace(" ", "-")
    cleaned = STATUS_ALIASES.get(cleaned, cleaned)
    if cleaned not in VALID_STATUSES:
        allowed = ", ".join(VALID_STATUSES)
        raise ValueError(f"Invalid status '{raw}'. Allowed: {allowed}")
    return cleaned


def get_plan_dir() -> Path:
    """Return the non-repo directory used for temporary deterministic plans."""
    env_dir = os.environ.get("ADT_PLAN_DIR", "").strip()
    candidates = [Path(env_dir).expanduser()] if env_dir else [
        get_user_home() / ".ai-dev-tools" / "plans",
        Path(tempfile.gettempdir()) / "ai-dev-tools-plans",
    ]
    for cand in candidates:
        try:
            cand.mkdir(parents=True, exist_ok=True)
            return cand.resolve()
        except OSError:
            continue
    fallback = Path(tempfile.gettempdir()) / "ai-dev-tools-plans"
    fallback.mkdir(parents=True, exist_ok=True)
    return fallback.resolve()


def _slugify(value: str, fallback: str = "plan", max_len: int = 48) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return (slug[:max_len].strip("-") or fallback)


def get_plan_path(workspace: Path | None = None, name: str = "") -> Path:
    """Compute a deterministic non-repo file path for a workspace plan."""
    ws = (workspace or Path.cwd()).resolve()
    ws_slug = _slugify(ws.name, fallback="workspace", max_len=36)
    digest = hashlib.sha256(str(ws).encode("utf-8")).hexdigest()[:10]
    if name.strip():
        topic_slug = _slugify(name, fallback="task", max_len=40)
        filename = f"{ws_slug}-{digest}--{topic_slug}.md"
    else:
        filename = f"{ws_slug}-{digest}.md"
    return get_plan_dir() / filename


def resolve_plan_file(
    file_arg: Path | None = None,
    workspace: Path | None = None,
    name: str = "",
) -> Path:
    """Resolve explicit --file or deterministic workspace plan path."""
    if file_arg is not None:
        return file_arg.expanduser().resolve()
    return get_plan_path(workspace=workspace, name=name)


def _parse_step_spec(raw: str, index: int) -> dict[str, str]:
    parts = [part.strip() for part in raw.split("|")]
    title = parts[0] or f"Step {index}"
    verify = "Run relevant tests and linter check."
    details = ""
    files = ""
    for part in parts[1:]:
        low = part.lower()
        if low.startswith("verify:"):
            verify = part.split(":", 1)[1].strip() or verify
        elif low.startswith("files:"):
            files = part.split(":", 1)[1].strip()
        elif low.startswith("details:"):
            details = part.split(":", 1)[1].strip()
        elif not details:
            details = part
        else:
            details = f"{details}; {part}"
    return {"title": title, "verify": verify, "files": files, "details": details}


def create_plan_document(
    topic: str,
    workspace: Path | None = None,
    *,
    name: str = "",
    goal: str = "",
    context: str = "",
    steps: list[dict[str, str]] | None = None,
    file_path: Path | None = None,
    force: bool = False,
) -> Path:
    """Create a structured sequential plan file outside the repository."""
    ws = (workspace or Path.cwd()).resolve()
    dest = resolve_plan_file(file_path, workspace=ws, name=name)
    if dest.exists() and not force:
        raise FileExistsError(f"Plan already exists at {dest}. Pass --force to overwrite or use --name for a separate task.")

    created = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    step_items = steps or [
        {"title": "Survey affected modules and public seams", "verify": "Confirm entrypoints, callers, and existing tests.", "files": "", "details": ""},
        {"title": "Implement core changes sequentially", "verify": "Run targeted unit tests after implementation.", "files": "", "details": ""},
        {"title": "Run full verification and cleanup", "verify": "All tests pass and ai_linter reports None. Lint clean.", "files": "", "details": ""},
    ]

    lines: list[str] = [
        f"# Plan: {topic.strip() or ws.name}",
        "",
        f"- Workspace: `{ws}`",
        f"- Created: `{created}`",
        "- Status: `pending`",
        "",
        "## Context & Goal",
    ]
    if goal.strip():
        lines.append(f"- Goal: {goal.strip()}")
    if context.strip():
        for ctx_ln in context.strip().splitlines():
            lines.append(ctx_ln)
    if not goal.strip() and not context.strip():
        lines.append("- Record key constraints, invariants, and file paths here as external working memory.")

    lines.extend(["", "## Sequential Steps", ""])
    for idx, item in enumerate(step_items, 1):
        status = normalize_status(item.get("status", "pending")) if item.get("status") else "pending"
        title = (item.get("title") or f"Step {idx}").strip()
        verify = (item.get("verify") or "Verify step output and tests before proceeding.").strip()
        lines.append(f"### Step {idx}: {title} [{status}]")
        lines.append(f"- Verify: {verify}")
        if item.get("files", "").strip():
            lines.append(f"- Files: {item['files'].strip()}")
        if item.get("details", "").strip():
            lines.append(f"- Details: {item['details'].strip()}")
        lines.append("")

    atomic_write_text(dest, "\n".join(lines).rstrip() + "\n")
    return dest


def parse_plan_text(text: str) -> ParsedPlan:
    """Parse a sequential plan Markdown file into metadata, context, and steps."""
    raw_lines = text.splitlines()
    title = "Untitled Plan"
    workspace = ""
    plan_status = "pending"
    context_lines: list[str] = []
    steps: list[PlanStep] = []

    in_context = False
    current_step: PlanStep | None = None
    auto_num = 0

    for line_no, line in enumerate(raw_lines, 1):
        stripped = line.strip()
        if line_no <= 8:
            if line.startswith("# Plan:"):
                title = line.split(":", 1)[1].strip() or title
            elif line.startswith("# ") and title == "Untitled Plan":
                title = line[2:].strip()
            elif stripped.startswith("- Workspace:"):
                workspace = stripped.split(":", 1)[1].strip().strip("`")
            elif stripped.startswith("- Status:"):
                plan_status = stripped.split(":", 1)[1].strip().strip("`")

        step_match = STEP_HEADING_RE.match(line)
        if step_match:
            in_context = False
            if current_step is not None:
                current_step.end_line = line_no - 1
                steps.append(current_step)
            step_num = int(step_match.group(2))
            auto_num = max(auto_num, step_num)
            step_title = step_match.group(3).strip()
            raw_status = step_match.group(4) or "pending"
            try:
                norm_status = normalize_status(raw_status)
            except ValueError:
                norm_status = "pending"
            current_step = PlanStep(
                number=step_num,
                title=step_title,
                status=norm_status,
                start_line=line_no,
                end_line=line_no,
                body_lines=[],
            )
            continue

        heading_match = HEADING_RE.match(line)
        if heading_match:
            heading_txt = heading_match.group(2).strip().lower()
            if current_step is not None:
                current_step.end_line = line_no - 1
                steps.append(current_step)
                current_step = None
            in_context = "context" in heading_txt or "goal" in heading_txt
            continue

        if current_step is not None:
            current_step.body_lines.append(line)
            current_step.end_line = line_no
            continue

        if in_context:
            context_lines.append(line)
            continue

        cb_match = CHECKBOX_STEP_RE.match(stripped)
        if cb_match and not steps:
            auto_num += 1
            marker = cb_match.group(1)
            step_num = int(cb_match.group(2)) if cb_match.group(2) else auto_num
            status = "done" if marker in ("x", "X") else ("in-progress" if marker == "~" else "pending")
            steps.append(
                PlanStep(
                    number=step_num,
                    title=cb_match.group(3).strip(),
                    status=status,
                    start_line=line_no,
                    end_line=line_no,
                    body_lines=[],
                )
            )

    if current_step is not None:
        current_step.end_line = len(raw_lines)
        steps.append(current_step)

    while context_lines and not context_lines[-1].strip():
        context_lines.pop()

    return ParsedPlan(
        title=title,
        workspace=workspace,
        status=plan_status,
        context_lines=context_lines,
        steps=steps,
        raw_lines=raw_lines,
    )


def _compute_overall_status(steps: list[PlanStep]) -> str:
    if not steps:
        return "pending"
    statuses = {s.status for s in steps}
    if all(s.status in COMPLETE_STATUSES for s in steps):
        return "completed"
    if "in-progress" in statuses:
        return "in-progress"
    if "blocked" in statuses and not (statuses & COMPLETE_STATUSES):
        return "blocked"
    if statuses & COMPLETE_STATUSES:
        return "in-progress"
    return "pending"


def _sync_overall_status_line(lines: list[str], overall: str) -> list[str]:
    updated = list(lines)
    for idx, line in enumerate(updated[:15]):
        if line.strip().startswith("- Status:"):
            updated[idx] = f"- Status: `{overall}`"
            return updated
    return updated


def format_line_slice(raw_lines: list[str], start: int, end: int, *, numbered: bool = True) -> str:
    """Format an inclusive 1-based line slice with line numbers."""
    total = len(raw_lines)
    if total == 0:
        return ""
    s_idx = max(1, start)
    e_idx = min(total, end)
    if e_idx < s_idx:
        return ""
    out: list[str] = []
    for line_no in range(s_idx, e_idx + 1):
        text = raw_lines[line_no - 1]
        out.append(f"{line_no:5d} | {text}" if numbered else text)
    return "\n".join(out)


def query_next_step(
    plan: ParsedPlan,
    *,
    include_context: bool = False,
    above: int = 0,
    below: int = 0,
    numbered: bool = True,
) -> dict[str, Any]:
    """Return the next active (in-progress) or pending step without dumping the whole document."""
    in_prog = [s for s in plan.steps if s.status == "in-progress"]
    pending = [s for s in plan.steps if s.status == "pending"]
    blocked = [s for s in plan.steps if s.status == "blocked"]
    chosen = (in_prog or pending or blocked or [None])[0]

    done_count = sum(1 for s in plan.steps if s.status in COMPLETE_STATUSES)
    total = len(plan.steps)

    if chosen is None:
        return {
            "complete": True,
            "title": plan.title,
            "progress": f"{done_count}/{total}",
            "step": None,
            "context": "\n".join(plan.context_lines).strip() if include_context else "",
            "text": f"All {total} steps complete ({done_count}/{total}). Run 'adt plan finish' to delete this temporary plan.",
        }

    start_line = max(1, chosen.start_line - max(0, above))
    end_line = min(len(plan.raw_lines), chosen.end_line + max(0, below))
    slice_text = format_line_slice(plan.raw_lines, start_line, end_line, numbered=numbered)
    return {
        "complete": False,
        "title": plan.title,
        "progress": f"{done_count}/{total}",
        "step": {
            "number": chosen.number,
            "title": chosen.title,
            "status": chosen.status,
            "start_line": chosen.start_line,
            "end_line": chosen.end_line,
        },
        "context": "\n".join(plan.context_lines).strip() if include_context else "",
        "text": slice_text,
    }


def query_step_by_number(
    plan: ParsedPlan,
    step_num: int,
    *,
    include_context: bool = False,
    above: int = 0,
    below: int = 0,
    numbered: bool = True,
) -> dict[str, Any]:
    """Return a single numbered step with optional context and surrounding lines."""
    match = next((s for s in plan.steps if s.number == step_num), None)
    if match is None:
        raise ValueError(f"Step {step_num} not found in plan.")
    start_line = max(1, match.start_line - max(0, above))
    end_line = min(len(plan.raw_lines), match.end_line + max(0, below))
    return {
        "step": {
            "number": match.number,
            "title": match.title,
            "status": match.status,
            "start_line": match.start_line,
            "end_line": match.end_line,
        },
        "context": "\n".join(plan.context_lines).strip() if include_context else "",
        "text": format_line_slice(plan.raw_lines, start_line, end_line, numbered=numbered),
    }


def query_section(
    plan: ParsedPlan,
    section_query: str,
    *,
    above: int = 0,
    below: int = 0,
    numbered: bool = True,
) -> str:
    """Return only the matching Markdown section with optional above/below lines."""
    target = section_query.strip().lower()
    start_line: int | None = None
    heading_level = 6
    end_line = len(plan.raw_lines)

    for idx, line in enumerate(plan.raw_lines, 1):
        match = HEADING_RE.match(line)
        if not match:
            continue
        level = len(match.group(1))
        heading_txt = match.group(2).strip().lower()
        if start_line is None:
            if target in heading_txt:
                start_line = idx
                heading_level = level
        elif level <= heading_level:
            end_line = idx - 1
            break

    if start_line is None:
        raise ValueError(f"Section matching '{section_query}' not found.")
    s_line = max(1, start_line - max(0, above))
    e_line = min(len(plan.raw_lines), end_line + max(0, below))
    return format_line_slice(plan.raw_lines, s_line, e_line, numbered=numbered)


def grep_plan(
    plan: ParsedPlan,
    query: str,
    *,
    above: int = 2,
    below: int = 2,
    ignore_case: bool = True,
    numbered: bool = True,
) -> str:
    """Search within the plan file and emit merged context windows around matches."""
    flags = re.IGNORECASE if ignore_case else 0
    pattern = re.compile(re.escape(query), flags)
    matched_lines = [idx for idx, line in enumerate(plan.raw_lines, 1) if pattern.search(line)]
    if not matched_lines:
        return f"No matches for '{query}'."

    windows: list[tuple[int, int]] = []
    for ln in matched_lines:
        s_ln = max(1, ln - max(0, above))
        e_ln = min(len(plan.raw_lines), ln + max(0, below))
        if windows and s_ln <= windows[-1][1] + 1:
            windows[-1] = (windows[-1][0], max(windows[-1][1], e_ln))
        else:
            windows.append((s_ln, e_ln))

    blocks = [format_line_slice(plan.raw_lines, w_start, w_end, numbered=numbered) for w_start, w_end in windows]
    return "\n  ...\n".join(blocks)


def mark_step_status(
    plan_file: Path,
    step_num: int,
    new_status: str,
    *,
    note: str = "",
) -> ParsedPlan:
    """Update a step status marker and optional note atomically on disk."""
    norm = normalize_status(new_status)
    text = plan_file.read_text(encoding="utf-8")
    parsed = parse_plan_text(text)
    target = next((s for s in parsed.steps if s.number == step_num), None)
    if target is None:
        raise ValueError(f"Step {step_num} not found in {plan_file}")

    lines = list(parsed.raw_lines)
    heading_idx = target.start_line - 1
    orig_heading = lines[heading_idx]
    match = STEP_HEADING_RE.match(orig_heading)
    if match:
        hashes = match.group(1)
        lines[heading_idx] = f"{hashes} Step {target.number}: {match.group(3).strip()} [{norm}]"
    else:
        lines[heading_idx] = f"- [{'x' if norm in COMPLETE_STATUSES else ('~' if norm == 'in-progress' else ' ')}] Step {target.number}: {target.title} [{norm}]"

    if note.strip():
        insert_at = target.end_line
        while insert_at > target.start_line and not lines[insert_at - 1].strip():
            insert_at -= 1
        lines.insert(insert_at, f"- Note ({norm}): {note.strip()}")

    reparsed = parse_plan_text("\n".join(lines))
    overall = _compute_overall_status(reparsed.steps)
    synced = _sync_overall_status_line(lines, overall)
    atomic_write_text(plan_file, "\n".join(synced).rstrip() + "\n")
    return parse_plan_text(plan_file.read_text(encoding="utf-8"))


def add_plan_step(
    plan_file: Path,
    title: str,
    *,
    verify: str = "",
    details: str = "",
    files: str = "",
    status: str = "pending",
    after_step: int | None = None,
) -> ParsedPlan:
    """Append or insert a sequential step and renumber cleanly."""
    norm = normalize_status(status)
    parsed = parse_plan_text(plan_file.read_text(encoding="utf-8"))
    lines = list(parsed.raw_lines)

    new_num = (max((s.number for s in parsed.steps), default=0) + 1) if after_step is None else (after_step + 1)
    block = [
        f"### Step {new_num}: {title.strip()} [{norm}]",
        f"- Verify: {(verify.strip() or 'Verify output and run tests before moving on.')}",
    ]
    if files.strip():
        block.append(f"- Files: {files.strip()}")
    if details.strip():
        block.append(f"- Details: {details.strip()}")
    block.append("")

    if after_step is None or not parsed.steps:
        if lines and lines[-1].strip():
            lines.append("")
        lines.extend(block)
    else:
        anchor = next((s for s in parsed.steps if s.number == after_step), None)
        if anchor is None:
            raise ValueError(f"Anchor step {after_step} not found.")
        insert_pos = anchor.end_line
        lines[insert_pos:insert_pos] = [""] + block
        # Renumber all Step headings sequentially after insertion.
        seq_num = 0
        for idx, ln in enumerate(lines):
            m = STEP_HEADING_RE.match(ln)
            if m:
                seq_num += 1
                st = m.group(4) or "pending"
                lines[idx] = f"{m.group(1)} Step {seq_num}: {m.group(3).strip()} [{st}]"

    reparsed = parse_plan_text("\n".join(lines))
    overall = _compute_overall_status(reparsed.steps)
    synced = _sync_overall_status_line(lines, overall)
    atomic_write_text(plan_file, "\n".join(synced).rstrip() + "\n")
    return parse_plan_text(plan_file.read_text(encoding="utf-8"))


def append_plan_note(
    plan_file: Path,
    note: str,
    *,
    step_num: int | None = None,
    to_context: bool = False,
) -> ParsedPlan:
    """Append a persistent note to a step or to the Context & Goal section."""
    cleaned = note.strip()
    if not cleaned:
        raise ValueError("Note text cannot be empty.")
    parsed = parse_plan_text(plan_file.read_text(encoding="utf-8"))
    lines = list(parsed.raw_lines)

    if to_context or step_num is None:
        insert_idx: int | None = None
        in_ctx = False
        for idx, ln in enumerate(lines):
            m = HEADING_RE.match(ln)
            if m:
                if in_ctx:
                    insert_idx = idx
                    break
                if "context" in m.group(2).lower() or "goal" in m.group(2).lower():
                    in_ctx = True
        if insert_idx is None:
            insert_idx = len(lines)
        while insert_idx > 0 and not lines[insert_idx - 1].strip():
            insert_idx -= 1
        lines.insert(insert_idx, f"- {cleaned}")
    else:
        target = next((s for s in parsed.steps if s.number == step_num), None)
        if target is None:
            raise ValueError(f"Step {step_num} not found.")
        insert_idx = target.end_line
        while insert_idx > target.start_line and not lines[insert_idx - 1].strip():
            insert_idx -= 1
        lines.insert(insert_idx, f"- Note: {cleaned}")

    atomic_write_text(plan_file, "\n".join(lines).rstrip() + "\n")
    return parse_plan_text(plan_file.read_text(encoding="utf-8"))


def finish_plan(plan_file: Path, *, force: bool = False) -> list[PlanStep]:
    """Delete a temporary plan file once all steps are complete (or when --force is passed)."""
    if not plan_file.is_file():
        raise FileNotFoundError(f"No plan file found at {plan_file}")
    parsed = parse_plan_text(plan_file.read_text(encoding="utf-8"))
    incomplete = [s for s in parsed.steps if s.status not in COMPLETE_STATUSES]
    if incomplete and not force:
        return incomplete
    plan_file.unlink()
    return []


def list_active_plans(workspace: Path | None = None) -> list[dict[str, Any]]:
    """List all active temporary plans stored in the plan directory."""
    plan_dir = get_plan_dir()
    ws_filter = str(workspace.resolve()) if workspace is not None else ""
    entries: list[dict[str, Any]] = []
    for cand in sorted(plan_dir.glob("*.md")):
        try:
            text = cand.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        parsed = parse_plan_text(text)
        if ws_filter and parsed.workspace and os.path.normcase(parsed.workspace) != os.path.normcase(ws_filter):
            continue
        done_count = sum(1 for s in parsed.steps if s.status in COMPLETE_STATUSES)
        total = len(parsed.steps)
        next_step = next(
            (s for s in parsed.steps if s.status == "in-progress"),
            next((s for s in parsed.steps if s.status == "pending"), None),
        )
        entries.append(
            {
                "path": str(cand),
                "filename": cand.name,
                "title": parsed.title,
                "workspace": parsed.workspace,
                "status": _compute_overall_status(parsed.steps),
                "completed_steps": done_count,
                "total_steps": total,
                "next_step": f"Step {next_step.number}: {next_step.title}" if next_step else "All complete",
                "steps": [
                    {"number": s.number, "title": s.title, "status": s.status}
                    for s in parsed.steps
                ],
                "modified_at": datetime.fromtimestamp(cand.stat().st_mtime, tz=timezone.utc).isoformat(),
            }
        )
    return entries


def format_status_summary(plan: ParsedPlan, plan_file: Path) -> str:
    """Render a compact status summary of the plan without printing full bodies."""
    done_count = sum(1 for s in plan.steps if s.status in COMPLETE_STATUSES)
    total = len(plan.steps)
    overall = _compute_overall_status(plan.steps)
    lines = [
        f"Plan: {plan.title}",
        f"File: {plan_file}",
        f"Status: {overall} ({done_count}/{total} complete)",
        "",
    ]
    for step in plan.steps:
        lines.append(f"  {step.number}. [{step.status}] {step.title} (L{step.start_line}-{step.end_line})")
    return "\n".join(lines)


def _load_plan(plan_file: Path) -> ParsedPlan:
    if not plan_file.is_file():
        raise FileNotFoundError(f"Plan file not found: {plan_file}")
    return parse_plan_text(plan_file.read_text(encoding="utf-8", errors="replace"))


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="adt plan",
        description="Manage temporary sequential plans stored outside git repositories.",
    )
    parser.add_argument("action", nargs="?", default=None, help="init|path|status|next|step|section|lines|grep|mark|add-step|append-note|finish|list")
    parser.add_argument("arg1", nargs="?", default=None, help="Primary positional argument (step number, section, line range, or query)")
    parser.add_argument("arg2", nargs="?", default=None, help="Secondary positional argument (status or note)")
    parser.add_argument("--next", dest="next_flag", action="store_true", help="Show the next incomplete step")
    parser.add_argument("--file", "-f", type=Path, default=None, help="Explicit plan file path")
    parser.add_argument("--workspace", "-w", type=Path, default=None, help="Workspace root (default: cwd)")
    parser.add_argument("--name", "-n", default="", help="Optional plan slug suffix")
    parser.add_argument("--topic", "-t", default="", help="Plan title/topic for init")
    parser.add_argument("--goal", "-g", default="", help="Goal statement for init")
    parser.add_argument("--context", "-C", action="store_true", help="Include Context & Goal section in output")
    parser.add_argument("--context-text", default="", help="Initial context body text for init")
    parser.add_argument("--step", action="append", default=[], help="Step spec 'Title | Verify: ... | Files: ...' (repeatable)")
    parser.add_argument("--steps-json", default="", help="JSON array of step objects for init")
    parser.add_argument("--above", type=int, default=0, help="Lines to include above matched step/range")
    parser.add_argument("--below", type=int, default=0, help="Lines to include below matched step/range")
    parser.add_argument("--raw", action="store_true", help="Omit line numbers")
    parser.add_argument("--note", default="", help="Note text for mark/append-note")
    parser.add_argument("--verify", default="", help="Verification instruction for add-step")
    parser.add_argument("--details", default="", help="Details for add-step")
    parser.add_argument("--files", default="", help="Files list for add-step")
    parser.add_argument("--after", type=int, default=None, help="Insert new step after step N")
    parser.add_argument("--to-context", action="store_true", help="Append note to Context & Goal section")
    parser.add_argument("--force", action="store_true", help="Force overwrite on init or deletion on finish")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    ws = (args.workspace or Path.cwd()).resolve()
    plan_file = resolve_plan_file(args.file, workspace=ws, name=args.name)
    action = (args.action or ("next" if args.next_flag else "status")).lower()
    if args.next_flag and args.action is None:
        action = "next"

    try:
        if action == "path":
            if args.json:
                print(json.dumps({"path": str(plan_file), "exists": plan_file.is_file()}))
            else:
                print(str(plan_file))
            return 0

        if action == "list":
            items = list_active_plans(workspace=args.workspace)
            if args.json:
                print(json.dumps(items, indent=2))
            elif not items:
                print("No active temporary plans found.")
            else:
                for item in items:
                    print(f"- {item['title']} [{item['status']} {item['completed_steps']}/{item['total_steps']}] -> {item['path']}")
            return 0

        if action in ("init", "create"):
            parsed_steps: list[dict[str, str]] = []
            if args.steps_json.strip():
                raw_json = json.loads(args.steps_json)
                if not isinstance(raw_json, list):
                    raise ValueError("--steps-json must be a JSON list")
                parsed_steps = [dict(item) for item in raw_json]
            elif args.step:
                parsed_steps = [_parse_step_spec(raw, idx) for idx, raw in enumerate(args.step, 1)]
            created_path = create_plan_document(
                topic=args.topic or args.arg1 or f"{ws.name} Task Plan",
                workspace=ws,
                name=args.name,
                goal=args.goal,
                context=args.context_text,
                steps=parsed_steps or None,
                file_path=args.file,
                force=args.force,
            )
            if args.json:
                print(json.dumps({"ok": True, "path": str(created_path)}))
            else:
                print(f"[OK] Created temporary plan: {created_path}")
            return 0

        if action == "status":
            plan = _load_plan(plan_file)
            if args.json:
                done_count = sum(1 for s in plan.steps if s.status in COMPLETE_STATUSES)
                print(json.dumps({
                    "title": plan.title,
                    "path": str(plan_file),
                    "status": _compute_overall_status(plan.steps),
                    "completed": done_count,
                    "total": len(plan.steps),
                    "steps": [{"number": s.number, "title": s.title, "status": s.status, "start_line": s.start_line, "end_line": s.end_line} for s in plan.steps],
                }, indent=2))
            else:
                print(format_status_summary(plan, plan_file))
            return 0

        if action == "next":
            plan = _load_plan(plan_file)
            res = query_next_step(
                plan,
                include_context=args.context,
                above=args.above,
                below=args.below,
                numbered=not args.raw,
            )
            if args.json:
                print(json.dumps(res, indent=2))
            else:
                print(f"Plan: {res['title']} ({res['progress']} complete)")
                if res["context"]:
                    print("\n--- Context & Goal ---")
                    print(res["context"])
                    print("--- Next Step ---")
                print(res["text"])
            return 0

        if action == "step":
            if not args.arg1 or not args.arg1.isdigit():
                raise ValueError("Provide a numeric step number: adt plan step <N>")
            plan = _load_plan(plan_file)
            res = query_step_by_number(
                plan,
                int(args.arg1),
                include_context=args.context,
                above=args.above,
                below=args.below,
                numbered=not args.raw,
            )
            if args.json:
                print(json.dumps(res, indent=2))
            else:
                if res["context"]:
                    print("--- Context & Goal ---")
                    print(res["context"])
                    print("--- Step ---")
                print(res["text"])
            return 0

        if action == "section":
            if not args.arg1:
                raise ValueError("Provide a section heading query: adt plan section <heading>")
            plan = _load_plan(plan_file)
            print(query_section(plan, args.arg1, above=args.above, below=args.below, numbered=not args.raw))
            return 0

        if action == "lines":
            if not args.arg1:
                raise ValueError("Provide a line range: adt plan lines <start-end>")
            plan = _load_plan(plan_file)
            clean = args.arg1.replace(":", "-")
            if "-" in clean:
                p_start, p_end = clean.split("-", 1)
                start_ln = int(p_start) if p_start.strip() else 1
                end_ln = int(p_end) if p_end.strip() else len(plan.raw_lines)
            else:
                start_ln = end_ln = int(clean)
            start_ln = max(1, start_ln - max(0, args.above))
            end_ln = min(len(plan.raw_lines), end_ln + max(0, args.below))
            print(format_line_slice(plan.raw_lines, start_ln, end_ln, numbered=not args.raw))
            return 0

        if action == "grep":
            if not args.arg1:
                raise ValueError("Provide a search query: adt plan grep <query>")
            plan = _load_plan(plan_file)
            print(grep_plan(plan, args.arg1, above=args.above or 2, below=args.below or 2, numbered=not args.raw))
            return 0

        if action == "mark":
            if not args.arg1 or not args.arg1.isdigit() or not args.arg2:
                raise ValueError("Usage: adt plan mark <step_number> <status> [--note ...]")
            updated = mark_step_status(plan_file, int(args.arg1), args.arg2, note=args.note)
            if args.json:
                print(json.dumps({"ok": True, "status": _compute_overall_status(updated.steps)}))
            else:
                print(format_status_summary(updated, plan_file))
            return 0

        if action == "add-step":
            step_title = args.arg1 or args.topic
            if not step_title:
                raise ValueError("Usage: adt plan add-step \"Step title\" [--verify ...] [--after N]")
            updated = add_plan_step(
                plan_file,
                step_title,
                verify=args.verify,
                details=args.details,
                files=args.files,
                after_step=args.after,
            )
            if args.json:
                print(json.dumps({"ok": True, "total": len(updated.steps)}))
            else:
                print(format_status_summary(updated, plan_file))
            return 0

        if action == "append-note":
            if args.to_context:
                note_txt = args.note or args.arg1 or ""
                append_plan_note(plan_file, note_txt, to_context=True)
            else:
                if not args.arg1 or not args.arg1.isdigit():
                    raise ValueError("Usage: adt plan append-note <step_number> \"note\" (or --to-context \"note\")")
                note_txt = args.note or args.arg2 or ""
                append_plan_note(plan_file, note_txt, step_num=int(args.arg1))
            print(f"[OK] Updated plan note in {plan_file}")
            return 0

        if action in ("finish", "clean", "delete"):
            incomplete = finish_plan(plan_file, force=args.force)
            if incomplete:
                names = ", ".join(f"Step {s.number} [{s.status}]" for s in incomplete)
                sys.stderr.write(f"Cannot finish plan with incomplete steps ({names}). Pass --force to delete anyway.\n")
                return 1
            if args.json:
                print(json.dumps({"ok": True, "deleted": str(plan_file)}))
            else:
                print(f"[OK] Deleted completed temporary plan: {plan_file}")
            return 0

        raise ValueError(f"Unknown plan action '{action}'.")
    except (OSError, ValueError, FileExistsError) as err:
        sys.stderr.write(f"Error: {err}\n")
        return 1


if __name__ == "__main__":
    sys.exit(main())
