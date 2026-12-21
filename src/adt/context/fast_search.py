#!/usr/bin/env python3
"""Fast, Token-Efficient Directory-Aware Search for AI Tooling.
Performs regex or literal text search across codebases, automatically ignoring
version control, virtual environments, binaries, and dependencies.
"""
import argparse
import os
import re
import sys
from pathlib import Path

DEFAULT_IGNORES = {
    ".git", ".hg", ".svn", ".venv", "venv", "env", "__pycache__", ".pytest_cache",
    ".mypy_cache", ".ruff_cache", "node_modules", "bower_components", "dist",
    "build", ".next", ".nuxt", "target", ".idea", ".vscode", ".lint_cache.json",
    ".ai_context_index.sqlite", ".ai_checkpoints",
    ".agent", ".agents", ".claude", ".cline", ".codex", ".cursor", ".windsurf",
}
MAX_SEARCH_FILE_BYTES = 10 * 1024 * 1024

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except OSError:
        sys.stdout = sys.stdout


def is_binary_file(path: Path) -> bool:
    """Check if file is binary or exceeds safe scan bounds."""
    try:
        st = path.stat()
        if st.st_size > MAX_SEARCH_FILE_BYTES:
            return True
        with open(path, "rb") as fh:
            chunk = fh.read(1024)
            return b"\x00" in chunk
    except OSError:
        return True


def search_in_file(
    path: Path,
    pattern: re.Pattern[str],
    context: int = 1,
    max_matches_per_file: int = 10,
) -> list[tuple[int, list[str]]]:
    """Search for pattern in a file and return matches with context lines."""
    if is_binary_file(path):
        return []
    try:
        try:
            content = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            content = path.read_text(encoding="latin-1", errors="replace")
    except OSError:
        return []

    lines = content.replace("\r\n", "\n").replace("\r", "\n").splitlines()
    matches: list[tuple[int, list[str]]] = []
    matched_lines: list[int] = []
    ctx = max(0, context)
    cap = max(1, max_matches_per_file)

    for idx, line in enumerate(lines):
        if pattern.search(line):
            matched_lines.append(idx)
            if len(matched_lines) >= cap:
                break

    if not matched_lines:
        return []

    for m_idx in matched_lines:
        start = max(0, m_idx - ctx)
        end = min(len(lines), m_idx + ctx + 1)
        chunk_lines = [f"{'->' if i == m_idx else '  '} {i + 1:4d} | {lines[i]}" for i in range(start, end)]
        matches.append((m_idx + 1, chunk_lines))

    return matches


def _collect_search_files(target_path: Path, allowed_exts: set[str] | None) -> list[Path]:
    if target_path.is_file():
        if allowed_exts and target_path.suffix.lower() not in allowed_exts:
            return []
        return [target_path]

    collected: list[Path] = []
    for cur_root, dirs, filenames in os.walk(target_path, followlinks=False):
        dirs[:] = sorted(d for d in dirs if d not in DEFAULT_IGNORES and not (Path(cur_root) / d).is_symlink())
        base = Path(cur_root)
        for fname in sorted(filenames):
            if fname in DEFAULT_IGNORES:
                continue
            cand = base / fname
            if cand.is_symlink() or not cand.is_file():
                continue
            if allowed_exts and cand.suffix.lower() not in allowed_exts:
                continue
            collected.append(cand)
    return collected


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Fast, token-efficient regex & symbol search for codebases"
    )
    parser.add_argument("query", help="Search string (literal by default)")
    parser.add_argument("target", nargs="?", default=".", help="Target directory (default: .)")
    parser.add_argument("--regex", action="store_true", help="Treat query as regular expression")
    parser.add_argument("-i", "--ignore-case", action="store_true", help="Case-insensitive search")
    parser.add_argument("-C", "--context", type=int, default=1, help="Context lines around match (default: 1)")
    parser.add_argument("--ext", help="Filter by comma-separated file extensions (e.g. py,ts,md)")
    parser.add_argument("--max-results", "-m", type=int, default=30, help="Maximum total matches to return (default: 30)")
    parser.add_argument("--names-only", action="store_true", help="Only list matching filenames")

    args = parser.parse_args()
    if args.context < 0:
        sys.stderr.write("Error: --context must be >= 0.\n")
        return 1
    if args.max_results < 1:
        sys.stderr.write("Error: --max-results must be >= 1.\n")
        return 1

    target_path = Path(args.target).resolve()
    if not target_path.exists():
        sys.stderr.write(f"Error: Target path does not exist: {target_path}\n")
        return 1

    flags = re.IGNORECASE if args.ignore_case else 0
    query_str = args.query if args.regex else re.escape(args.query)
    try:
        pattern = re.compile(query_str, flags)
    except re.error as err:
        sys.stderr.write(f"Error: Invalid regular expression '{query_str}': {err}\n")
        return 1

    allowed_exts = None
    if args.ext:
        allowed_exts = {f".{e.strip().lstrip('.').lower()}" for e in args.ext.split(",") if e.strip()}

    files_to_scan = _collect_search_files(target_path, allowed_exts)
    total_matches = 0
    matched_files = 0
    cwd_resolved = Path.cwd().resolve()

    for p in files_to_scan:
        if total_matches >= args.max_results:
            sys.stdout.write(f"\n[!] Reached maximum limit of {args.max_results} results. Narrow your search.\n")
            break

        if is_binary_file(p):
            continue

        remaining = args.max_results - total_matches
        results = search_in_file(p, pattern, context=args.context, max_matches_per_file=min(10, remaining))
        if not results:
            continue

        matched_files += 1
        if args.names_only:
            total_matches += 1
            sys.stdout.write(f"{p}\n")
            continue

        try:
            rel = p.relative_to(cwd_resolved)
        except ValueError:
            rel = p
        sys.stdout.write(f"File: {rel}\n")
        for _line_no, chunk in results:
            total_matches += 1
            for line_str in chunk:
                sys.stdout.write(f"{line_str}\n")
            sys.stdout.write("\n")

    if not args.names_only:
        sys.stdout.write(f"Total: {total_matches} match(es) across {matched_files} file(s).\n")

    return 0 if matched_files > 0 else 1


if __name__ == "__main__":
    sys.exit(main())
