"""Persistent two-tier memory manager for preferences and project contexts."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import os
from pathlib import Path
import sys

if __package__ in (None, ""):
    _pkg_parent = str(Path(__file__).resolve().parent.parent)
    if _pkg_parent not in sys.path:
        sys.path.insert(0, _pkg_parent)

from scripts.paths import get_package_root, is_repo_checkout

REPO_ROOT = get_package_root()
_ENV_MEM = os.environ.get("ADT_MEMORY_DIR", "").strip()
if _ENV_MEM:
    MEMORY_DIR = Path(_ENV_MEM).expanduser()
elif is_repo_checkout():
    MEMORY_DIR = REPO_ROOT / "memory"
else:
    MEMORY_DIR = Path.cwd() / "memory"


def ensure_memory_dir() -> Path:
    """Creates the memory directory hierarchy if absent."""
    MEMORY_DIR.mkdir(parents=True, exist_ok=True)
    (MEMORY_DIR / "projects").mkdir(parents=True, exist_ok=True)
    return MEMORY_DIR


def _validate_project_file(project_name: str) -> Path:
    cleaned = project_name.strip()
    if not cleaned or "/" in cleaned or "\\" in cleaned or ".." in cleaned or cleaned in (".", ".."):
        raise ValueError(f"Invalid project name '{project_name}'")
    projects_root = (MEMORY_DIR / "projects").resolve()
    target = (projects_root / f"{cleaned}.md").resolve()
    try:
        target.relative_to(projects_root)
    except ValueError as err:
        raise ValueError(f"Project name '{project_name}' escapes memory projects directory") from err
    return target


def get_memory_summary() -> str:
    """Returns combined summary of global user preferences and repo profiles."""
    ensure_memory_dir()
    summary_parts: list[str] = []

    for name in ("user-profile.md", "preferences.md"):
        path = MEMORY_DIR / name
        if path.is_file() and not path.is_symlink():
            try:
                text = path.read_text(encoding="utf-8", errors="replace").strip()
                summary_parts.append(f"### {name}\n{text}")
            except OSError:
                continue

    projects_dir = MEMORY_DIR / "projects"
    project_files = sorted(
        (p for p in projects_dir.glob("*.md") if p.is_file() and not p.is_symlink()),
        key=lambda p: p.name.lower(),
    )
    if project_files:
        summary_parts.append("### Project Contexts")
        for pf in project_files:
            try:
                summary_parts.append(f"- {pf.name}: {pf.stat().st_size} bytes")
            except OSError:
                continue

    return "\n\n".join(summary_parts) if summary_parts else "No persistent memory records found."


def search_memory(query: str) -> list[tuple[str, str, int]]:
    """Searches memory markdown files for query keywords."""
    ensure_memory_dir()
    results: list[tuple[str, str, int]] = []
    keywords = [kw.lower() for kw in query.split() if kw]
    if not keywords:
        return results

    all_files = sorted(MEMORY_DIR.glob("*.md")) + sorted((MEMORY_DIR / "projects").glob("*.md"))

    for f in all_files:
        if f.is_symlink() or not f.is_file():
            continue
        try:
            lines = f.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue

        for _idx, line in enumerate(lines, start=1):
            line_lower = line.lower()
            matches = sum(1 for kw in keywords if kw in line_lower)
            if matches > 0:
                results.append((f.name, line.strip(), matches))

    results.sort(key=lambda item: item[2], reverse=True)
    return results


def record_memory(topic: str, note: str, project_name: str | None = None) -> None:
    """Appends a new dated note to preferences or project memory."""
    clean_topic = topic.strip()
    clean_note = note.strip()
    if not clean_topic or not clean_note:
        raise ValueError("Both topic and note must be non-empty")

    ensure_memory_dir()
    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    if project_name is not None:
        target_file = _validate_project_file(project_name)
    else:
        target_file = MEMORY_DIR / "preferences.md"

    entry = f"\n- **{now_str} [{clean_topic}]**: {clean_note}\n"

    if target_file.exists():
        with target_file.open("a", encoding="utf-8") as fh:
            fh.write(entry)
    else:
        content = f"# Persistent Memory: {project_name or 'Preferences'}\n{entry}"
        target_file.write_text(content, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Persistent two-tier memory manager.")
    subparsers = parser.add_subparsers(dest="subcommand", help="Memory actions")

    search_p = subparsers.add_parser("search", help="Search memory files for keywords")
    search_p.add_argument("query", help="Keywords to search")

    subparsers.add_parser("summary", help="Print overall memory summary")

    record_p = subparsers.add_parser("record", help="Record a new memory entry")
    record_p.add_argument("--topic", required=True, help="Topic category")
    record_p.add_argument("--note", required=True, help="Memory note content")
    record_p.add_argument("--project", default=None, help="Target project name (optional)")

    args = parser.parse_args()

    if args.subcommand == "search":
        matches = search_memory(args.query)
        if not matches:
            sys.stdout.write(f"No memory matches found for '{args.query}'\n")
            return 0
        sys.stdout.write(f"Found {len(matches)} matches:\n")
        for filename, snippet, _score in matches[:15]:
            sys.stdout.write(f"  [{filename}] {snippet}\n")
        return 0
    if args.subcommand == "summary":
        sys.stdout.write(get_memory_summary() + "\n")
        return 0
    if args.subcommand == "record":
        try:
            record_memory(args.topic, args.note, project_name=args.project)
        except (ValueError, OSError) as err:
            sys.stderr.write(f"Error recording memory: {err}\n")
            return 1
        sys.stdout.write(f"[OK] Memory recorded under topic '{args.topic}'\n")
        return 0

    parser.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
