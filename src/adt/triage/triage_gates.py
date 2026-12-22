"""Repository verification gate detection and execution."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from adt.paths import get_linter_script, get_package_dir, module_argv

from adt.triage.triage_models import ANSI_RE

def _detect_repo_types(root: Path) -> list[str]:
    types: list[str] = []
    skip_dirs = {".git", ".venv", "venv", "node_modules", ".triage", "__pycache__"}
    is_python = any((root / name).is_file() for name in ("pyproject.toml", "setup.py", "requirements.txt"))
    if not is_python:
        for child in root.iterdir():
            if child.is_file() and child.suffix == ".py":
                is_python = True
                break
            if child.is_dir() and child.name not in skip_dirs:
                for grandchild in child.iterdir():
                    if grandchild.is_file() and grandchild.suffix == ".py":
                        is_python = True
                        break
                if is_python:
                    break
    if is_python:
        types.append("python")
    if (root / "package.json").is_file():
        types.append("node")
    if (root / "Cargo.toml").is_file():
        types.append("rust")
    return types


def _target_python(root: Path) -> str:
    for rel in (
        Path(".venv/Scripts/python.exe"),
        Path(".venv/bin/python"),
        Path("venv/Scripts/python.exe"),
        Path("venv/bin/python"),
    ):
        cand = root / rel
        if cand.is_file():
            return str(cand)
    return sys.executable


def _read_text_safe(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return ""


def _read_package_json(root: Path) -> dict[str, Any]:
    pkg = root / "package.json"
    if not pkg.is_file():
        return {}
    try:
        data = json.loads(pkg.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return {}


def detect_gates(root: Path, config: dict[str, Any]) -> list[dict[str, Any]]:
    """Detect objective verification gates and merge `.triage/gates.json` overrides."""
    root_path = Path(root)
    repo_types = _detect_repo_types(root_path)
    tpy = _target_python(root_path)
    spy = sys.executable
    pyproject_text = _read_text_safe(root_path / "pyproject.toml")
    pkg_json = _read_package_json(root_path)
    pkg_scripts = pkg_json.get("scripts", {}) if isinstance(pkg_json.get("scripts"), dict) else {}

    # 1. tests
    tests_cmd: list[str] | None = None
    tests_reason = "no test suite found"
    test_folder = "tests" if (root_path / "tests").is_dir() else ("test" if (root_path / "test").is_dir() else "")
    if "python" in repo_types and test_folder:
        if (root_path / "pytest.ini").is_file() or (root_path / "conftest.py").is_file() or "[tool.pytest" in pyproject_text:
            tests_cmd = [tpy, "-m", "pytest", "-q"]
        else:
            tests_cmd = [tpy, "-m", "unittest", "discover", "-s", test_folder, "-t", "."]
        tests_reason = ""
    elif "node" in repo_types and "test" in pkg_scripts and shutil.which("npm"):
        tests_cmd = ["npm", "test", "--silent"]
        tests_reason = ""
    elif "rust" in repo_types and shutil.which("cargo"):
        tests_cmd = ["cargo", "test", "--quiet"]
        tests_reason = ""

    # 2. lint
    lint_report = root_path / ".triage" / "tmp" / "lint_report.txt"
    lint_cmd = [spy, str(get_linter_script()), ".", "--level", "strict", "--full", "--report", str(lint_report)]

    # 3. typecheck
    tc_cmd: list[str] | None = None
    tc_reason = "no type checker configured"
    if (root_path / "mypy.ini").is_file() or "[tool.mypy]" in pyproject_text:
        tc_cmd = [tpy, "-m", "mypy", "."]
        tc_reason = ""
    elif (root_path / "pyrightconfig.json").is_file() and shutil.which("pyright"):
        tc_cmd = ["pyright"]
        tc_reason = ""
    elif (root_path / "tsconfig.json").is_file() and shutil.which("npx"):
        tc_cmd = ["npx", "--no-install", "tsc", "--noEmit"]
        tc_reason = ""

    # 4. doctor
    doc_cmd: list[str] | None = [spy, "-m", "adt.cli.doctor"]
    doc_reason = ""

    # 5. secrets
    secrets_cmd = [spy, "-m", "adt.tools.secret_sanitizer", "."]

    # 6. deps
    if "python" in repo_types:
        deps_cmd: list[str] | None = [spy, "-m", "adt.tools.check_dependencies", ".", "--strict"]
        deps_reason = ""
    else:
        deps_cmd = None
        deps_reason = "no offline dependency scanner for this repo type"

    # 7. build
    build_cmd: list[str] | None = None
    build_reason = "no build step found"
    if "python" in repo_types and "[build-system]" in pyproject_text and shutil.which("uv"):
        build_cmd = ["uv", "build", "--wheel", "--out-dir", str(root_path / ".triage" / "tmp" / "build")]
        build_reason = ""
    elif "node" in repo_types and "build" in pkg_scripts and shutil.which("npm"):
        build_cmd = ["npm", "run", "build", "--silent"]
        build_reason = ""
    elif "rust" in repo_types and shutil.which("cargo"):
        build_cmd = ["cargo", "build", "--quiet"]
        build_reason = ""

    specs: list[dict[str, Any]] = [
        {"name": "tests", "cmd": tests_cmd, "timeout": 900, "reason": tests_reason, "category": "correctness", "severity": "P1"},
        {"name": "lint", "cmd": lint_cmd, "timeout": 600, "reason": "", "category": "maintainability", "severity": "P2"},
        {"name": "typecheck", "cmd": tc_cmd, "timeout": 600, "reason": tc_reason, "category": "correctness", "severity": "P2"},
        {"name": "doctor", "cmd": doc_cmd, "timeout": 300, "reason": doc_reason, "category": "reliability-ux", "severity": "P2"},
        {"name": "secrets", "cmd": secrets_cmd, "timeout": 600, "reason": "", "category": "security", "severity": "P1"},
        {"name": "deps", "cmd": deps_cmd, "timeout": 300, "reason": deps_reason, "category": "correctness", "severity": "P1"},
        {"name": "build", "cmd": build_cmd, "timeout": 900, "reason": build_reason, "category": "correctness", "severity": "P1"},
    ]

    overrides = config.get("gates", {}) if isinstance(config.get("gates"), dict) else {}
    by_name = {s["name"]: s for s in specs}
    for name, ov in overrides.items():
        if not isinstance(ov, dict):
            continue
        if name in by_name:
            target = by_name[name]
        else:
            if "cmd" not in ov:
                continue
            target = {
                "name": str(name),
                "cmd": None,
                "timeout": 600,
                "reason": "",
                "category": "correctness",
                "severity": "P1",
            }
            specs.append(target)
            by_name[name] = target
        if "skip" in ov:
            target["cmd"] = None
            target["reason"] = str(ov["skip"])
        elif "cmd" in ov and isinstance(ov["cmd"], list):
            target["cmd"] = [str(part) for part in ov["cmd"]]
            target["reason"] = ""
        if "timeout" in ov:
            target["timeout"] = int(ov["timeout"])
    return specs


def _shorten_cmd(cmd: list[str], root: Path) -> str:
    scripts_dir = str(get_package_dir())
    scripts_name = "adt"
    root_str = str(root)
    root_name = root.name
    short: list[str] = []
    for idx, part in enumerate(cmd):
        if idx == 0 and (part == sys.executable or Path(part).name.lower().startswith("python")):
            short.append(Path(part).name)
        elif part == scripts_dir or part.startswith(scripts_dir + os.sep) or part.startswith(scripts_dir + "/"):
            short.append(scripts_name + part[len(scripts_dir) :])
        elif part == root_str or part.startswith(root_str + os.sep) or part.startswith(root_str + "/"):
            short.append(root_name + part[len(root_str) :])
        else:
            short.append(part)
    return " ".join(short)


def _format_tail(raw_text: str) -> str:
    cleaned = ANSI_RE.sub("", raw_text)
    lines = [ln for ln in cleaned.splitlines() if ln.strip()]
    tail = "\n".join(lines[-15:])
    if len(tail) > 1500:
        tail = tail[-1500:]
    return tail


def run_gate(spec: dict[str, Any], root: Path, timeout: int | None) -> dict[str, Any]:
    """Execute one gate specification and return a structured result dict without raising."""
    name = str(spec.get("name", ""))
    cmd = spec.get("cmd")
    if not cmd:
        return {
            "name": name,
            "status": "skipped",
            "exit_code": None,
            "seconds": 0.0,
            "cmd": "",
            "tail": "",
            "reason": str(spec.get("reason") or "skipped"),
        }

    cmd_list = [str(part) for part in cmd]
    cmd_display = _shorten_cmd(cmd_list, root)
    eff_timeout = timeout if timeout is not None else int(spec.get("timeout", 600))
    if name in ("lint", "build"):
        try:
            tmp_dir = root / ".triage" / "tmp"
            tmp_dir.mkdir(parents=True, exist_ok=True)
            gi = root / ".triage" / ".gitignore"
            if not gi.exists():
                gi.write_text("tmp/\n", encoding="utf-8", newline="\n")
        except OSError as exc:
            sys.stderr.write(f"warning: could not initialize .triage/tmp: {exc}\n")

    started = time.monotonic()
    gate_env: dict[str, str] | None = None
    if cmd_list and cmd_list[0] == sys.executable:
        src_root = str(get_package_dir().parent)
        gate_env = os.environ.copy()
        existing_pp = gate_env.get("PYTHONPATH", "")
        if src_root not in existing_pp.split(os.pathsep):
            gate_env["PYTHONPATH"] = f"{src_root}{os.pathsep}{existing_pp}" if existing_pp else src_root
    try:
        proc = subprocess.run(
            cmd_list,
            cwd=str(root),
            env=gate_env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=eff_timeout,
        )
        elapsed = round(time.monotonic() - started, 2)
        out_bytes = (proc.stdout or b"") + (b"\n" if proc.stdout and proc.stderr else b"") + (proc.stderr or b"")
        decoded = out_bytes.decode("utf-8", errors="replace")
        status = "pass" if proc.returncode == 0 else "fail"
        return {
            "name": name,
            "status": status,
            "exit_code": proc.returncode,
            "seconds": elapsed,
            "cmd": cmd_display,
            "tail": _format_tail(decoded),
            "reason": "",
        }
    except subprocess.TimeoutExpired as exc:
        elapsed = round(time.monotonic() - started, 2)
        out_b = exc.stdout if isinstance(exc.stdout, bytes) else (exc.stdout or "").encode("utf-8", errors="replace")
        err_b = exc.stderr if isinstance(exc.stderr, bytes) else (exc.stderr or "").encode("utf-8", errors="replace")
        decoded = (out_b + b"\n" + err_b).decode("utf-8", errors="replace")
        return {
            "name": name,
            "status": "timeout",
            "exit_code": None,
            "seconds": elapsed,
            "cmd": cmd_display,
            "tail": _format_tail(decoded),
            "reason": f"timed out after {eff_timeout} s",
        }
    except (FileNotFoundError, PermissionError, OSError) as exc:
        elapsed = round(time.monotonic() - started, 2)
        return {
            "name": name,
            "status": "error",
            "exit_code": None,
            "seconds": elapsed,
            "cmd": cmd_display,
            "tail": "",
            "reason": str(exc),
        }


