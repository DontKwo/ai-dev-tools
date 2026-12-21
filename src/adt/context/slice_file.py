#!/usr/bin/env python3
"""Token-Efficient File Slicer for AI Tooling.
Reads exact line ranges, head, or tail of files with line numbers, avoiding full-file context dumps.
"""
import argparse
import re
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except OSError:
        sys.stdout = sys.stdout


def get_file_slice(
    file_path: Path,
    start: int = 1,
    end: int | None = None,
    head: int | None = None,
    tail: int | None = None,
    numbered: bool = True,
) -> tuple[str, int, int, int]:
    with open(file_path, "rb") as fh:
        if b"\x00" in fh.read(1024):
            raise ValueError(f"Binary file cannot be sliced as text: {file_path.name}")

    if head is not None:
        head_limit = max(0, head)
        collected: list[str] = []
        total_lines = 0
        with open(file_path, "r", encoding="utf-8", errors="replace") as fh:
            for idx, raw_line in enumerate(fh, 1):
                total_lines = idx
                if idx <= head_limit:
                    collected.append(raw_line.rstrip("\r\n"))
                else:
                    break
        if total_lines > head_limit:
            with open(file_path, "rb") as fh_count:
                total_lines = sum(1 for _ in fh_count)
        start = 1 if collected else 0
        end = len(collected)
        out_lines = [
            (f"{i + 1:5d} | {ln}" if numbered else ln)
            for i, ln in enumerate(collected)
        ]
        return "\n".join(out_lines), start, end, total_lines

    content = file_path.read_text(encoding="utf-8", errors="replace")
    lines = content.splitlines()
    total_lines = len(lines)

    if tail is not None:
        tail_count = max(0, tail)
        if tail_count == 0 or total_lines == 0:
            return "", (1 if total_lines == 0 else 0), 0, total_lines
        start = max(1, total_lines - tail_count + 1)
        end = total_lines
    else:
        start = max(1, start)
        end = min(total_lines, end if end is not None else total_lines)
        if end < start:
            return "", start, end, total_lines

    out_lines = []
    for i in range(start - 1, end):
        if numbered:
            out_lines.append(f"{i + 1:5d} | {lines[i]}")
        else:
            out_lines.append(lines[i])
    return "\n".join(out_lines), start, end, total_lines


def slice_lines(
    file_path: Path,
    start: int = 1,
    end: int | None = None,
    head: int | None = None,
    tail: int | None = None,
    numbered: bool = True,
) -> int:
    try:
        text, s_line, e_line, total = get_file_slice(
            file_path, start, end, head, tail, numbered
        )
    except Exception as e:
        print(f"Error reading file {file_path}: {e}", file=sys.stderr)
        return 1

    if total == 0:
        print(f"--- File: {file_path.name} (Empty file, 0 lines) ---")
    elif e_line < s_line or e_line == 0:
        print(f"--- File: {file_path.name} (Empty slice, 0 of {total} lines) ---")
    else:
        print(f"--- File: {file_path.name} (Lines {s_line}-{e_line} of {total}) ---")
    if text:
        print(text)
    return 0


def parse_range(range_str: str) -> tuple[int, int | None]:
    """Parse range string like '50-100', '50:100', or '50'."""
    clean = range_str.replace(":", "-")
    if "-" in clean:
        parts = clean.split("-", 1)
        start = int(parts[0]) if parts[0].strip() else 1
        end = int(parts[1]) if parts[1].strip() else None
        return start, end
    return int(clean), int(clean)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Inspect targeted line ranges of a file with line numbers"
    )
    parser.add_argument("target", help="File path, optionally with range (e.g. main.py or main.py:50-100)")
    parser.add_argument("range", nargs="?", help="Line range (e.g. 50-100, 50:, :100)")
    parser.add_argument("--head", type=int, help="Show first N lines")
    parser.add_argument("--tail", type=int, help="Show last N lines")
    parser.add_argument("--no-numbers", action="store_true", help="Omit line numbers")

    args = parser.parse_args()

    target_str = args.target
    start = 1
    end = None

    range_suffix_match = re.match(r"^(.+?):(\d*[-:]?\d*)$", target_str)
    if range_suffix_match and range_suffix_match.group(2) and not Path(target_str).exists():
        target_path = Path(range_suffix_match.group(1)).resolve()
        try:
            start, end = parse_range(range_suffix_match.group(2))
        except ValueError as err:
            print(f"Error: Invalid line range '{range_suffix_match.group(2)}': {err}", file=sys.stderr)
            return 1
    else:
        target_path = Path(target_str).resolve()
        if args.range:
            try:
                start, end = parse_range(args.range)
            except ValueError as err:
                print(f"Error: Invalid line range '{args.range}': {err}", file=sys.stderr)
                return 1

    if not target_path.exists() or not target_path.is_file():
        print(f"Error: File does not exist: {target_path}", file=sys.stderr)
        return 1

    return slice_lines(
        target_path,
        start=start,
        end=end,
        head=args.head,
        tail=args.tail,
        numbered=not args.no_numbers,
    )


if __name__ == "__main__":
    sys.exit(main())

