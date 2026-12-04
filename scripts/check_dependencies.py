#!/usr/bin/env python3
"""Hallucinated Dependency Scanner.
Scans Python codebases for AI-generated hallucinated imports, undeclared packages,
and unused dependencies across requirements.txt, pyproject.toml, and setup.py.
"""
import argparse
import ast
import importlib.metadata
import json
import os
import re
import sys
from pathlib import Path

try:
    import tomllib  # noqa: 22
except ImportError:
    tomllib = None  # type: ignore[assignment]

IGNORED_DEP_DIRS = {
    ".git", ".venv", "venv", "__pycache__", "build", "dist", ".pytest_cache", ".ruff_cache",
}
MAX_PY_SOURCE_BYTES = 5 * 1024 * 1024

FALLBACK_STDLIB = {
    "__future__", "_thread", "abc", "argparse", "array", "ast", "asyncio", "atexit",
    "base64", "bdb", "binascii", "bisect", "builtins", "bz2", "calendar", "cmath",
    "cmd", "code", "codecs", "codeop", "collections", "colorsys", "compileall",
    "concurrent", "configparser", "contextlib", "contextvars", "copy", "copyreg",
    "cProfile", "crypt", "csv", "ctypes", "curses", "dataclasses", "datetime",
    "dbm", "decimal", "difflib", "dis", "distutils", "doctest", "email", "encodings",
    "ensurepip", "enum", "errno", "faulthandler", "fcntl", "filecmp", "fileinput",
    "fnmatch", "fractions", "ftplib", "functools", "gc", "getopt", "getpass",
    "gettext", "glob", "graphlib", "gzip", "hashlib", "heapq", "hmac", "html",
    "http", "idlelib", "imaplib", "imghdr", "importlib", "inspect", "io",
    "ipaddress", "itertools", "json", "keyword", "lib2to3", "linecache", "locale",
    "logging", "lzma", "mailbox", "mailcap", "marshal", "math", "mimetypes",
    "mmap", "modulefinder", "msilib", "msvcrt", "multiprocessing", "netrc",
    "nis", "nntplib", "numbers", "operator", "optparse", "os", "ossaudiodev",
    "pathlib", "pdb", "pickle", "pickletools", "pipes", "pkgutil", "platform",
    "plistlib", "poplib", "posix", "posixpath", "pprint", "profile", "pstats",
    "pty", "pwd", "py_compile", "pyclbr", "pydoc", "queue", "quopri", "random",
    "re", "readline", "reprlib", "resource", "rlcompleter", "runpy", "sched",
    "secrets", "select", "selectors", "shelve", "shlex", "shutil", "signal",
    "site", "smtpd", "smtplib", "sndhdr", "socket", "socketserver", "spwd",
    "sqlite3", "ssl", "stat", "statistics", "string", "stringprep", "struct",
    "subprocess", "sunau", "symtable", "sys", "sysconfig", "syslog", "tabnanny",
    "tarfile", "telnetlib", "tempfile", "termios", "test", "textwrap", "threading",
    "time", "timeit", "tkinter", "token", "tokenize", "tomllib", "trace",
    "traceback", "tracemalloc", "tty", "turtle", "turtledemo", "types", "typing",
    "unicodedata", "unittest", "urllib", "uu", "uuid", "venv", "warnings",
    "wave", "weakref", "webbrowser", "winreg", "winsound", "wsgiref", "xdrlib",
    "xml", "xmlrpc", "zipapp", "zipfile", "zipimport", "zlib", "zoneinfo",
}

KNOWN_IMPORT_ALIASES: dict[str, str] = {
    "yaml": "pyyaml",
    "pil": "pillow",
    "cv2": "opencv-python",
    "dotenv": "python-dotenv",
    "dateutil": "python-dateutil",
    "bs4": "beautifulsoup4",
    "fitz": "pymupdf",
    "magic": "python-magic",
    "serial": "pyserial",
    "sklearn": "scikit-learn",
    "docx": "python-docx",
    "pptx": "python-pptx",
    "jwt": "pyjwt",
    "websocket": "websocket-client",
    "google": "protobuf",
    "attr": "attrs",
    "playwright": "playwright",
    "vulture": "vulture",
}


def get_stdlib_modules() -> set[str]:
    """Return the set of all standard library module names."""
    stdlib = set(FALLBACK_STDLIB)
    if hasattr(sys, "stdlib_module_names"):
        stdlib.update(sys.stdlib_module_names)
    return stdlib


def _iter_python_files(root: Path) -> list[Path]:
    if root.is_file():
        return [root] if root.suffix == ".py" and not root.is_symlink() else []
    if not root.is_dir():
        return []
    collected: list[Path] = []
    for cur_root, dirs, filenames in os.walk(root, followlinks=False):
        cur_path = Path(cur_root)
        dirs[:] = sorted(d for d in dirs if d not in IGNORED_DEP_DIRS and not (cur_path / d).is_symlink())
        for fname in sorted(filenames):
            if not fname.endswith(".py"):
                continue
            cand = cur_path / fname
            if not cand.is_symlink() and cand.is_file():
                collected.append(cand)
    return collected


def find_local_modules(project_root: Path) -> set[str]:
    """Find all local module and package names defined within the project root."""
    local_names: set[str] = set()
    root_resolved = project_root.resolve()
    try:
        for item in _iter_python_files(root_resolved):
            local_names.add(item.stem)
            for parent in item.parents:
                if parent == root_resolved or root_resolved in parent.parents:
                    local_names.add(parent.name)
    except (PermissionError, OSError):
        return local_names
    return local_names


def extract_imports_from_file(file_path: Path) -> set[str]:
    """Extract top-level imported package names from a Python source file."""
    try:
        if file_path.is_symlink() or not file_path.is_file():
            return set()
        if file_path.stat().st_size > MAX_PY_SOURCE_BYTES:
            return set()
        with open(file_path, "rb") as fh:
            if b"\x00" in fh.read(1024):
                return set()
        content = file_path.read_text(encoding="utf-8", errors="replace")
        tree = ast.parse(content, filename=str(file_path))
    except (SyntaxError, UnicodeDecodeError, OSError):
        return set()

    imported_pkgs: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported_pkgs.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            if node.level > 0:
                continue
            if node.module:
                imported_pkgs.add(node.module.split(".")[0])
    return imported_pkgs


def clean_package_name(raw_name: str) -> str:
    """Normalize a package requirement string to its canonical lowercased identifier."""
    no_comment = raw_name.split("#", 1)[0].strip()
    name = no_comment.split(";")[0].strip()
    name = re.split(r"[!=><~]", name)[0].strip()
    name = re.sub(r"\[.*?\]", "", name).strip()
    return name.lower().replace("-", "_")


def parse_requirements_file(req_file: Path) -> set[str]:
    """Parse dependencies from a requirements.txt file."""
    if not req_file.is_file():
        return set()

    declared: set[str] = set()
    try:
        raw_lines = req_file.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return declared
    for line in raw_lines:
        line = line.strip()
        if not line or line.startswith("#") or line.startswith("-"):
            continue
        cleaned = clean_package_name(line)
        if cleaned:
            declared.add(cleaned)
    return declared


def parse_pyproject_toml(pyproject_file: Path) -> set[str]:
    """Parse dependencies from a pyproject.toml file."""
    if not pyproject_file.is_file():
        return set()

    declared: set[str] = set()
    try:
        raw_text = pyproject_file.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return declared

    if tomllib is not None:
        try:
            parsed = tomllib.loads(raw_text)
            project_data = parsed.get("project", {})
            for raw_dep in project_data.get("dependencies", []):
                cleaned = clean_package_name(raw_dep)
                if cleaned:
                    declared.add(cleaned)
            for extra_list in project_data.get("optional-dependencies", {}).values():
                for raw_dep in extra_list:
                    cleaned = clean_package_name(raw_dep)
                    if cleaned:
                        declared.add(cleaned)
            poetry_deps = parsed.get("tool", {}).get("poetry", {}).get("dependencies", {})
            for pkg_name in poetry_deps:
                if pkg_name.lower() != "python":
                    cleaned = clean_package_name(pkg_name)
                    if cleaned:
                        declared.add(cleaned)
            return declared
        except (ValueError, TypeError, AttributeError) as parse_err:
            del parse_err

    in_deps_section = False
    for line in raw_text.splitlines():
        trimmed = line.strip()
        if trimmed.startswith("[") and trimmed.endswith("]"):
            section = trimmed.lower()
            in_deps_section = any(k in section for k in ("dependencies", "dev-dependencies", "optional-dependencies"))
            continue

        if in_deps_section and trimmed and not trimmed.startswith("#"):
            match = re.match(r'^["\']?([a-zA-Z0-9_\-\.]+)', trimmed)
            if match:
                pkg = match.group(1).lower().replace("-", "_")
                if pkg not in ("python", "dependencies"):
                    declared.add(pkg)

    return declared


def get_declared_dependencies(project_root: Path) -> set[str]:
    """Collect all declared dependencies from requirements.txt, pyproject.toml, etc."""
    declared: set[str] = set()
    for req_candidate in ["requirements.txt", "requirements-dev.txt"]:
        declared.update(parse_requirements_file(project_root / req_candidate))

    req_dir = project_root / "requirements"
    if req_dir.is_dir():
        for req_file in req_dir.glob("*.txt"):
            declared.update(parse_requirements_file(req_file))

    declared.update(parse_pyproject_toml(project_root / "pyproject.toml"))
    return declared


def get_installed_distributions() -> dict[str, str]:
    """Map installed distribution names to their canonicalized names."""
    try:
        mapping = importlib.metadata.packages_distributions()
        res: dict[str, str] = {}
        for imp_name, dist_names in mapping.items():
            if dist_names:
                res[imp_name.lower().replace("-", "_")] = dist_names[0].lower().replace("-", "_")
        return res
    except Exception:
        try:
            return {
                dist_pkg.metadata["Name"].lower().replace("-", "_"): dist_pkg.metadata["Name"].lower().replace("-", "_")
                for dist_pkg in importlib.metadata.distributions()
                if "Name" in dist_pkg.metadata
            }
        except Exception:
            return {}


def scan_dependencies(
    target_path: Path, project_root: Path | None = None
) -> dict[str, set[str]]:
    """Scan the codebase and return categorized dependency status."""
    root = (project_root or target_path).resolve()
    if root.is_file():
        root = root.parent

    stdlib = get_stdlib_modules()
    local_modules = find_local_modules(root)
    declared_deps = get_declared_dependencies(root)
    installed_map = get_installed_distributions()
    installed_dist_values = set(installed_map.values())

    py_files = _iter_python_files(target_path)
    imported_pkgs: set[str] = set()
    for pf in py_files:
        imported_pkgs.update(extract_imports_from_file(pf))

    third_party_imports = {
        pkg
        for pkg in imported_pkgs
        if pkg not in stdlib
        and pkg.lower() not in stdlib
        and pkg not in local_modules
        and pkg.lower() not in local_modules
    }

    hallucinated: set[str] = set()
    undeclared: set[str] = set()
    resolved_declared: set[str] = set()

    for pkg in third_party_imports:
        norm_pkg = pkg.lower().replace("-", "_")
        canonical_name = KNOWN_IMPORT_ALIASES.get(norm_pkg, norm_pkg)

        is_declared = (
            norm_pkg in declared_deps
            or canonical_name in declared_deps
            or pkg in declared_deps
        )

        is_installed = (
            norm_pkg in installed_map
            or canonical_name in installed_map
            or canonical_name in installed_dist_values
        )

        if not is_declared and not is_installed:
            hallucinated.add(pkg)
        elif not is_declared and is_installed:
            undeclared.add(pkg)
        else:
            resolved_declared.add(canonical_name)
            resolved_declared.add(norm_pkg)

    known_aliases = {KNOWN_IMPORT_ALIASES.get(pkg.lower().replace("-", "_"), pkg.lower().replace("-", "_")) for pkg in third_party_imports}
    unused_declared = {
        dep for dep in declared_deps
        if dep not in resolved_declared and dep not in known_aliases
    }

    return {
        "hallucinated": hallucinated,
        "undeclared": undeclared,
        "unused_declared": unused_declared,
        "third_party": third_party_imports,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Hallucinated Dependency Scanner (Identifies fake/missing AI package imports)"
    )
    parser.add_argument(
        "target",
        nargs="?",
        default=".",
        help="Target file or directory to scan (default: current directory)",
    )
    parser.add_argument(
        "--project-root",
        default=None,
        help="Project root directory containing requirements.txt or pyproject.toml",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Fail (exit 1) on both hallucinated and undeclared dependencies",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Output results in JSON format",
    )

    args = parser.parse_args()
    target_path = Path(args.target).resolve()
    project_root = Path(args.project_root).resolve() if args.project_root else target_path

    if not target_path.exists():
        sys.stderr.write(f"Error: Target path does not exist: {target_path}\n")
        return 1

    results = scan_dependencies(target_path, project_root=project_root)

    if args.json:
        serializable = {k: sorted(list(v)) for k, v in results.items()}
        sys.stdout.write(json.dumps(serializable, indent=2) + "\n")
        if results["hallucinated"] or (args.strict and results["undeclared"]):
            return 1
        return 0

    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except OSError as reconf_err:
            _ = reconf_err

    sys.stdout.write(f"Scanning dependencies in: {target_path}\n\n")
    has_issues = False

    if results["hallucinated"]:
        has_issues = True
        sys.stdout.write("[!] HALLUCINATED / NON-EXISTENT PACKAGES (High Risk):\n")
        sys.stdout.write("   These imports are neither declared in requirements/pyproject nor installed in your environment.\n")
        for pkg in sorted(results["hallucinated"]):
            sys.stdout.write(f"   [!] {pkg}\n")
        sys.stdout.write("\n")

    if results["undeclared"]:
        if args.strict:
            has_issues = True
        sys.stdout.write("[WARN] UNDECLARED DEPENDENCIES (Missing from requirements.txt / pyproject.toml):\n")
        sys.stdout.write("   These packages are installed locally, but missing from project dependency files.\n")
        for pkg in sorted(results["undeclared"]):
            sys.stdout.write(f"   [-] {pkg}\n")
        sys.stdout.write("\n")

    if results["unused_declared"]:
        sys.stdout.write("[INFO] UNUSED DECLARED DEPENDENCIES:\n")
        sys.stdout.write("   These packages are declared in requirements/pyproject but never imported in code.\n")
        for pkg in sorted(results["unused_declared"]):
            sys.stdout.write(f"   [?] {pkg}\n")
        sys.stdout.write("\n")

    if not results["hallucinated"] and not results["undeclared"]:
        sys.stdout.write("[OK] Clean: All third-party imports are legitimately installed and declared.\n")

    return 1 if has_issues else 0


if __name__ == "__main__":
    sys.exit(main())
