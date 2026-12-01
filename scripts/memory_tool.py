"""Persistent two-tier memory manager for preferences and project contexts."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
MEMORY_DIR = REPO_ROOT / "memory"


def ensure_memory_dir() -> Path:
    """Creates the memory directory hierarchy if absent."""
    MEMORY_DIR.mkdir(parents=True, exist_ok=True)
    (MEMORY_DIR / "projects").mkdir(parents=True, exist_ok=True)
    return MEMORY_DIR


def get_memory_summary() -> str:
    """Returns combined summary of global user preferences and repo profiles."""
    ensure_memory_dir()
    summary_parts: list[str] = []

    for name in ("user-profile.md", "preferences.md"):
        path = MEMORY_DIR / name
        if path.is_file():
            text = path.read_text(encoding="utf-8", errors="replace").strip()
            summary_parts.append(f"### {name}\n{text}")

    projects_dir = MEMORY_DIR / "projects"
    project_files = list(projects_dir.glob("*.md"))
    if project_files:
        summary_parts.append("### Project Contexts")
        for pf in project_files:
            summary_parts.append(f"- {pf.name}: {pf.stat().st_size} bytes")

    return "\n\n".join(summary_parts) if summary_parts else "No persistent memory records found."


def search_memory(query: str) -> list[tuple[str, str, int]]:
    """Searches memory markdown files for query keywords."""
    ensure_memory_dir()
    results: list[tuple[str, str, int]] = []
    keywords = [kw.lower() for kw in query.split() if kw]
    if not keywords:
        return results

    all_files = list(MEMORY_DIR.glob("*.md")) + list((MEMORY_DIR / "projects").glob("*.md"))

    for f in all_files:
        if not f.is_file():
            continue
        try:
            lines = f.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue

        for idx, line in enumerate(lines, start=1):
            line_lower = line.lower()
            matches = sum(1 for kw in keywords if kw in line_lower)
            if matches > 0:
                results.append((f.name, line.strip(), matches))

    results.sort(key=lambda item: item[2], reverse=True)
    return results


def record_memory(topic: str, note: str, project_name: str | None = None) -> None:
    """Appends a new dated note to preferences or project memory."""
    ensure_memory_dir()
    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    if project_name:
        target_file = MEMORY_DIR / "projects" / f"{project_name}.md"
    else:
        target_file = MEMORY_DIR / "preferences.md"

    entry = f"\n- **{now_str} [{topic}]**: {note}\n"

    if target_file.exists():
        with target_file.open("a", encoding="utf-8") as f:
            f.write(entry)
    else:
        content = f"# Persistent Memory: {project_name or 'Preferences'}\n{entry}"
        target_file.write_text(content, encoding="utf-8")


def main() -> None:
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
            print(f"No memory matches found for '{args.query}'")
            return
        print(f"Found {len(matches)} matches:")
        for filename, snippet, score in matches[:15]:
            print(f"  [{filename}] {snippet}")
    elif args.subcommand == "summary":
        print(get_memory_summary())
    elif args.subcommand == "record":
        record_memory(args.topic, args.note, project_name=args.project)
        print(f"[OK] Memory recorded under topic '{args.topic}'")
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
