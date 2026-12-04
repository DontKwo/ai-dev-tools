"""Shared package, script, and resource path resolution independent of working directory."""

from __future__ import annotations

from pathlib import Path
import sys


def get_scripts_dir() -> Path:
    """Return the directory containing packaged or checkout script modules."""
    return Path(__file__).resolve().parent


def get_package_root() -> Path:
    """Resolve the root directory containing templates, configs, assets, and skills."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        meipass_root = Path(meipass).resolve()
        if (meipass_root / "templates").is_dir():
            return meipass_root

    parent_root = get_scripts_dir().parent
    if (parent_root / "templates").is_dir():
        return parent_root

    for prefix in (sys.prefix, sys.base_prefix):
        share_root = Path(prefix) / "share" / "ai-dev-tools"
        if (share_root / "templates").is_dir():
            return share_root

    return parent_root


def get_resource_path(*parts: str) -> Path:
    """Return path to a bundled resource file or directory."""
    return get_package_root().joinpath(*parts)


def is_repo_checkout() -> bool:
    """Return True when running directly from a source repository checkout."""
    pkg_root = get_package_root()
    return (pkg_root / "pyproject.toml").is_file() and get_scripts_dir().parent == pkg_root


def ensure_package_importable() -> None:
    """Ensure the parent of scripts/ is importable when running a script file directly."""
    parent_str = str(get_scripts_dir().parent)
    if parent_str not in sys.path:
        sys.path.insert(0, parent_str)
