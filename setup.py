"""Setuptools build configuration for bundling runtime templates, configs, assets, and skills."""

from __future__ import annotations

import os
from pathlib import Path
from setuptools import setup

ROOT = Path(__file__).resolve().parent
RESOURCE_DIRS = ("templates", "configs", "assets", "skills", "packages")
ROOT_DATA_FILES = ("config.yaml", "linter_custom.example.yaml")


def _collect_data_files() -> list[tuple[str, list[str]]]:
    entries: list[tuple[str, list[str]]] = []
    root_files = [name for name in ROOT_DATA_FILES if (ROOT / name).is_file()]
    if root_files:
        entries.append(("share/ai-dev-tools", root_files))

    for res_dir in RESOURCE_DIRS:
        base_dir = ROOT / res_dir
        if not base_dir.is_dir():
            continue
        for cur_root, dirs, filenames in os.walk(base_dir):
            dirs[:] = sorted(d for d in dirs if d not in ("__pycache__", "node_modules", "target", "dist"))
            rel_dir = Path(cur_root).relative_to(ROOT).as_posix()
            files = [
                (Path(cur_root) / fname).relative_to(ROOT).as_posix()
                for fname in sorted(filenames)
                if fname != ".DS_Store" and not fname.endswith(".pyc")
            ]
            if files:
                entries.append((f"share/ai-dev-tools/{rel_dir}", files))
    return entries


setup(data_files=_collect_data_files())
