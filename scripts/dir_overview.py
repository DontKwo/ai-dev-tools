#!/usr/bin/env python3
"""Token-Efficient Directory Tree & Codebase Overview for AI Tooling.
Provides a clean, compact visual hierarchy with file sizes and line counts,
automatically ignoring vendor packages, version control, and temporary caches.
"""
import argparse
import os
import sys
from pathlib import Path

DEFAULT_IGNORES = {
    ".git", ".hg", ".svn", ".venv", "venv", "env", "__pycache__", ".pytest_cache",
    ".mypy_cache", ".ruff_cache", "node_modules", "bower_components", "dist",
    "build", ".next", ".nuxt", "target", ".idea", ".vscode", ".lint_cache.json",
}
MAX_LINE_COUNT_BYTES = 20 * 1024 * 1024

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except OSError:
        sys.stdout = sys.stdout


def _supports_unicode_tree() -> bool:
    enc = (getattr(sys.stdout, "encoding", None) or "utf-8").lower()
    return "utf" in enc


def count_lines_and_size(p: Path) -> tuple[int, float]:
    """Return line count and size in KB for a file without reading oversized/binary files."""
    try:
        size_bytes = p.stat().st_size
        size_kb = size_bytes / 1024.0
        if size_bytes > MAX_LINE_COUNT_BYTES:
            return 0, size_kb
        with open(p, "rb") as fh:
            head = fh.read(1024)
            if b"\x00" in head:
                return 0, size_kb
            lines = head.count(b"\n") + sum(chunk.count(b"\n") for chunk in iter(lambda: fh.read(65536), b""))
            if size_bytes > 0 and not head.endswith(b"\n"):
                lines = max(1, lines)
        return lines, size_kb
    except OSError:
        return 0, 0.0


def _safe_sort_key(entry: Path) -> tuple[int, str]:
    try:
        is_file_flag = 1 if (not entry.is_symlink() and entry.is_file()) else 0
    except OSError:
        is_file_flag = 1
    return (is_file_flag, entry.name.lower())


def render_tree(
    dir_path: Path,
    prefix: str = "",
    current_depth: int = 0,
    max_depth: int = 4,
    allowed_exts: set[str] | None = None,
    max_files: int = 150,
    stats: bool = False,
    file_counter: list[int] | None = None,
) -> list[str]:
    if file_counter is None:
        file_counter = [0]

    if current_depth > max_depth or file_counter[0] >= max_files:
        return []

    lines: list[str] = []
    try:
        raw_entries = sorted(dir_path.iterdir(), key=_safe_sort_key)
    except (PermissionError, OSError):
        return [f"{prefix}[Permission Denied]"]

    filtered: list[Path] = []
    for entry in raw_entries:
        if entry.name in DEFAULT_IGNORES or entry.name.startswith("."):
            continue
        if entry.is_symlink():
            filtered.append(entry)
            continue
        try:
            if entry.is_dir():
                filtered.append(entry)
            elif entry.is_file():
                if allowed_exts and entry.suffix.lower() not in allowed_exts:
                    continue
                filtered.append(entry)
        except OSError:
            continue

    unicode_ok = _supports_unicode_tree()
    mid_conn = "├── " if unicode_ok else "|-- "
    last_conn = "└── " if unicode_ok else "`-- "
    mid_pipe = "│   " if unicode_ok else "|   "

    total_entries = len(filtered)
    for i, entry in enumerate(filtered):
        if file_counter[0] >= max_files:
            lines.append(f"{prefix}... [Limit reached: {max_files} files displayed]")
            break

        is_last = i == total_entries - 1
        connector = last_conn if is_last else mid_conn
        next_prefix = prefix + ("    " if is_last else mid_pipe)

        if entry.is_symlink():
            try:
                link_target = os.readlink(entry)
            except OSError:
                link_target = "?"
            lines.append(f"{prefix}{connector}{entry.name} -> {link_target}")
            continue

        if entry.is_dir():
            lines.append(f"{prefix}{connector}{entry.name}/")
            lines.extend(
                render_tree(
                    entry,
                    prefix=next_prefix,
                    current_depth=current_depth + 1,
                    max_depth=max_depth,
                    allowed_exts=allowed_exts,
                    max_files=max_files,
                    stats=stats,
                    file_counter=file_counter,
                )
            )
        elif entry.is_file():
            file_counter[0] += 1
            if stats:
                lcount, size_kb = count_lines_and_size(entry)
                lines.append(f"{prefix}{connector}{entry.name} ({lcount} lines, {size_kb:.1f} KB)")
            else:
                lines.append(f"{prefix}{connector}{entry.name}")

    return lines


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Token-efficient codebase hierarchy and file size visualizer"
    )
    parser.add_argument("target", nargs="?", default=".", help="Target directory (default: .)")
    parser.add_argument("--depth", "-d", type=int, default=3, help="Maximum recursion depth (default: 3)")
    parser.add_argument("--ext", help="Filter by comma-separated file extensions (e.g. py,js,ts)")
    parser.add_argument("--stats", "-s", action="store_true", help="Display line count and file size in KB")
    parser.add_argument("--max-files", "-m", type=int, default=150, help="Maximum files to display (default: 150)")

    args = parser.parse_args()
    if args.depth < 0:
        sys.stderr.write("Error: --depth must be >= 0.\n")
        return 1
    if args.max_files < 1:
        sys.stderr.write("Error: --max-files must be >= 1.\n")
        return 1

    target_path = Path(args.target).resolve()
    if not target_path.exists() or not target_path.is_dir():
        sys.stderr.write(f"Error: Directory does not exist: {target_path}\n")
        return 1

    allowed_exts = None
    if args.ext:
        allowed_exts = {f".{e.strip().lstrip('.').lower()}" for e in args.ext.split(",") if e.strip()}

    sys.stdout.write(f"{target_path.name}/\n")
    tree_lines = render_tree(
        target_path,
        max_depth=args.depth,
        allowed_exts=allowed_exts,
        max_files=args.max_files,
        stats=args.stats,
    )
    for line in tree_lines:
        sys.stdout.write(f"{line}\n")

    return 0


if __name__ == "__main__":
    sys.exit(main())
