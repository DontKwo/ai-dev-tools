#!/usr/bin/env python3
"""Summarize and display ai_linter.py findings safely in terminals and GitHub Actions."""

from __future__ import annotations

import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from typing import Any

if __package__ in (None, ""):
    _pkg_parent = str(Path(__file__).resolve().parent.parent)
    if _pkg_parent not in sys.path:
        sys.path.insert(0, _pkg_parent)

from scripts.paths import get_scripts_dir  # noqa: 12

FINDING_LINE_RE = re.compile(
    r"^(?P<file>.+?):(?P<line>\d+)\b.*?(?:\bcode=(?P<code>\d+)|\[Rule\s+(?P<rule>\d+)\]|Rule\s+(?P<rword>\d+))(?P<rest>.*)$"
)
TOTAL_RE = re.compile(r"Total\s+violations?\s*:\s*(\d+)", re.IGNORECASE)


def parse_report_text(raw_text: str) -> dict[str, Any]:
    """Parse ai_linter report text into structured findings and counts."""
    findings: list[dict[str, Any]] = []
    rule_counts: Counter[int] = Counter()
    explicit_total: int | None = None

    for raw_line in raw_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        total_match = TOTAL_RE.search(line)
        if total_match:
            explicit_total = int(total_match.group(1))
            continue

        match = FINDING_LINE_RE.match(line)
        if match:
            code_str = match.group("code") or match.group("rule") or match.group("rword") or "0"
            code_val = int(code_str)
            file_str = match.group("file").strip()
            line_no = int(match.group("line"))
            rest = match.group("rest").strip(" :-|->")
            rule_counts[code_val] += 1
            findings.append(
                {
                    "file": file_str,
                    "line": line_no,
                    "rule": code_val,
                    "message": rest or line,
                }
            )

    total = len(findings) if findings else (explicit_total or 0)
    return {
        "total": total,
        "findings": findings,
        "rule_counts": {str(k): v for k, v in sorted(rule_counts.items())},
        "files": sorted({f["file"] for f in findings}),
    }


def format_text_summary(parsed: dict[str, Any], *, max_findings: int = 50) -> str:
    """Render concise terminal-friendly summary of parsed lint findings."""
    findings = parsed.get("findings", [])
    total = int(parsed.get("total", len(findings)))
    if total == 0 and not findings:
        return "No lint violations found."

    lines = [f"Lint Summary: {total} violation(s) across {len(parsed.get('files', []))} file(s)"]
    for item in findings[:max_findings]:
        lines.append(f"  {item['file']}:{item['line']} [Rule {item['rule']}] {item['message']}")
    remaining = len(findings) - max_findings
    if remaining > 0:
        lines.append(f"  ... ({remaining} more finding(s) omitted; narrow target to inspect further)")
    return "\n".join(lines)


def format_markdown_summary(parsed: dict[str, Any], *, max_findings: int = 50) -> str:
    """Render Markdown summary suitable for GitHub Actions job summaries."""
    findings = parsed.get("findings", [])
    total = int(parsed.get("total", len(findings)))
    if total == 0 and not findings:
        return "## ai-dev-tools Lint\n\nAll checked files passed cleanly.\n"

    lines = [
        "## ai-dev-tools Lint Violations",
        "",
        f"Found **{total}** violation(s) across **{len(parsed.get('files', []))}** file(s).",
        "",
        "| File | Line | Rule | Details |",
        "| :--- | ---: | ---: | :--- |",
    ]
    for item in findings[:max_findings]:
        safe_msg = str(item["message"]).replace("|", "\\|")
        lines.append(f"| `{item['file']}` | {item['line']} | Rule {item['rule']} | {safe_msg} |")
    remaining = len(findings) - max_findings
    if remaining > 0:
        lines.append(f"\n_Omitted {remaining} additional violation(s)._")
    return "\n".join(lines) + "\n"


def format_github_annotations(parsed: dict[str, Any], *, limit: int = 20) -> list[str]:
    """Build GitHub Actions workflow error annotation lines."""
    annotations: list[str] = []
    for item in parsed.get("findings", [])[:limit]:
        safe_msg = str(item["message"]).replace("\n", " ").replace("%", "%25")
        annotations.append(
            f"::error file={item['file']},line={item['line']}::Rule {item['rule']}: {safe_msg}"
        )
    return annotations


def run_lint_with_view(lint_args: list[str], *, linter_script: Path | None = None) -> int:
    """Execute ai_linter.py and surface violations cleanly without leaving stray report files."""
    script_path = linter_script or (get_scripts_dir() / "ai_linter.py")
    if not script_path.is_file():
        print(f"Error: Linter script not found: {script_path}", file=sys.stderr)
        return 1

    passthrough_flags = {"-h", "--help", "--noqa", "--report"}
    has_passthrough = any(
        arg in passthrough_flags or arg.startswith("--report=") for arg in lint_args
    )
    if has_passthrough:
        return subprocess.run([sys.executable, str(script_path)] + lint_args, check=False).returncode

    with tempfile.TemporaryDirectory(prefix="adt-lint-view-") as tmp_dir:
        tmp_report = Path(tmp_dir) / "report.txt"
        cmd = [sys.executable, str(script_path)] + lint_args + ["--report", str(tmp_report)]
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)

        for stream_text in (proc.stdout, proc.stderr):
            if not stream_text:
                continue
            filtered = [
                ln for ln in stream_text.splitlines() if not ln.startswith("Report written to ")
            ]
            if filtered:
                print("\n".join(filtered))

        if tmp_report.is_file():
            raw = tmp_report.read_text(encoding="utf-8", errors="replace")
            parsed = parse_report_text(raw)
            if parsed["findings"] or parsed["total"] > 0:
                print(format_text_summary(parsed))
                if os.environ.get("GITHUB_ACTIONS", "").lower() == "true":
                    for ann in format_github_annotations(parsed):
                        print(ann)
                summary_file = os.environ.get("GITHUB_STEP_SUMMARY", "").strip()
                if summary_file:
                    with open(summary_file, "a", encoding="utf-8") as fh:
                        fh.write(format_markdown_summary(parsed))

        return proc.returncode


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for inspecting an existing report or linting via view."""
    parser = argparse.ArgumentParser(description="Format or run ai_linter findings safely.")
    parser.add_argument("target", nargs="?", default=".", help="Report file or directory to inspect/lint")
    parser.add_argument("--markdown", action="store_true", help="Output Markdown table summary")
    parser.add_argument("--json", action="store_true", help="Output parsed findings as JSON")
    args, extra = parser.parse_known_args(argv)

    target_path = Path(args.target)
    if target_path.is_file() and target_path.suffix in (".txt", ".log"):
        parsed = parse_report_text(target_path.read_text(encoding="utf-8", errors="replace"))
        if args.json:
            print(json.dumps(parsed, indent=2))
        elif args.markdown:
            print(format_markdown_summary(parsed))
        else:
            print(format_text_summary(parsed))
        return 1 if parsed["total"] > 0 else 0

    return run_lint_with_view([args.target] + extra)


if __name__ == "__main__":
    sys.exit(main())
