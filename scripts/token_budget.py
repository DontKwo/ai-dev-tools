#!/usr/bin/env python3
"""Token counter and context budget analyzer for AI developer workflows."""
import argparse
import os
import sys
from pathlib import Path

IGNORED_DIRS = {
    ".git", ".venv", "venv", "__pycache__", "node_modules", "dist",
    "build", ".ai_checkpoints", ".cache", ".pytest_cache",
}
MAX_TOKEN_FILE_BYTES = 10 * 1024 * 1024

CHARS_PER_TOKEN = 3.8
WORDS_PER_TOKEN = 0.75

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except OSError:
        sys.stdout = sys.stdout


def estimate_tokens(text: str) -> dict[str, int]:
    if not text:
        return {"chars": 0, "words": 0, "lines": 0, "tokens": 0}
    chars = len(text)
    words = len(text.split())
    lines = len(text.splitlines())
    tokens = max(1, int(chars / CHARS_PER_TOKEN))
    return {
        "chars": chars,
        "words": words,
        "lines": lines,
        "tokens": tokens,
    }


def analyze_file(path: Path) -> dict[str, int] | None:
    try:
        if path.is_symlink() or not path.is_file():
            return None
        if path.stat().st_size > MAX_TOKEN_FILE_BYTES:
            return None
        with open(path, "rb") as fh:
            if b"\x00" in fh.read(1024):
                return None
        content = path.read_text(encoding="utf-8", errors="replace")
        return estimate_tokens(content)
    except OSError:
        return None


def format_number(amount: int) -> str:
    return f"{amount:,}"


def scan_directory(target: Path, max_depth: int = 5) -> list[tuple[Path, dict[str, int]]]:
    results: list[tuple[Path, dict[str, int]]] = []
    if target.is_file():
        info = analyze_file(target)
        if info:
            results.append((target, info))
        return results

    if not target.is_dir():
        return results

    for cur_root, dirs, filenames in os.walk(target, followlinks=False):
        cur_path = Path(cur_root)
        try:
            depth = len(cur_path.relative_to(target).parts)
        except ValueError:
            depth = 0
        if max_depth > 0 and depth >= max_depth:
            dirs[:] = []
        else:
            dirs[:] = sorted(d for d in dirs if d not in IGNORED_DIRS and not (cur_path / d).is_symlink())
        for fname in sorted(filenames):
            cand = cur_path / fname
            info = analyze_file(cand)
            if info:
                results.append((cand, info))
    return results


def format_token_distribution(file_token_counts: dict[str, int], total_budget: int) -> str:
    if total_budget <= 0:
        return "No tokens to distribute."
    enc = (getattr(sys.stdout, "encoding", None) or "utf-8").lower()
    bar_char = "█" if "utf" in enc else "#"
    sorted_files = sorted(file_token_counts.items(), key=lambda item: item[1], reverse=True)[:10]
    lines = ["", "Token Distribution (Top 10 Files):", "-" * 72]
    for file_path, tokens in sorted_files:
        pct = (tokens / total_budget) * 100
        chart_bar = bar_char * int(pct / 2)
        display_path = "..." + file_path[-43:] if len(file_path) > 46 else file_path
        lines.append(f"{display_path:<46} {tokens:>8} ({pct:>5.1f}%) | {chart_bar}")
    lines.append("-" * 72)
    return "\n".join(lines)


def print_budget_report(results: list[tuple[Path, dict[str, int]]], root: Path, threshold: int) -> None:
    results.sort(key=lambda item: item[1]["tokens"], reverse=True)

    total_tokens = sum(info["tokens"] for _, info in results)
    total_lines = sum(info["lines"] for _, info in results)
    total_files = len(results)

    sys.stdout.write("=" * 72 + "\n")
    sys.stdout.write("                    AI Context Token Budget Report\n")
    sys.stdout.write("=" * 72 + "\n")
    sys.stdout.write(f"{'File':<46} {'Lines':>8} {'Tokens':>12}\n")
    sys.stdout.write("-" * 72 + "\n")

    flagged_count = 0
    for path, info in results:
        try:
            rel = str(path.relative_to(root))
        except ValueError:
            rel = str(path)
        if rel == ".":
            rel = path.name

        if len(rel) > 44:
            rel = "..." + rel[-41:]

        is_large = info["tokens"] >= threshold
        marker = " [!]" if is_large else ""
        if is_large:
            flagged_count += 1

        sys.stdout.write(f"{rel:<46} {format_number(info['lines']):>8} {format_number(info['tokens']) + marker:>12}\n")

    sys.stdout.write("-" * 72 + "\n")
    sys.stdout.write(f"Total Scanned Files : {total_files}\n")
    sys.stdout.write(f"Total Lines         : {format_number(total_lines)}\n")
    sys.stdout.write(f"Total Estimated Tokens : {format_number(total_tokens)}\n")
    if flagged_count:
        sys.stdout.write(f"[!] Warning: {flagged_count} file(s) exceed {format_number(threshold)} tokens.\n")
    sys.stdout.write("=" * 72 + "\n")


def main() -> int:
    parser = argparse.ArgumentParser(description="Estimate token usage across files and directories.")
    parser.add_argument("target", nargs="?", default=".", help="Target file or directory path")
    parser.add_argument("--threshold", type=int, default=5000, help="Token threshold to flag large files")
    parser.add_argument("--chart", action="store_true", help="Display token distribution breakdown chart")
    args = parser.parse_args()

    if args.threshold < 0:
        sys.stderr.write("Error: --threshold must be >= 0.\n")
        return 1

    root = Path(args.target).resolve()
    if not root.exists():
        sys.stderr.write(f"Error: Path does not exist: {root}\n")
        return 1

    results = scan_directory(root)
    print_budget_report(results, root, args.threshold)

    if args.chart:
        file_counts = {}
        for path, info in results:
            try:
                rel = str(path.relative_to(root))
            except ValueError:
                rel = str(path)
            if rel == ".":
                rel = path.name
            file_counts[rel] = info["tokens"]
        total_tokens = sum(info["tokens"] for _, info in results)
        sys.stdout.write(format_token_distribution(file_counts, total_tokens) + "\n")

    return 0


if __name__ == "__main__":
    sys.exit(main())
