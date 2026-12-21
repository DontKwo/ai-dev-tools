"""Standard Model Context Protocol (MCP) server for AI-Dev-Tools (`adt.mcp`)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from adt import __version__
from adt.mcp.catalog import MCP_PROFILE_TOOLS, TOOLS, get_tools_for_profile
from adt.mcp.handlers import TOOL_HANDLERS, error_text
from adt.mcp.transport import _is_mocked_io, read_exact_bytes, resolve_cwd, run_command_tool, send_response


def _normalize_relative_target(arguments: dict) -> dict:
    if arguments.get("cwd"):
        return arguments
    raw_t = arguments.get("target")
    if isinstance(raw_t, str) and raw_t.strip() and raw_t.strip() != "." and "://" not in raw_t:
        tp = Path(raw_t)
        if not tp.is_absolute():
            updated = dict(arguments)
            updated["target"] = str((Path.cwd() / tp).resolve())
            return updated
    return arguments


def handle_tool_call(name: str, arguments: dict) -> list[dict]:
    """Validate MCP arguments and invoke the named tool handler."""
    if not isinstance(arguments, dict):
        return error_text("Tool arguments must be a JSON object.")
    raw_cwd = arguments.get("cwd")
    if raw_cwd is not None:
        if not isinstance(raw_cwd, str) or not raw_cwd.strip():
            return error_text("Parameter 'cwd' must be a non-empty directory path.")
        cwd_path = Path(raw_cwd).expanduser().resolve()
        if not cwd_path.is_dir():
            return error_text(f"Working directory does not exist: {raw_cwd}")

    effective_cwd = resolve_cwd(arguments)
    norm_args = _normalize_relative_target(arguments)
    handler = TOOL_HANDLERS.get(name)
    if handler is None:
        return [{"type": "text", "text": f"Error: Unknown tool '{name}'"}]

    def _bound_runner(cmd: list[str], cwd: Path | None = None, timeout: int = 120) -> str:
        # Delegate through server.run_command_tool so tests patching adt.mcp.server intercept cleanly.
        try:
            return run_command_tool(cmd, cwd=cwd, timeout=timeout)
        except TypeError:
            return run_command_tool(cmd, cwd=cwd)

    try:
        return handler(norm_args, effective_cwd, _bound_runner)
    except (OSError, ValueError, RuntimeError, TypeError) as exc:
        return error_text(f"Tool '{name}' failed: {exc}")


def _dispatch_message(msg: object, use_ndjson: bool, tools_list: list[dict] | None = None) -> None:
    active_tools = TOOLS if tools_list is None else tools_list
    if not isinstance(msg, dict):
        send_response(
            {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid Request: expected JSON object."}},
            use_ndjson=use_ndjson,
        )
        return

    method = msg.get("method")
    msg_id = msg.get("id")

    if method == "initialize":
        send_response(
            {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "ai-dev-tools-mcp", "version": __version__},
                },
            },
            use_ndjson=use_ndjson,
        )
    elif method == "notifications/initialized":
        pass
    elif method == "tools/list":
        send_response({"jsonrpc": "2.0", "id": msg_id, "result": {"tools": active_tools}}, use_ndjson=use_ndjson)
    elif method == "tools/call":
        params = msg.get("params")
        if not isinstance(params, dict):
            send_response(
                {"jsonrpc": "2.0", "id": msg_id, "error": {"code": -32602, "message": "Invalid params: expected object."}},
                use_ndjson=use_ndjson,
            )
            return
        name = params.get("name")
        arguments = {} if params.get("arguments") is None else params.get("arguments")
        if not isinstance(name, str) or not name:
            send_response(
                {"jsonrpc": "2.0", "id": msg_id, "error": {"code": -32602, "message": "Invalid params: 'name' must be a non-empty string."}},
                use_ndjson=use_ndjson,
            )
            return
        if not isinstance(arguments, dict):
            result_blocks = error_text("Invalid params: 'arguments' must be a JSON object.")
            is_err = True
        else:
            result_blocks = handle_tool_call(name, arguments)
            first_text = result_blocks[0].get("text", "") if result_blocks else ""
            is_err = (name not in TOOL_HANDLERS) or first_text.startswith("Error:") or first_text.startswith("Error executing tool:")
        payload: dict = {"content": result_blocks}
        if is_err:
            payload["isError"] = True
        send_response({"jsonrpc": "2.0", "id": msg_id, "result": payload}, use_ndjson=use_ndjson)
    elif msg_id is not None:
        send_response(
            {"jsonrpc": "2.0", "id": msg_id, "error": {"code": -32601, "message": f"Method not found: {method}"}},
            use_ndjson=use_ndjson,
        )


def _serve_mocked_stdio(active_tools: list[dict]) -> None:
    while True:
        line = sys.stdin.readline()
        if not line:
            break
        if line.lower().startswith("content-length:"):
            length = int(line.split(":")[1].strip())
            while True:
                blank = sys.stdin.readline()
                if blank in ("\r\n", "\n", ""):
                    break
            raw_body = sys.stdin.read(length)
            _dispatch_message(json.loads(raw_body), use_ndjson=False, tools_list=active_tools)
        else:
            line_str = line.strip()
            if not line_str:
                continue
            try:
                msg = json.loads(line_str)
            except json.JSONDecodeError:
                continue
            _dispatch_message(msg, use_ndjson=True, tools_list=active_tools)


def _serve_binary_stdio(active_tools: list[dict]) -> None:
    stdin_buf = sys.stdin.buffer
    while True:
        raw_line = stdin_buf.readline()
        if not raw_line:
            break
        if raw_line.lower().startswith(b"content-length:"):
            try:
                length = int(raw_line.split(b":", 1)[1].strip())
            except ValueError:
                send_response(
                    {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Invalid Content-Length header"}},
                    use_ndjson=False,
                )
                continue
            while True:
                hdr = stdin_buf.readline()
                if hdr in (b"\r\n", b"\n", b""):
                    break
            raw_body = read_exact_bytes(stdin_buf, length)
            if len(raw_body) < length:
                break
            try:
                msg = json.loads(raw_body.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                send_response(
                    {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": f"Parse error: {exc}"}},
                    use_ndjson=False,
                )
                continue
            _dispatch_message(msg, use_ndjson=False, tools_list=active_tools)
        else:
            line_str = raw_line.decode("utf-8", errors="replace").strip()
            if not line_str:
                continue
            try:
                msg = json.loads(line_str)
            except json.JSONDecodeError as exc:
                send_response(
                    {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": f"Parse error: {exc}"}},
                    use_ndjson=True,
                )
                continue
            _dispatch_message(msg, use_ndjson=True, tools_list=active_tools)


def main(argv: list[str] | None = None) -> int:
    """Start stdio MCP server with optional profile filtering."""
    parser = argparse.ArgumentParser(description="ai-dev-tools MCP Server")
    parser.add_argument(
        "--profile",
        choices=("all", "core", "context"),
        default="all",
        help="Tool profile to expose in tools/list (default: all)",
    )
    args, _unknown = parser.parse_known_args(sys.argv[1:] if argv is None else argv)
    active_tools = get_tools_for_profile(args.profile)

    if _is_mocked_io():
        _serve_mocked_stdio(active_tools)
    else:
        _serve_binary_stdio(active_tools)
    return 0


__all__ = [
    "MCP_PROFILE_TOOLS",
    "TOOLS",
    "TOOL_HANDLERS",
    "get_tools_for_profile",
    "handle_tool_call",
    "main",
    "resolve_cwd",
    "run_command_tool",
    "send_response",
]


if __name__ == "__main__":
    raise SystemExit(main())
