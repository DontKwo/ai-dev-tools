"""Repository deep-dive survey and pre-implementation design scaffold generator."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from adt.context.plan_tool import create_plan_document
from adt.linter.ui_adapters import detect_adapters  # noqa: 12

SKIP_DIRS = {
    ".git", ".venv", "venv", "node_modules", "__pycache__", ".pytest_cache",
    ".mypy_cache", ".ruff_cache", "dist", "build", ".ai_checkpoints", "vendor",
    ".agent", ".agents", ".claude", ".cline", ".codex", ".cursor", ".windsurf",
}
CODE_EXTS = {
    ".py", ".ts", ".tsx", ".js", ".jsx", ".rs", ".go", ".cpp", ".cc", ".c",
    ".h", ".hpp", ".java", ".kt", ".kts", ".cs", ".dart", ".swift", ".rb", ".php",
}
MAX_SURVEY_FILE_BYTES = 5 * 1024 * 1024
BROAD_EXCEPT_RE = re.compile(r"\bexcept\s*(?::|\bException\b)|catch\s*\([^)]*\)\s*\{\s*\}")
TODO_MARKER_RE = re.compile(r"\b(?:TODO|FIXME|HACK|XXX)\b")  # noqa: 91


def _is_test_file(rel_parts: tuple[str, ...], filename: str) -> bool:
    low = filename.lower()
    return (
        "tests" in rel_parts
        or "test" in rel_parts
        or low.startswith("test_")
        or ".test." in low
        or ".spec." in low
        or low.endswith(("_test.go", "_test.rs"))
    )


def _git_status_lines(root: Path) -> list[str]:
    try:
        res = subprocess.run(
            ["git", "status", "--short"],
            cwd=str(root),
            capture_output=True,
            text=True,
            check=False,
            timeout=10,
        )
        if res.returncode == 0:
            return [line.rstrip() for line in res.stdout.splitlines() if line.strip()]
    except (OSError, subprocess.SubprocessError):
        return []
    return []


def _collect_survey_files(resolved: Path) -> list[Path]:
    if resolved.is_file():
        return [resolved] if not resolved.is_symlink() else []
    if not resolved.is_dir():
        return []
    collected: list[Path] = []
    for cur_root, dirs, filenames in os.walk(resolved, followlinks=False):
        cur_path = Path(cur_root)
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not (cur_path / d).is_symlink())
        for fname in sorted(filenames):
            cand = cur_path / fname
            if not cand.is_symlink() and cand.is_file():
                collected.append(cand)
    return collected


def collect_survey(target: Path, topic: str = "") -> dict[str, Any]:
    """Survey files, monoliths, test parity, error hotspots, and UI stacks."""
    resolved = target.resolve()
    files = _collect_survey_files(resolved)

    ext_counts: Counter[str] = Counter()
    monoliths: list[dict[str, Any]] = []
    error_hotspots: list[dict[str, Any]] = []
    todo_count = 0
    src_count = 0
    test_count = 0

    for fpath in files:
        ext = fpath.suffix.lower() or "<none>"
        ext_counts[ext] += 1
        rel_obj = fpath.relative_to(resolved) if resolved.is_dir() else Path(fpath.name)
        rel = rel_obj.as_posix()
        is_test = _is_test_file(rel_obj.parts[:-1], fpath.name)
        if is_test:
            test_count += 1
        elif ext in {".py", ".ts", ".tsx", ".js", ".jsx", ".rs", ".go", ".cpp", ".c", ".java", ".kt", ".cs", ".dart"}:
            src_count += 1

        try:
            if fpath.stat().st_size > MAX_SURVEY_FILE_BYTES:
                continue
            with open(fpath, "rb") as fh:
                if b"\x00" in fh.read(1024):
                    continue
            text = fpath.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        lines = text.splitlines()

        if len(lines) > 400 and ext in CODE_EXTS:
            monoliths.append({"file": rel, "lines": len(lines)})

        if ext in CODE_EXTS and not is_test:
            broad_hits = sum(1 for ln in lines if BROAD_EXCEPT_RE.search(ln))
            if broad_hits > 0:
                error_hotspots.append({"file": rel, "broad_handlers": broad_hits})
        todo_count += sum(1 for ln in lines if TODO_MARKER_RE.search(ln))

    monoliths.sort(key=lambda item: -item["lines"])
    error_hotspots.sort(key=lambda item: -item["broad_handlers"])
    ui_frameworks = [adapter.name for adapter in detect_adapters(resolved)] if resolved.is_dir() else []
    git_changes = _git_status_lines(resolved if resolved.is_dir() else resolved.parent)

    return {
        "topic": topic.strip() or "System Deep-Dive Survey",
        "target": str(resolved),
        "total_files": len(files),
        "source_code_files": src_count,
        "test_files": test_count,
        "languages_top": ext_counts.most_common(8),
        "monoliths_over_400_lines": monoliths[:15],
        "error_handling_hotspots": error_hotspots[:15],
        "todo_markers": todo_count,
        "ui_frameworks": ui_frameworks,
        "git_dirty_count": len(git_changes),
        "git_dirty_sample": git_changes[:20],
    }


def format_markdown_report(survey_data: dict[str, Any], include_scaffold: bool = True) -> str:
    """Render empirical survey findings into a structured deep-dive design document."""
    topic = survey_data["topic"]
    lines = [
        f"# Deep-Dive Survey & Design Document: {topic}",
        "",
        "## 1. Empirical Codebase Snapshot",
        f"- Target: `{survey_data['target']}`",
        f"- Files scanned: {survey_data['total_files']} total ({survey_data['source_code_files']} source, {survey_data['test_files']} tests)",
        f"- UI frameworks detected: {', '.join(survey_data['ui_frameworks']) or 'None'}",
        f"- Marker count (TODO/FIXME/HACK): {survey_data['todo_markers']}",  # noqa: 91
        f"- Uncommitted git items: {survey_data['git_dirty_count']}",
        "",
        "### Extension Breakdown",
        "| Extension | Count |",
        "| :--- | ---: |",
    ]
    for ext, count in survey_data["languages_top"]:
        lines.append(f"| `{ext}` | {count} |")

    lines.extend(["", "### Monolithic Modules (> 400 lines)"])
    if survey_data["monoliths_over_400_lines"]:
        lines.extend(["| File | Lines |", "| :--- | ---: |"])
        for entry in survey_data["monoliths_over_400_lines"]:
            lines.append(f"| `{entry['file']}` | {entry['lines']} |")
    else:
        lines.append("None detected.")

    lines.extend(["", "### Error-Handling Hotspots"])
    if survey_data["error_handling_hotspots"]:
        lines.extend(["| File | Broad Handlers |", "| :--- | ---: |"])
        for entry in survey_data["error_handling_hotspots"]:
            lines.append(f"| `{entry['file']}` | {entry['broad_handlers']} |")
    else:
        lines.append("None detected.")

    if include_scaffold:
        lines.extend([
            "",
            "## 2. Root Causes & Architectural Risks",
            "- Document primary evidence (`file:line`), silent failure paths, and cross-module coupling before writing edits.",
            "",
            "## 3. Proactive User Frictions & UI/UX Shortcomings",
            "- Inspect error surfacing, double-submit guards, 360px+ responsiveness, keyboard focus, and contrast ratios.",
            "",
            "## 4. Failure Modes & Preemptive Mitigations",
            "- Empty, malformed, or boundary inputs",
            "- Cross-platform path separators and missing toolchains",
            "- Concurrency, timeouts, and stale cache state",
            "",
            "## 5. Implementation Plan & Verification Matrix",
            "- Exact files to update, invariants to enforce, automated regression tests, and `ai_linter` strict verification.",
        ])
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Survey a codebase and scaffold a deep-dive design document.")
    parser.add_argument("action_or_target", nargs="?", default=".", help="'survey', 'scaffold', or target path")
    parser.add_argument("target_arg", nargs="?", default=None, help="Target path when subcommand is given")
    parser.add_argument("--topic", default="", help="Topic or objective for the deep-dive document")
    parser.add_argument("--json", action="store_true", help="Emit structured JSON output")
    parser.add_argument("--scaffold", action="store_true", help="Include full design document template sections")
    parser.add_argument("--to-plan", action="store_true", help="Create a temporary sequential plan in the external plan store")
    parser.add_argument("--force", action="store_true", help="Overwrite existing temporary plan when --to-plan is used")
    parser.add_argument("-o", "--output", type=Path, default=None, help="Optional output file path")
    args = parser.parse_args(argv)

    mode = "survey"
    raw_target = args.action_or_target
    if args.action_or_target in ("survey", "scaffold"):
        mode = args.action_or_target
        raw_target = args.target_arg or "."

    target_path = Path(raw_target).resolve()
    if not target_path.exists():
        sys.stderr.write(f"Error: Target path does not exist: {target_path}\n")
        return 1

    data = collect_survey(target_path, topic=args.topic)
    if args.json:
        output_text = json.dumps(data, indent=2) + "\n"
    else:
        output_text = format_markdown_report(data, include_scaffold=(args.scaffold or mode == "scaffold"))

    if args.to_plan:
        plan_root = target_path if target_path.is_dir() else target_path.parent
        ctx_summary = (
            f"Files: {data['total_files']} ({data['source_code_files']} source, {data['test_files']} tests); "
            f"UI stacks: {', '.join(data['ui_frameworks']) or 'None'}; "
            f"Monoliths: {len(data['monoliths_over_400_lines'])}; "
            f"Error hotspots: {len(data['error_handling_hotspots'])}."
        )
        plan_steps = [
            {"title": "Review survey findings and lock acceptance criteria", "verify": "Confirm entrypoints, tests, and constraints."},
            {"title": "Implement core changes sequentially", "verify": "Run targeted unit tests after each edit."},
            {"title": "Run full test suite, UI checks, and strict linter", "verify": "All tests pass and ai_linter reports None. Lint clean."},
        ]
        try:
            created = create_plan_document(
                topic=data["topic"],
                workspace=plan_root,
                context=ctx_summary,
                steps=plan_steps,
                force=args.force,
            )
            sys.stdout.write(f"[OK] Temporary sequential plan created: {created}\n")
        except (OSError, FileExistsError) as err:
            sys.stderr.write(f"Error creating temporary plan: {err}\n")
            return 1
        return 0

    if args.output is not None:
        try:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(output_text, encoding="utf-8")
        except OSError as err:
            sys.stderr.write(f"Error writing deep-dive output: {err}\n")
            return 1
        sys.stdout.write(f"[OK] Deep-dive report written to {args.output}\n")
    else:
        sys.stdout.write(output_text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
