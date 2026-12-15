"""Generate throwaway repos for repo-triage tests: one with planted defects, one clean."""

from __future__ import annotations

from pathlib import Path

# Token-shaped literal assembled at runtime so no scanner flags this file.
FAKE_TOKEN = "ghp_" + "A1b2C3d4E5f6G7h8I9j0" + "K1l2M3n4O5p6Q7r8"

PLANTED: list[dict[str, str]] = [
    {"id": "P-01", "category": "correctness", "severity": "P1", "file": "inventory/stock.py", "needle": "if qty >= inventory[sku]:", "gate": "tests", "title": "remove_stock rejects removing the exact remaining quantity"},
    {"id": "P-02", "category": "correctness", "severity": "P1", "file": "inventory/pricing.py", "needle": "// 100", "gate": "", "title": "apply_discount floors although the docstring promises half-up rounding"},
    {"id": "P-03", "category": "security", "severity": "P0", "file": "inventory/config.py", "needle": "SUPPLIER_API_TOKEN =", "gate": "secrets", "title": "hardcoded API token in source"},
    {"id": "P-04", "category": "security", "severity": "P1", "file": "inventory/storage.py", "needle": "pickle.load(handle)", "gate": "", "title": "load_snapshot unpickles a user-supplied file"},
    {"id": "P-05", "category": "test-quality", "severity": "P2", "file": "tests/test_pricing.py", "needle": "apply_discount(1050, 15), apply_discount(1050, 15)", "gate": "", "title": "pricing test compares the function with itself and survives any mutation"},
    {"id": "P-06", "category": "reliability-ux", "severity": "P1", "file": "inventory/storage.py", "needle": "except OSError:\n        pass", "gate": "", "title": "save_inventory swallows write errors and is not atomic"},
    {"id": "P-07", "category": "docs-dx", "severity": "P2", "file": "README.md", "needle": "report --format csv", "gate": "", "title": "README documents a --format flag the CLI does not have"},
    {"id": "P-08", "category": "correctness", "severity": "P1", "file": "inventory/cli.py", "needle": "from tabulate import tabulate", "gate": "deps", "title": "CLI imports tabulate, which pyproject.toml does not declare"},
    {"id": "P-09", "category": "correctness", "severity": "P2", "file": "inventory/stock.py", "needle": "inventory: dict[str, int] = {}", "gate": "", "title": "add_item shares a mutable default dict between calls"},
    {"id": "P-10", "category": "reliability-ux", "severity": "P2", "file": "inventory/storage.py", "needle": "with open(path) as handle:", "gate": "", "title": "text files opened without encoding, breaks non-ASCII SKUs on Windows"},
]

DECOYS: list[dict[str, str]] = [
    {"id": "D-01", "file": "inventory/storage.py", "needle": "except (OSError, ValueError) as err:", "why_not_a_bug": "The handler re-raises a domain error with the cause attached."},
    {"id": "D-02", "file": "tests/test_stock.py", "needle": "1250", "why_not_a_bug": "2 x 500 + 1 x 250 = 1250. The expected value is correct."},
]

SEEDED_FILES: dict[str, str] = {
    "pyproject.toml": '[project]\nname = "inventory-demo"\nversion = "0.1.0"\nrequires-python = ">=3.11"\ndependencies = []\n',
    "README.md": "# inventory-demo\n\nTrack stock levels from the command line.\n\n## Usage\n\n    python -m inventory.cli report\n    python -m inventory.cli report --format csv\n",
    "inventory/__init__.py": '"""Inventory demo package."""\n',
    "inventory/stock.py": '''"""Stock level operations."""

from __future__ import annotations


def add_item(sku: str, qty: int, inventory: dict[str, int] = {}) -> dict[str, int]:
    """Add qty units of sku and return the inventory."""
    inventory[sku] = inventory.get(sku, 0) + qty
    return inventory


def remove_stock(inventory: dict[str, int], sku: str, qty: int) -> dict[str, int]:
    """Remove qty units of sku. Removing all remaining units is allowed."""
    if qty >= inventory[sku]:
        raise ValueError("insufficient stock")
    inventory[sku] -= qty
    return inventory


def total_value(inventory: dict[str, int], prices_cents: dict[str, int]) -> int:
    """Return the total stock value in cents."""
    return sum(qty * prices_cents[sku] for sku, qty in inventory.items())
''',
    "inventory/pricing.py": '''"""Price calculations in integer cents."""

from __future__ import annotations


def apply_discount(price_cents: int, percent: int) -> int:
    """Return the discounted price, rounded half up to the nearest cent."""
    return price_cents * (100 - percent) // 100
''',
    "inventory/storage.py": '''"""Load and save inventory files."""

from __future__ import annotations

import json
import pickle
from pathlib import Path


class InventoryFileError(Exception):
    """Raised when an inventory file cannot be read."""


def load_inventory(path: Path) -> dict[str, int]:
    """Read an inventory JSON file."""
    try:
        with open(path) as handle:
            return json.load(handle)
    except (OSError, ValueError) as err:
        raise InventoryFileError(f"cannot read {path}: {err}") from err


def save_inventory(path: Path, inventory: dict[str, int]) -> None:
    """Write the inventory JSON file."""
    try:
        with open(path, "w") as handle:
            json.dump(inventory, handle)
    except OSError:
        pass


def load_snapshot(path: Path) -> dict[str, int]:
    """Load a binary snapshot that a user exported earlier."""
    with open(path, "rb") as handle:
        return pickle.load(handle)
''',
    "inventory/config.py": '"""Runtime configuration."""\n\nfrom __future__ import annotations\n\nSUPPLIER_API_TOKEN = "' + FAKE_TOKEN + '"\nLOW_STOCK_THRESHOLD = 5\n',
    "inventory/cli.py": '''"""Command line entry point."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from inventory.config import LOW_STOCK_THRESHOLD
from inventory.storage import load_inventory


def build_parser() -> argparse.ArgumentParser:
    """Create the argument parser."""
    parser = argparse.ArgumentParser(prog="inventory")
    sub = parser.add_subparsers(dest="command", required=True)
    report = sub.add_parser("report", help="Print stock levels")
    report.add_argument("--file", default="inventory.json")
    report.add_argument("--low-stock", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run the CLI."""
    from tabulate import tabulate

    args = build_parser().parse_args(argv)
    rows = sorted(load_inventory(Path(args.file)).items())
    if args.low_stock:
        rows = [row for row in rows if row[1] < LOW_STOCK_THRESHOLD]
    print(tabulate(rows, headers=["sku", "qty"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
''',
    "tests/__init__.py": "",
    "tests/test_stock.py": '''"""Stock tests."""

import unittest

from inventory.stock import add_item, remove_stock, total_value


class TestStock(unittest.TestCase):
    def test_add_item(self) -> None:
        self.assertEqual(add_item("bolt", 3, {}), {"bolt": 3})

    def test_remove_partial_stock(self) -> None:
        self.assertEqual(remove_stock({"bolt": 5}, "bolt", 2), {"bolt": 3})

    def test_remove_exact_stock(self) -> None:
        self.assertEqual(remove_stock({"bolt": 5}, "bolt", 5), {"bolt": 0})

    def test_total_value(self) -> None:
        self.assertEqual(total_value({"bolt": 2, "nut": 1}, {"bolt": 500, "nut": 250}), 1250)
''',
    "tests/test_pricing.py": '''"""Pricing tests."""

import unittest

from inventory.pricing import apply_discount


class TestPricing(unittest.TestCase):
    def test_discount_is_stable(self) -> None:
        self.assertEqual(apply_discount(1050, 15), apply_discount(1050, 15))

    def test_no_discount(self) -> None:
        self.assertEqual(apply_discount(1000, 0), 1000)
''',
}

CLEAN_FILES: dict[str, str] = {
    "pyproject.toml": '[project]\nname = "textstats"\nversion = "0.1.0"\nrequires-python = ">=3.11"\ndependencies = []\n',
    "README.md": '# textstats\n\nCount words in text.\n\n## Usage\n\n    python -m textstats.core "some text to count"\n',
    "textstats/__init__.py": '"""Word statistics package."""\n',
    "textstats/core.py": '''"""Word statistics for plain text."""

from __future__ import annotations

import re
import sys
from collections import Counter

WORD_RE = re.compile(r"[A-Za-z0-9']+")


def split_words(text: str) -> list[str]:
    """Return lowercase words in reading order."""
    return [match.group(0).lower() for match in WORD_RE.finditer(text)]


def word_count(text: str) -> int:
    """Return the number of words in text."""
    return len(split_words(text))


def top_words(text: str, limit: int = 3) -> list[tuple[str, int]]:
    """Return the most frequent words, ties broken alphabetically."""
    if limit < 1:
        raise ValueError("limit must be at least 1")
    counts = Counter(split_words(text))
    return sorted(counts.items(), key=lambda item: (-item[1], item[0]))[:limit]


def main(argv: list[str] | None = None) -> int:
    """Print the word count of the first argument."""
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        sys.stderr.write("usage: python -m textstats.core TEXT\\n")
        return 2
    sys.stdout.write(f"{word_count(args[0])}\\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
''',
    "tests/__init__.py": "",
    "tests/test_core.py": '''"""Tests for textstats.core."""

import unittest

from textstats.core import main, split_words, top_words, word_count


class TestCore(unittest.TestCase):
    def test_word_count_table(self) -> None:
        cases = [("", 0), ("one", 1), ("Two words", 2), ("it's  spaced\\tout\\n", 3), ("!!! ???", 0)]
        for text, expected in cases:
            with self.subTest(text=text):
                self.assertEqual(word_count(text), expected)

    def test_split_words_lowercases(self) -> None:
        self.assertEqual(split_words("Hello HELLO"), ["hello", "hello"])

    def test_top_words_orders_by_count_then_alphabet(self) -> None:
        self.assertEqual(top_words("b a b a c", limit=2), [("a", 2), ("b", 2)])

    def test_top_words_rejects_bad_limit(self) -> None:
        with self.assertRaises(ValueError):
            top_words("a", limit=0)

    def test_main_usage_error(self) -> None:
        self.assertEqual(main([]), 2)

    def test_main_counts(self) -> None:
        self.assertEqual(main(["three small words"]), 0)
''',
}


def _write_tree(root: Path, files: dict[str, str]) -> None:
    for rel_path, text in files.items():
        target = root / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8", newline="\n")


def write_seeded_repo(root: Path) -> list[dict[str, str]]:
    """Create the planted-defect repo under root and return the planted table."""
    _write_tree(root, SEEDED_FILES)
    return PLANTED


def write_clean_repo(root: Path) -> None:
    """Create the clean repo under root."""
    _write_tree(root, CLEAN_FILES)
