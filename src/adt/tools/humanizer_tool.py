"""Tool to audit and purify AI writing tells from documentation and text files."""

from __future__ import annotations

import argparse
from pathlib import Path
import re
import sys

from adt.report_format import format_keyed_findings

MAX_HUMANIZE_BYTES = 5 * 1024 * 1024
INLINE_CODE_SPAN_RE = re.compile(r"(`+[^`]*?`+)")

FLUFF_WORDS = [
    r"\bpivotal\b",
    r"\bdelve\b",
    r"\bdelving\b",
    r"\btestament\b",
    r"\btapestry\b",
    r"\brobust\b",
    r"\bboasts\b",
    r"\bseamlessly\b",
    r"\brevolutionize\b",
    r"\bbeacon\b",
    r"\bgame-" + r"changer\b",
    r"\bmeticulous\b",
    r"\bcrucial\b",
    r"\bparamount\b",
]

NEGATIVE_PARALLELISMS = [
    r"\bnot\s+only\b[\w\s,]+?\bbut\s+also\b",
    r"\bnot\s+just\b[\w\s,]+?\bbut\b",
    r"\bmore\s+than\s+just\b",
]

COPULATIVE_AVOIDANCE = [
    (r"\bserves\s+as\b", "is"),
    (r"\bstands\s+as\b", "is"),
    (r"\bacts\s+as\b", "is"),
    (r"\bfunctions\s+as\b", "is"),
]

STAGED_OPENERS = [
    r"^[ \t]*In\s+today's\s+[\w\s-]+,\s*",
    r"^[ \t]*At\s+its\s+core,\s*",
    r"^[ \t]*When\s+it\s+comes\s+to\s+[\w\s-]+,\s*",
    r"^[ \t]*In\s+the\s+realm\s+of\s+[\w\s-]+,\s*",
    r"^[ \t]*It\s+is\s+worth\s+noting\s+that\s*",
    r"^[ \t]*It\s+is\s+important\s+to\s+(?:remember|note)\s+that\s*",
]


def _split_inline_code(line: str) -> list[str]:
    return INLINE_CODE_SPAN_RE.split(line)


def audit_ai_tells(text: str) -> list[tuple[str, str, int]]:
    """Audits text lines for AI writing patterns outside fenced and inline code."""
    violations: list[tuple[str, str, int]] = []
    lines = text.splitlines()
    in_fence = False
    fence_char = ""

    for idx, line in enumerate(lines, start=1):
        stripped = line.lstrip()
        if stripped.startswith(("```", "~~~")):
            marker = stripped[:3]
            if not in_fence:
                in_fence = True
                fence_char = marker[0]
            elif marker[0] == fence_char:
                in_fence = False
                fence_char = ""
            continue
        if in_fence:
            continue

        prose_only = " ".join(part for p_idx, part in enumerate(_split_inline_code(line)) if p_idx % 2 == 0)

        if "\u2014" in prose_only:
            violations.append(("EM_DASH", "Em dash detected (rewrite without em dashes)", idx))

        for pattern in NEGATIVE_PARALLELISMS:
            if re.search(pattern, prose_only, re.IGNORECASE):
                violations.append(("NEGATIVE_PARALLELISM", f"Negative parallelism matched '{pattern}'", idx))

        for pattern, _ in COPULATIVE_AVOIDANCE:
            if re.search(pattern, prose_only, re.IGNORECASE):
                violations.append(("COPULATIVE_AVOIDANCE", f"Copulative avoidance matched '{pattern}'", idx))

        for pattern in STAGED_OPENERS:
            if re.search(pattern, prose_only, re.IGNORECASE):
                violations.append(("STAGED_OPENER", f"Staged opener matched '{pattern}'", idx))

        for pattern in FLUFF_WORDS:
            match = re.search(pattern, prose_only, re.IGNORECASE)
            if match:
                violations.append(("FLUFF_VOCABULARY", f"Fluff word '{match.group(0)}' detected", idx))

    return violations


def _clean_prose_segment(segment: str, is_line_start: bool) -> str:
    modified = segment.replace("\u2014", ", ").replace(" -- ", ", ")
    for pattern, replacement in COPULATIVE_AVOIDANCE:
        modified = re.sub(pattern, replacement, modified, flags=re.IGNORECASE)
    if is_line_start:
        for pattern in STAGED_OPENERS:
            modified = re.sub(pattern, "", modified, flags=re.IGNORECASE)
    return modified


def clean_ai_tells(text: str) -> str:
    """Removes or simplifies common AI writing patterns outside code blocks and spans."""
    had_trailing_newline = text.endswith("\n")
    output_lines: list[str] = []
    in_fence = False
    fence_char = ""

    for line in text.splitlines():
        stripped = line.lstrip()
        if stripped.startswith(("```", "~~~")):
            marker = stripped[:3]
            if not in_fence:
                in_fence = True
                fence_char = marker[0]
            elif marker[0] == fence_char:
                in_fence = False
                fence_char = ""
            output_lines.append(line)
            continue
        if in_fence:
            output_lines.append(line)
            continue

        parts = _split_inline_code(line)
        rebuilt: list[str] = []
        for p_idx, part in enumerate(parts):
            if p_idx % 2 == 1:
                rebuilt.append(part)
            else:
                rebuilt.append(_clean_prose_segment(part, is_line_start=(p_idx == 0)))
        output_lines.append("".join(rebuilt))

    joined = "\n".join(output_lines)
    if had_trailing_newline and not joined.endswith("\n"):
        joined += "\n"
    return joined


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit and clean AI writing tells.")
    parser.add_argument("target", help="Target text or markdown file")
    parser.add_argument("--fix", action="store_true", help="Apply mechanical fixes in-place")
    args = parser.parse_args()

    target_path = Path(args.target)
    if not target_path.is_file():
        sys.stderr.write(f"Error: Target file not found: {target_path}\n")
        return 1

    try:
        if target_path.stat().st_size > MAX_HUMANIZE_BYTES:
            sys.stderr.write(f"Error: Target file exceeds {MAX_HUMANIZE_BYTES} byte limit: {target_path}\n")
            return 1
        with open(target_path, "rb") as fh:
            if b"\x00" in fh.read(1024):
                sys.stderr.write(f"Error: Refusing binary file: {target_path}\n")
                return 1
        content = target_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as err:
        sys.stderr.write(f"Error reading {target_path}: {err}\n")
        return 1

    violations = audit_ai_tells(content)

    if args.fix:
        cleaned = clean_ai_tells(content)
        try:
            target_path.write_text(cleaned, encoding="utf-8")
        except OSError as err:
            sys.stderr.write(f"Error writing {target_path}: {err}\n")
            return 1
        remaining = audit_ai_tells(cleaned)
        sys.stdout.write(
            f"Purified {len(violations) - len(remaining)} patterns in {target_path}. Remaining: {len(remaining)}\n"
        )
        return 0

    if not violations:
        sys.stdout.write(f"[OK] No AI writing tells detected in {target_path}\n")
        return 0
    rows = [(target_path, line_num, code, msg) for code, msg, line_num in violations]
    report = format_keyed_findings(
        rows,
        root=target_path.parent,
        header=f"Found {len(violations)} AI writing tell(s)",
        item_label="TELLS",
    )
    sys.stdout.write(report + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
