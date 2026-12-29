"""Search tool for UI/UX Pro Max design catalogs, styles, and Impeccable steering verbs."""

from __future__ import annotations

import argparse
import csv
from functools import lru_cache
import gzip
import json
from pathlib import Path
import re
import sys
from typing import TextIO
import urllib.error
import urllib.request

from adt.paths import get_package_root, get_resource_path

REPO_ROOT = get_package_root()
DATA_DIR = get_resource_path("skills", "ui-redesign", "data")
IMPECCABLE_DIR = get_resource_path("skills", "ui-redesign", "reference")
_CSV_CACHE: dict[Path, list[tuple[str, dict[str, str]]]] = {}
_VERB_CACHE: dict[Path, list[tuple[str, str, str, str]]] = {}


def _open_csv_stream(path: Path) -> TextIO:
    if path.suffix == ".gz":
        return gzip.open(path, "rt", encoding="utf-8", errors="replace")
    return path.open("r", encoding="utf-8", errors="replace")


def _load_csv_rows(filename: str) -> list[tuple[str, dict[str, str]]]:
    path = DATA_DIR / filename
    if not path.is_file() and not filename.endswith(".gz"):
        gz_path = DATA_DIR / f"{filename}.gz"
        if gz_path.is_file():
            path = gz_path
    if not path.is_file():
        return []
    cached = _CSV_CACHE.get(path)
    if cached is not None:
        return cached
    rows: list[tuple[str, dict[str, str]]] = []
    try:
        with _open_csv_stream(path) as fh:
            reader = csv.DictReader(fh)
            for raw_row in reader:
                cleaned = {k: str(v) for k, v in raw_row.items() if v}
                searchable = " ".join(v.lower() for v in cleaned.values())
                rows.append((searchable, cleaned))
    except Exception:
        return []
    _CSV_CACHE[path] = rows
    return rows


def search_csv_data(query: str, filename: str) -> list[dict[str, str]]:
    """Searches a specific CSV dataset for matching rows."""
    rows = _load_csv_rows(filename)
    if not rows:
        return []
    keywords = [kw.lower() for kw in query.split() if kw]
    return [row for searchable, row in rows if all(kw in searchable for kw in keywords)]


def _load_impeccable_verbs() -> list[tuple[str, str, str, str]]:
    cached = _VERB_CACHE.get(IMPECCABLE_DIR)
    if cached is not None:
        return cached
    if not IMPECCABLE_DIR.is_dir():
        return []
    entries: list[tuple[str, str, str, str]] = []
    for md_file in sorted(IMPECCABLE_DIR.glob("*.md")):
        try:
            content = md_file.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        lines = [line.strip() for line in content.splitlines() if line.strip() and not line.startswith("#")]
        summary = lines[0] if lines else "No summary available."
        entries.append((md_file.stem, md_file.name, content.lower(), summary))
    _VERB_CACHE[IMPECCABLE_DIR] = entries
    return entries


def search_impeccable_verbs(query: str) -> list[dict[str, str]]:
    """Searches Impeccable reference markdown files for steering instructions."""
    entries = _load_impeccable_verbs()
    if not entries:
        return []
    keywords = [kw.lower() for kw in query.split() if kw]
    return [
        {"verb": verb, "file": fname, "summary": summary}
        for verb, fname, content_lower, summary in entries
        if any(kw in verb.lower() or kw in content_lower for kw in keywords)
    ]


@lru_cache(maxsize=128)
def _search_all_cached(query: str) -> dict[str, tuple[dict[str, str], ...]]:
    return {
        "styles": tuple(search_csv_data(query, "styles.csv")),
        "colors": tuple(search_csv_data(query, "colors.csv")),
        "typography": tuple(search_csv_data(query, "typography.csv")),
        "ux_guidelines": tuple(search_csv_data(query, "ux-guidelines.csv")),
        "design_systems": tuple(search_csv_data(query, "design-systems.csv")),
        "components": tuple(search_csv_data(query, "component-registries.csv")),
        "impeccable_verbs": tuple(search_impeccable_verbs(query)),
    }


def search_all_design_knowledge(query: str) -> dict[str, list[dict[str, str]]]:
    """Aggregate design matches, including component registries and steering verbs."""
    return {key: list(items) for key, items in _search_all_cached(query).items()}


_SAFE_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,60}$")
_DESIGN_MD_RAW_URL = "https://raw.githubusercontent.com/VoltAgent/awesome-design-md/main/design-md/{slug}/DESIGN.md"


def build_design_md(slug: str, fetch_remote: bool = False) -> str:
    """Return a DESIGN.md specification from the curated catalog or upstream awesome-design-md."""
    cleaned = slug.strip().lower()
    if not _SAFE_SLUG_RE.match(cleaned):
        raise ValueError(f"Invalid design system slug: {slug!r}")

    if fetch_remote:
        url = _DESIGN_MD_RAW_URL.format(slug=cleaned)
        req = urllib.request.Request(url, headers={"User-Agent": "ai-dev-tools/adt"})
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:  # noqa: 31
                if resp.status == 200:
                    return resp.read().decode("utf-8", errors="replace")
        except (urllib.error.URLError, TimeoutError, OSError) as err:
            sys.stderr.write(f"[design-md] Remote fetch skipped ({err}); using local preset.\n")

    rows = [row for _, row in _load_csv_rows("design-systems.csv") if row.get("Slug", "").lower() == cleaned]
    if not rows:
        matches = search_csv_data(cleaned, "design-systems.csv")
        rows = matches[:1]
    if not rows:
        available = ", ".join(row.get("Slug", "") for _, row in _load_csv_rows("design-systems.csv") if row.get("Slug"))
        raise ValueError(f"Design system '{slug}' not found locally. Available: {available}")

    entry = rows[0]
    return "\n".join([
        f"# DESIGN.md ({entry.get('Name', cleaned)} Reference)",
        "",
        f"Source preset: `{entry.get('Slug', cleaned)}` (theme: `{entry.get('Theme', 'light')}`)",
        "",
        "## Color Tokens",
        "",
        f"- Primary Accent: `{entry.get('Primary', 'inherit')}`",
        f"- Canvas Background: `{entry.get('Canvas', 'inherit')}`",
        f"- Elevated Surface: `{entry.get('Surface', 'inherit')}`",
        f"- Primary Ink: `{entry.get('Ink', 'inherit')}`",
        f"- Hairline Border: `{entry.get('Hairline', 'inherit')}`",
        "",
        "## Typography & Rhythm",
        "",
        f"- Font Stack: `{entry.get('Fonts', 'System Sans + Mono')}`",
        "- Spacing Scale: 4px increments; tabular numerals for telemetry and counts.",
        "",
        "## Visual Direction",
        "",
        f"- {entry.get('Notes', 'Clean domain-focused layout.')}",
        "- Keep primary interactive controls >= 44x44px, WCAG AA contrast >= 4.5:1, and zero AI slop tells.",
        "",
    ])


def main() -> None:
    parser = argparse.ArgumentParser(description="Search UI/UX Pro Max, Impeccable, and DESIGN.md design knowledge.")
    parser.add_argument("query", nargs="?", default="", help="Keywords to search (e.g. 'dark mode', 'bolder', 'linear')")
    parser.add_argument(
        "-c",
        "--category",
        choices=["styles", "colors", "typography", "ux", "impeccable", "design-md", "components", "all"],
        default="all",
    )
    parser.add_argument("--design-md", help="Emit a ready-to-use DESIGN.md preset by slug (e.g. linear.app, stripe)")
    parser.add_argument("--fetch", action="store_true", help="Fetch full upstream DESIGN.md from VoltAgent/awesome-design-md when using --design-md")
    parser.add_argument("--json", action="store_true", help="Output results as JSON")
    args = parser.parse_args()

    if args.design_md:
        try:
            print(build_design_md(args.design_md, fetch_remote=bool(args.fetch)))
        except ValueError as err:
            sys.stderr.write(f"Error: {err}\n")
            sys.exit(1)
        return

    if not args.query.strip():
        parser.print_help()
        return

    results = search_all_design_knowledge(args.query)

    category_map = {"ux": "ux_guidelines", "impeccable": "impeccable_verbs", "design-md": "design_systems"}
    category_key = category_map.get(args.category, args.category)
    if args.json:
        print(json.dumps(results if args.category == "all" else results[category_key], indent=2))
        return

    total_matches = sum(len(items) for items in results.values()) if args.category == "all" else len(results[category_key])
    if total_matches == 0:
        print(f"No design matches found for '{args.query}'")
        return

    print(f"Found {total_matches} design matches for '{args.query}':\n")

    if results["design_systems"] and args.category in ("all", "design-md"):
        print("--- DESIGN.md System Presets ---")
        for item in results["design_systems"][:5]:
            print(
                f"  [{item.get('Slug', '')}] {item.get('Name', '')} ({item.get('Theme', '')}) "
                f"canvas={item.get('Canvas', '')} primary={item.get('Primary', '')} - {item.get('Notes', '')}"
            )
        print()

    if results["components"] and args.category in ("all", "components"):
        print("--- UI Component Registries ---")
        for item in results["components"][:5]:
            print(f"  [{item['Name']}] {item['Best For']} ({item['Stack']})")
            print(f"    {item['Docs']} | {item['Repository']} | {item['License']}")
        print()

    if results["impeccable_verbs"] and args.category in ("all", "impeccable"):
        print("--- Impeccable Steering Verbs ---")
        for item in results["impeccable_verbs"][:5]:
            print(f"  [{item['verb']}] {item['summary']}")
        print()

    if results["styles"] and args.category in ("all", "styles"):
        print("--- Visual Aesthetics & Styles ---")
        for item in results["styles"][:5]:
            name = item.get("Style Category") or item.get("Style") or item.get("name", "Style")
            desc = item.get("Keywords") or item.get("Best For") or item.get("Description") or item.get("summary", "")
            print(f"  [{name}]: {desc}")
        print()

    if results["typography"] and args.category in ("all", "typography"):
        print("--- Font Pairings & Typography ---")
        for item in results["typography"][:5]:
            pairing = item.get("Font Pairing Name") or item.get("name", "Pairing")
            heading = item.get("Heading Font", "")
            body = item.get("Body Font", "")
            best_for = item.get("Best For", "")
            fonts = f"{heading} + {body}".strip(" +")
            detail = f" ({fonts})" if fonts else ""
            suffix = f" - {best_for}" if best_for else ""
            print(f"  [{pairing}{detail}]{suffix}")
        print()

    if results["colors"] and args.category in ("all", "colors"):
        print("--- Color Palettes & Tokens ---")
        for item in results["colors"][:5]:
            print(f"  {item}")
        print()

    if results["ux_guidelines"] and args.category in ("all", "ux"):
        print("--- UX Guidelines & Heuristics ---")
        for item in results["ux_guidelines"][:5]:
            title = item.get("Issue") or item.get("Category") or item.get("Title") or item.get("Guideline", "Guideline")
            rule = item.get("Do") or item.get("Description") or item.get("Rule", "")
            print(f"  [{title}]: {rule}")
        print()


if __name__ == "__main__":
    main()
