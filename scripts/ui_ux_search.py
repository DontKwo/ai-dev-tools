"""Search tool for UI/UX Pro Max design catalogs, styles, and Impeccable steering verbs."""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
import sys

if __package__ in (None, ""):
    _pkg_parent = str(Path(__file__).resolve().parent.parent)
    if _pkg_parent not in sys.path:
        sys.path.insert(0, _pkg_parent)

from scripts.paths import get_package_root, get_resource_path

REPO_ROOT = get_package_root()
DATA_DIR = get_resource_path("skills", "ui-ux-pro-max", "data")
IMPECCABLE_DIR = get_resource_path("skills", "impeccable", "reference")


def search_csv_data(query: str, filename: str) -> list[dict[str, str]]:
    """Searches a specific CSV dataset for matching rows."""
    path = DATA_DIR / filename
    if not path.is_file():
        return []

    results: list[dict[str, str]] = []
    keywords = [kw.lower() for kw in query.split() if kw]

    try:
        with path.open("r", encoding="utf-8", errors="replace") as f:
            reader = csv.DictReader(f)
            for row in reader:
                combined_text = " ".join(str(v).lower() for v in row.values())
                if all(kw in combined_text for kw in keywords):
                    results.append({k: str(v) for k, v in row.items() if v})
    except Exception:
        return []

    return results


def search_impeccable_verbs(query: str) -> list[dict[str, str]]:
    """Searches Impeccable reference markdown files for steering instructions."""
    if not IMPECCABLE_DIR.is_dir():
        return []

    results: list[dict[str, str]] = []
    keywords = [kw.lower() for kw in query.split() if kw]

    for md_file in IMPECCABLE_DIR.glob("*.md"):
        try:
            content = md_file.read_text(encoding="utf-8", errors="replace")
            content_lower = content.lower()
            if any(kw in md_file.stem.lower() or kw in content_lower for kw in keywords):
                # Extract first paragraph or summary
                lines = [line.strip() for line in content.splitlines() if line.strip() and not line.startswith("#")]
                summary = lines[0] if lines else "No summary available."
                results.append({
                    "verb": md_file.stem,
                    "file": md_file.name,
                    "summary": summary,
                })
        except OSError:
            continue

    return results


def search_all_design_knowledge(query: str) -> dict[str, list[dict[str, str]]]:
    """Aggregates design matches across styles, colors, typography, ux guidelines, and verbs."""
    return {
        "styles": search_csv_data(query, "styles.csv"),
        "colors": search_csv_data(query, "colors.csv"),
        "typography": search_csv_data(query, "typography.csv"),
        "ux_guidelines": search_csv_data(query, "ux-guidelines.csv"),
        "impeccable_verbs": search_impeccable_verbs(query),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Search UI/UX Pro Max and Impeccable design system knowledge.")
    parser.add_argument("query", help="Keywords to search (e.g. 'dark mode', 'bolder', 'minimalist', 'buttons')")
    parser.add_argument("-c", "--category", choices=["styles", "colors", "typography", "ux", "impeccable", "all"], default="all")
    parser.add_argument("--json", action="store_true", help="Output results as JSON")
    args = parser.parse_args()

    results = search_all_design_knowledge(args.query)

    if args.json:
        if args.category != "all":
            category_key = "ux_guidelines" if args.category == "ux" else ("impeccable_verbs" if args.category == "impeccable" else args.category)
            print(json.dumps(results.get(category_key, []), indent=2))
        else:
            print(json.dumps(results, indent=2))
        return

    total_matches = sum(len(items) for items in results.values())
    if total_matches == 0:
        print(f"No design matches found for '{args.query}'")
        return

    print(f"Found {total_matches} design matches for '{args.query}':\n")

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
