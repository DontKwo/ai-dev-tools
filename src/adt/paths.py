"""Shared package, resource, report, and launcher path resolution independent of working directory."""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path


def get_package_dir() -> Path:
    """Return the installed or checkout `adt` package directory."""
    return Path(__file__).resolve().parent


def get_package_root() -> Path:
    """Resolve the root directory containing templates, configs, assets, and skills."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        meipass_root = Path(meipass).resolve()
        if (meipass_root / "templates").is_dir():
            return meipass_root

    checkout_root = get_package_dir().parent.parent
    if (checkout_root / "templates").is_dir() and (checkout_root / "pyproject.toml").is_file():
        return checkout_root

    for prefix in (sys.prefix, sys.base_prefix):
        share_root = Path(prefix) / "share" / "ai-dev-tools"
        if (share_root / "templates").is_dir():
            return share_root

    return checkout_root


def get_resource_path(*parts: str) -> Path:
    """Return path to a bundled resource file or directory."""
    return get_package_root().joinpath(*parts)


def is_repo_checkout() -> bool:
    """Return True when running directly from a source repository checkout."""
    pkg_root = get_package_root()
    return (pkg_root / "pyproject.toml").is_file() and get_package_dir().parent.parent == pkg_root


def get_module_path(relative: str) -> Path:
    """Return the file path of an `adt` submodule such as `linter/engine.py`."""
    return get_package_dir().joinpath(*relative.split("/"))


def _resolve_checkout_or_module(script_name: str, module_rel: str) -> Path:
    launcher = get_package_root() / "scripts" / script_name
    if is_repo_checkout() and launcher.is_file():
        return launcher
    return get_module_path(module_rel)


def get_linter_script() -> Path:
    """Return the runnable linter script: checkout launcher or installed engine module."""
    return _resolve_checkout_or_module("ai_linter.py", "linter/engine.py")


def get_link_checker_script() -> Path:
    """Return the runnable link checker: checkout launcher or installed module."""
    return _resolve_checkout_or_module("link_checker.py", "tools/link_checker.py")


def get_report_dir() -> Path:
    """Return the writable directory for lint reports, created on demand."""
    report_dir = Path(tempfile.gettempdir()) / "ai-dev-tools-reports"
    report_dir.mkdir(parents=True, exist_ok=True)
    return report_dir


def get_frontend_dist_path() -> Path:
    """Return the bundled React 19 Studio single-file HTML."""
    packaged = get_package_dir() / "gui_dist" / "index.html"
    if packaged.is_file():
        return packaged
    return get_resource_path("src", "adt", "gui_dist", "index.html")


def module_argv(module: str) -> list[str]:
    """Return argv that runs an `adt` module with the current interpreter."""
    return [sys.executable, "-m", module]


def subprocess_env() -> dict[str, str]:
    """Return an environment that lets child interpreters import `adt` from a checkout."""
    env = dict(os.environ)
    src_dir = str(get_package_dir().parent)
    current = env.get("PYTHONPATH", "")
    if src_dir not in current.split(os.pathsep):
        env["PYTHONPATH"] = src_dir + (os.pathsep + current if current else "")
    return env
