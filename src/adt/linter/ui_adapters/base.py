"""Base protocol and common types for UI toolkit adapters."""

import hashlib
import os
import re
from pathlib import Path
from typing import Protocol
from adt.linter.ui_models import BypassPattern, Site, UiFileFacts

DETECT_SKIP_DIRS = {
    ".git", ".venv", "venv", "node_modules", "__pycache__", ".pytest_cache",
    ".mypy_cache", ".ruff_cache", ".tox", ".nox", "dist", "build", "target", "vendor",
    "wasm-pkg", ".wasm-pkg",
    ".agent", ".agents", ".claude", ".cline", ".codex", ".cursor", ".windsurf",
}


def iter_project_files(
    root: Path,
    suffixes: tuple[str, ...] | set[str] | None = None,
    filenames: set[str] | None = None,
    name_prefixes: tuple[str, ...] = (),
) -> list[Path]:
    """Walk project tree while pruning virtualenvs, build outputs, and VCS dirs."""
    if not root.is_dir():
        return []
    matches: list[Path] = []
    suf_set = {s.lower() for s in suffixes} if suffixes else None
    for cur_root, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in DETECT_SKIP_DIRS]
        base = Path(cur_root)
        for fname in files:
            if filenames and fname in filenames:
                matches.append(base / fname)
                continue
            if name_prefixes and fname.startswith(name_prefixes):
                matches.append(base / fname)
                continue
            if suf_set and Path(fname).suffix.lower() in suf_set:
                matches.append(base / fname)
    return matches


def compute_source_hash(source_fragment: str) -> str:
    cleaned = "".join(source_fragment.split())
    return hashlib.sha256(cleaned.encode("utf-8")).hexdigest()[:16]


def scan_hex_color_sites(path: Path, source: str, pattern: str, message: str = "Hardcoded hex color outside theme") -> list[Site]:
    if any(tok in path.name.lower() for tok in ("theme", "resource", "color")):
        return []
    sites: list[Site] = []
    regex = re.compile(pattern)
    for idx, line in enumerate(source.splitlines(), 1):
        if regex.search(line):
            sites.append(Site(file=path, line=idx, code=28, message=message))
    return sites


def scan_ambiguous_mass_unit_sites(path: Path, source: str) -> list[Site]:
    sites: list[Site] = []
    for idx, line in enumerate(source.splitlines(), 1):
        if re.search(r"""["'][^"']*\btons?\b[^"']*["']""", line, re.IGNORECASE):
            sites.append(Site(file=path, line=idx, code=90, message="Ambiguous mass unit ('tons') in UI"))
    return sites


class UiAdapter(Protocol):
    name: str
    extensions: tuple[str, ...]

    def detect(self, root: Path) -> bool: ...

    def extract(self, path: Path, source: str) -> UiFileFacts: ...

    def test_bypass_patterns(self) -> list[BypassPattern]: ...

    def tooltip_literal_sites(self, path: Path, source: str) -> list[Site]: ...

    def color_literal_sites(self, path: Path, source: str) -> list[Site]: ...

    def wheel_hazards(self, path: Path, source: str) -> list[Site]: ...

    def selectable_text_hazards(self, path: Path, source: str) -> list[Site]: ...

    def precision_hazards(self, path: Path, source: str) -> list[Site]: ...

    def missing_tooltip_sites(self, path: Path, source: str) -> list[Site]: ...

    def layout_hazards(self, path: Path, source: str) -> list[Site]: ...

    def design_token_sites(self, path: Path, source: str) -> list[Site]: ...

    def keyboard_operability_sites(self, path: Path, source: str) -> list[Site]: ...

    def raw_unicode_escape_sites(self, path: Path, source: str) -> list[Site]: ...

    def unguarded_mutation_sites(self, path: Path, source: str) -> list[Site]: ...

    def unbounded_collection_sites(self, path: Path, source: str) -> list[Site]: ...
