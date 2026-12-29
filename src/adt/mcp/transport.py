"""Stdio JSON-RPC transport and subprocess invocation helpers for the MCP server."""

from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Callable

from adt.paths import get_package_root, is_repo_checkout

IS_WINDOWS = platform.system() == "Windows"
BASE_CMD: list[str] = (
    ["uv", "run", "--no-project", "python"]
    if is_repo_checkout() and shutil.which("uv")
    else [sys.executable or ("python" if IS_WINDOWS else "python3")]
)
MAX_TOOL_OUTPUT_CHARS = 100_000

CommandRunner = Callable[[list[str], Path | None, int], str]


def _is_mocked_io() -> bool:
    return (
        "Mock" in type(sys.stdin.readline).__name__
        or "Mock" in type(sys.stdout.write).__name__
        or not hasattr(sys.stdin, "buffer")
        or not hasattr(sys.stdout, "buffer")
    )


def send_response(response: dict, use_ndjson: bool = False) -> None:
    """Write a JSON-RPC response framed as NDJSON or Content-Length."""
    body = json.dumps(response, ensure_ascii=False)
    if _is_mocked_io():
        if use_ndjson:
            sys.stdout.write(body + "\n")
        else:
            sys.stdout.write(f"Content-Length: {len(body.encode('utf-8'))}\r\n\r\n{body}")
        sys.stdout.flush()
        return
    body_bytes = body.encode("utf-8")
    if use_ndjson:
        sys.stdout.buffer.write(body_bytes + b"\n")
    else:
        header = f"Content-Length: {len(body_bytes)}\r\n\r\n".encode("ascii")
        sys.stdout.buffer.write(header + body_bytes)
    sys.stdout.buffer.flush()


def truncate_output(output: str) -> str:
    """Bound MCP tool output payload length to keep client context clean."""
    if len(output) <= MAX_TOOL_OUTPUT_CHARS:
        return output
    head = output[:50_000]
    tail = output[-45_000:]
    omitted = len(output) - len(head) - len(tail)
    return f"{head}\n\n... [truncated {omitted} chars] ...\n\n{tail}"


def read_exact_bytes(stream: object, length: int) -> bytes:
    """Read `length` bytes from a binary stream until EOF."""
    chunks: list[bytes] = []
    remaining = length
    read_fn = getattr(stream, "read")
    while remaining > 0:
        chunk = read_fn(remaining)
        if not chunk:
            break
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def build_module_cmd(module_path: str, base_cmd: list[str] | None = None) -> list[str]:
    """Construct command argv to execute an `adt.*` module reliably in checkouts and wheels."""
    prefix = BASE_CMD if base_cmd is None else base_cmd
    return [*prefix, "-m", module_path]


def run_command_tool(cmd: list[str], cwd: Path | None = None, timeout: int = 120) -> str:
    """Run an internal tool subprocess safely and capture bounded output."""
    repo_root = get_package_root()
    work_dir = cwd or (repo_root if is_repo_checkout() else Path.cwd())
    if cwd is not None and not Path(cwd).is_dir():
        return f"Error executing tool: Working directory does not exist: {cwd}"
    sub_env: dict[str, str] | None = None
    if is_repo_checkout():
        src_dir = str((repo_root / "src").resolve())
        sub_env = os.environ.copy()
        existing_pp = sub_env.get("PYTHONPATH", "")
        if src_dir not in existing_pp.split(os.pathsep):
            sub_env["PYTHONPATH"] = f"{src_dir}{os.pathsep}{existing_pp}" if existing_pp else src_dir
    try:
        res = subprocess.run(
            cmd,
            cwd=str(work_dir),
            env=sub_env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        output = res.stdout
        if res.stderr:
            output += ("\n" if output else "") + res.stderr
        return truncate_output(output or "Executed successfully with no output.")
    except subprocess.TimeoutExpired:
        return f"Error executing tool: Command timed out after {timeout}s."
    except Exception as exc:  # noqa: 9
        return f"Error executing tool: {exc}"


def resolve_cwd(arguments: dict, target_key: str = "target") -> Path | None:
    """Resolve effective working directory from explicit `cwd` or `target` path."""
    if not isinstance(arguments, dict):
        return None
    raw_cwd = arguments.get("cwd")
    if isinstance(raw_cwd, str) and raw_cwd.strip():
        return Path(raw_cwd).expanduser().resolve()
    target = arguments.get(target_key)
    if isinstance(target, str) and target.strip() and "://" not in target:
        tp = Path(target)
        if tp.is_dir():
            return tp.resolve()
        if tp.is_file():
            return tp.parent.resolve()
    return None
