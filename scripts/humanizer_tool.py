"""Tool to audit and purify AI writing tells from documentation and text files."""

from __future__ import annotations

import argparse
from pathlib import Path
import re
import sys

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


def audit_ai_tells(text: str) -> list[tuple[str, str, int]]:
    """Audits text lines for AI writing patterns."""
    violations: list[tuple[str, str, int]] = []
    lines = text.splitlines()

    for idx, line in enumerate(lines, start=1):
        if "\u2014" in line:
            violations.append(("EM_DASH", "Em dash detected (rewrite without em dashes)", idx))

        for pattern in NEGATIVE_PARALLELISMS:
            if re.search(pattern, line, re.IGNORECASE):
                violations.append(("NEGATIVE_PARALLELISM", f"Negative parallelism matched '{pattern}'", idx))

        for pattern, _ in COPULATIVE_AVOIDANCE:
            if re.search(pattern, line, re.IGNORECASE):
                violations.append(("COPULATIVE_AVOIDANCE", f"Copulative avoidance matched '{pattern}'", idx))

        for pattern in STAGED_OPENERS:
            if re.search(pattern, line, re.IGNORECASE):
                violations.append(("STAGED_OPENER", f"Staged opener matched '{pattern}'", idx))

        for pattern in FLUFF_WORDS:
            match = re.search(pattern, line, re.IGNORECASE)
            if match:
                violations.append(("FLUFF_VOCABULARY", f"Fluff word '{match.group(0)}' detected", idx))

    return violations


def clean_ai_tells(text: str) -> str:
    """Removes or simplifies common AI writing patterns."""
    output_lines: list[str] = []

    for line in text.splitlines():
        modified = line.replace("\u2014", ", ")
        modified = modified.replace(" -- ", ", ")

        for pattern, replacement in COPULATIVE_AVOIDANCE:
            modified = re.sub(pattern, replacement, modified, flags=re.IGNORECASE)

        for pattern in STAGED_OPENERS:
            modified = re.sub(pattern, "", modified, flags=re.IGNORECASE)

        output_lines.append(modified)

    return "\n".join(output_lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Audit and clean AI writing tells.")
    parser.add_argument("target", help="Target text or markdown file")
    parser.add_argument("--fix", action="store_true", help="Apply mechanical fixes in-place")
    args = parser.parse_args()

    target_path = Path(args.target)
    if not target_path.is_file():
        print(f"Error: Target file not found: {target_path}", file=sys.stderr)
        sys.exit(1)

    content = target_path.read_text(encoding="utf-8", errors="replace")
    violations = audit_ai_tells(content)

    if args.fix:
        cleaned = clean_ai_tells(content)
        target_path.write_text(cleaned, encoding="utf-8")
        remaining = audit_ai_tells(cleaned)
        print(f"Purified {len(violations) - len(remaining)} patterns in {target_path}. Remaining: {len(remaining)}")
    else:
        if not violations:
            print(f"[OK] No AI writing tells detected in {target_path}")
            return
        print(f"Found {len(violations)} AI writing tells in {target_path}:")
        for code, msg, line_num in violations:
            print(f"  Line {line_num} [{code}]: {msg}")


if __name__ == "__main__":
    main()
