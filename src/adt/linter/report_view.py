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

from adt.linter.catalog import LEGEND  # noqa: 12
from adt.paths import get_linter_script  # noqa: 12

FINDING_LINE_RE = re.compile(
    r"^(?P<file>.+?):(?P<line>\d+)\b.*?(?:\bcode=(?P<code>\d+)|\[Rule\s+(?P<rule>\d+)\]|Rule\s+(?P<rword>\d+))(?P<rest>.*)$"
)
TOTAL_RE = re.compile(r"Total\s+violations?\s*:\s*(\d+)", re.IGNORECASE)


def parse_report_text(raw_text: str) -> dict[str, Any]:
    """Parse compact dictionary or flat ai_linter reports into structured findings."""
    findings: list[dict[str, Any]] = []
    rule_counts: Counter[int] = Counter()
    explicit_total: int | None = None
    section = ""
    file_map: dict[str, str] = {}
    rule_map: dict[int, str] = {}

    for raw_line in raw_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line in ("FILES", "RULES", "LEGEND", "VIOLATIONS"):
            section = line
            continue
        if line.startswith("ROOT "):
            continue
        total_match = TOTAL_RE.search(line)
        if total_match:
            explicit_total = int(total_match.group(1))
            continue

        if section == "FILES" and "=" in line:
            fid, fpath = line.split("=", 1)
            file_map[fid.strip()] = fpath.strip()
            continue
        if section in ("RULES", "LEGEND") and "=" in line:
            code_part, desc = line.split("=", 1)
            if code_part.strip().isdigit():
                rule_map[int(code_part.strip())] = desc.strip()
            continue

        compact_match = re.match(r"^(F\d+):\s*(.+)$", line)
        if compact_match and compact_match.group(1) in file_map:
            file_str = file_map[compact_match.group(1)]
            for token in compact_match.group(2).split():
                if "@" not in token:
                    continue
                code_s, lines_s = token.split("@", 1)
                if not code_s.isdigit():
                    continue
                code_val = int(code_s)
                msg = rule_map.get(code_val) or LEGEND.get(code_val, f"Rule {code_val}")
                for ln_s in lines_s.split(","):
                    if not ln_s.isdigit():
                        continue
                    rule_counts[code_val] += 1
                    findings.append({"file": file_str, "line": int(ln_s), "rule": code_val, "message": msg})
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
    """Render concise terminal-friendly summary grouping repeated file+rule lines."""
    findings = parsed.get("findings", [])
    total = int(parsed.get("total", len(findings)))
    if total == 0 and not findings:
        return "No lint violations found."

    grouped: dict[tuple[str, int, str], list[int]] = {}
    for item in findings:
        key = (str(item["file"]), int(item["rule"]), str(item["message"]))
        grouped.setdefault(key, []).append(int(item["line"]))

    lines = [f"Lint Summary: {total} violation(s) across {len(parsed.get('files', []))} file(s)"]
    items = list(grouped.items())
    for (fpath, rule, msg), line_nos in items[:max_findings]:
        ln_str = ",".join(str(n) for n in sorted(set(line_nos)))
        lines.append(f"  {fpath}:{ln_str} [Rule {rule}] {msg}")
    remaining = len(items) - max_findings
    if remaining > 0:
        lines.append(f"  ... ({remaining} more group(s) omitted; narrow target to inspect further)")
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


def _to_relative_uri(file_path: str, base_dir: Path) -> str:
    raw = str(file_path).strip()
    try:
        resolved = Path(raw).resolve()
        return resolved.relative_to(base_dir.resolve()).as_posix()
    except (OSError, ValueError):
        return raw.replace("\\", "/").lstrip("./")


def format_sarif(parsed: dict[str, Any], *, base_dir: Path | None = None) -> dict[str, Any]:
    """Render parsed lint violations as SARIF 2.1.0 for GitHub Code Scanning."""
    root = (base_dir or Path.cwd()).resolve()
    rules = [
        {
            "id": f"ADT{int(code):03d}",
            "name": f"Rule{int(code)}",
            "shortDescription": {"text": desc},
        }
        for code, desc in sorted(LEGEND.items())
    ]
    results = []
    for item in parsed.get("findings", []):
        rule_code = int(item.get("rule", 0))
        rule_id = f"ADT{rule_code:03d}"
        msg = str(item.get("message") or LEGEND.get(rule_code, f"Linter Rule {rule_code}"))
        results.append(
            {
                "ruleId": rule_id,
                "level": "warning",
                "message": {"text": msg},
                "locations": [
                    {
                        "physicalLocation": {
                            "artifactLocation": {
                                "uri": _to_relative_uri(str(item.get("file", "")), root),
                                "uriBaseId": "%SRCROOT%",
                            },
                            "region": {"startLine": max(1, int(item.get("line", 1)))},
                        }
                    }
                ],
            }
        )
    return {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "ai-dev-tools",
                        "informationUri": "https://github.com/DontKwo/ai-dev-tools",
                        "rules": rules,
                    }
                },
                "results": results,
            }
        ],
    }


def _extract_view_format(lint_args: list[str]) -> tuple[str, str | None, list[str]]:
    fmt = "text"
    sarif_out: str | None = None
    cleaned: list[str] = []
    idx = 0
    while idx < len(lint_args):
        arg = lint_args[idx]
        if arg == "--format" and idx + 1 < len(lint_args):
            fmt = lint_args[idx + 1].strip().lower()
            idx += 2
            continue
        if arg.startswith("--format="):
            fmt = arg.split("=", 1)[1].strip().lower()
            idx += 1
            continue
        if arg == "--sarif-out" and idx + 1 < len(lint_args):
            sarif_out = lint_args[idx + 1]
            idx += 2
            continue
        if arg.startswith("--sarif-out="):
            sarif_out = arg.split("=", 1)[1]
            idx += 1
            continue
        cleaned.append(arg)
        idx += 1
    return fmt, sarif_out, cleaned


def run_lint_with_view(lint_args: list[str], *, linter_script: Path | None = None) -> int:
    """Execute ai_linter.py and surface violations cleanly without leaving stray report files."""
    script_path = linter_script or get_linter_script()
    if not script_path.is_file():
        print(f"Error: Linter script not found: {script_path}", file=sys.stderr)
        return 1

    output_format, sarif_out, forwarded_args = _extract_view_format(lint_args)
    passthrough_flags = {"-h", "--help", "--noqa", "--report"}
    has_passthrough = any(
        arg in passthrough_flags or arg.startswith("--report=") for arg in forwarded_args
    )
    if has_passthrough and output_format == "text" and sarif_out is None:
        return subprocess.run([sys.executable, str(script_path)] + forwarded_args, check=False).returncode

    with tempfile.TemporaryDirectory(prefix="adt-lint-view-") as tmp_dir:
        tmp_report = Path(tmp_dir) / "report.txt"
        cmd = [sys.executable, str(script_path)] + forwarded_args + ["--report", str(tmp_report)]
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)

        raw = tmp_report.read_text(encoding="utf-8", errors="replace") if tmp_report.is_file() else ""
        parsed = parse_report_text(raw) if raw else {"total": 0, "findings": [], "rule_counts": {}, "files": []}
        base_dir = Path(forwarded_args[0]).resolve() if forwarded_args and not forwarded_args[0].startswith("-") and Path(forwarded_args[0]).is_dir() else Path.cwd()

        if sarif_out:
            sarif_payload = json.dumps(format_sarif(parsed, base_dir=base_dir), indent=2)
            Path(sarif_out).parent.mkdir(parents=True, exist_ok=True)
            Path(sarif_out).write_text(sarif_payload + "\n", encoding="utf-8")

        if output_format == "sarif":
            print(json.dumps(format_sarif(parsed, base_dir=base_dir), indent=2))
            return proc.returncode
        if output_format == "json":
            print(json.dumps(parsed, indent=2))
            return proc.returncode
        if output_format == "markdown":
            print(format_markdown_summary(parsed))
            return proc.returncode

        for stream_text in (proc.stdout, proc.stderr):
            if not stream_text:
                continue
            filtered = [
                ln for ln in stream_text.splitlines() if not ln.startswith("Report written to ")
            ]
            if filtered:
                print("\n".join(filtered))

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
    parser.add_argument(
        "--format",
        choices=("text", "json", "markdown", "sarif"),
        default=None,
        help="Output format (text, json, markdown, or sarif)",
    )
    parser.add_argument("--sarif-out", default=None, help="Optional file path to write SARIF 2.1.0 output")
    args, extra = parser.parse_known_args(argv)

    fmt = args.format
    if fmt is None:
        if args.json:
            fmt = "json"
        elif args.markdown:
            fmt = "markdown"
        else:
            fmt = "text"

    target_path = Path(args.target)
    if target_path.is_file() and target_path.suffix in (".txt", ".log"):
        parsed = parse_report_text(target_path.read_text(encoding="utf-8", errors="replace"))
        if fmt == "sarif":
            sarif_str = json.dumps(format_sarif(parsed), indent=2)
            if args.sarif_out:
                Path(args.sarif_out).write_text(sarif_str + "\n", encoding="utf-8")
            print(sarif_str)
        elif fmt == "json":
            print(json.dumps(parsed, indent=2))
        elif fmt == "markdown":
            print(format_markdown_summary(parsed))
        else:
            print(format_text_summary(parsed))
        return 1 if parsed["total"] > 0 else 0

    pass_args = [args.target] + extra + ["--format", fmt]
    if args.sarif_out:
        pass_args.extend(["--sarif-out", args.sarif_out])
    return run_lint_with_view(pass_args)


if __name__ == "__main__":
    sys.exit(main())
