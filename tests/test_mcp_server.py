import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

# Ensure we can import from mcp
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from adt.mcp.server import (
    MCP_PROFILE_TOOLS,
    TOOL_HANDLERS,
    TOOLS,
    get_tools_for_profile,
    handle_tool_call,
    main,
    resolve_cwd,
    run_command_tool,
)


class TestMCPServer(unittest.TestCase):

    def test_run_command_tool_success(self) -> None:
        """Test successful command execution."""
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = MagicMock(stdout="success", stderr="")
            res = run_command_tool(["echo", "test"])
            self.assertEqual(res, "success")

    @unittest.skipUnless(sys.platform == "win32", "Windows console allocation")
    def test_mcp_command_does_not_allocate_a_console(self) -> None:
        probe = "__import__('ctypes').windll.kernel32.GetConsoleWindow()"
        child_script = f"print(bool({probe}))"
        script = (
            f"import sys; sys.path.insert(0, {str(Path(__file__).resolve().parents[1] / 'src')!r}); "
            "from adt.mcp.transport import run_command_tool; "
            f"assert not ({probe}), 'MCP parent has a console'; "
            f"print(run_command_tool([sys._base_executable, '-c', {child_script!r}]).strip())"
        )
        result = subprocess.run(
            [sys._base_executable, "-c", script], creationflags=subprocess.DETACHED_PROCESS,
            check=False, capture_output=True, text=True, timeout=15,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "False")

    def test_run_command_tool_exception(self) -> None:
        """Test command execution error handling."""
        with patch("subprocess.run") as mock_run:
            mock_run.side_effect = Exception("boom")
            res = run_command_tool(["echo", "test"])
            self.assertEqual(res, "Error executing tool: boom")

    def test_resolve_cwd_with_cwd(self) -> None:
        """Test resolving explicit cwd."""
        args = {"cwd": "."}
        res = resolve_cwd(args)
        self.assertIsNotNone(res)
        if res is not None:
            self.assertEqual(res, Path(".").resolve())

    def test_resolve_cwd_with_target(self) -> None:
        """Test resolving target fallback."""
        args = {"target": "."}
        res = resolve_cwd(args)
        self.assertIsNotNone(res)
        if res is not None:
            self.assertEqual(res, Path(".").resolve())

    def test_handle_tool_call_invalid(self) -> None:
        """Test invalid tool name."""
        res = handle_tool_call("bad_tool", {})
        self.assertEqual(len(res), 1)
        self.assertIn("Unknown tool", res[0].get("text", ""))

    @patch("adt.mcp.server.run_command_tool")
    def test_handle_tool_call_valid(self, mock_run: MagicMock) -> None:
        """Test valid tool dispatch."""
        mock_run.return_value = "lint ok"
        res = handle_tool_call("run_linter", {"target": "."})
        self.assertEqual(len(res), 1)
        self.assertIn("lint ok", res[0].get("text", ""))

    def test_tools_list_count(self) -> None:
        """Verify all 45 tools are defined."""
        self.assertEqual(len(TOOLS), 45)
        for tool_def in TOOLS:
            self.assertIn("name", tool_def)
            self.assertIn("description", tool_def)
            self.assertIn("inputSchema", tool_def)

    def _simulate_request(self, payload: dict) -> str:
        """Helper to simulate JSON-RPC request and capture stdout."""
        body = json.dumps(payload)
        length = len(body.encode("utf-8"))
        inputs = [
            f"Content-Length: {length}\r\n",
            "\r\n",
        ]

        def fake_readline() -> str:
            return inputs.pop(0) if inputs else ""

        def fake_read(n: int) -> str:
            return body

        captured_stdout: list[str] = []
        def fake_write(data: str) -> None:
            captured_stdout.append(data)

        def fake_flush() -> None:
            """Fake flush for mock."""
            return None

        with patch("sys.stdin.readline", side_effect=fake_readline), \
             patch("sys.stdin.read", side_effect=fake_read), \
             patch("sys.stdout.write", side_effect=fake_write), \
             patch("sys.stdout.flush", side_effect=fake_flush):
            # We catch exceptions for tests that intentionally throw them like invalid JSON with content length
            try:
                main()
            except Exception:
                captured_stdout.append("Exception caught")

        return "".join(captured_stdout)

    def test_main_initialize(self) -> None:
        """Test initialize protocol message."""
        payload = {"jsonrpc": "2.0", "id": 1, "method": "initialize"}
        out = self._simulate_request(payload)
        self.assertIn("protocolVersion", out)
        self.assertIn("ai-dev-tools-mcp", out)

    def test_main_ping_method_not_found(self) -> None:
        """Test missing method returns error."""
        payload = {"jsonrpc": "2.0", "id": 2, "method": "ping"}
        out = self._simulate_request(payload)
        self.assertIn("-32601", out)
        self.assertIn("Method not found", out)

    def test_main_tools_list(self) -> None:
        """Test tools/list method."""
        payload = {"jsonrpc": "2.0", "id": 3, "method": "tools/list"}
        out = self._simulate_request(payload)
        self.assertIn("run_linter", out)

    @patch("adt.mcp.server.handle_tool_call")
    def test_main_tools_call(self, mock_handle: MagicMock) -> None:
        """Test tools/call method."""
        mock_handle.return_value = [{"type": "text", "text": "ok"}]
        payload = {
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {"name": "run_linter", "arguments": {}}
        }
        out = self._simulate_request(payload)
        self.assertIn("ok", out)
        mock_handle.assert_called_once()

    def test_main_internal_execution_error(self) -> None:
        """Test handling of internal execution error (e.g. unknown tool)."""
        payload = {
            "jsonrpc": "2.0",
            "id": 42,
            "method": "tools/call",
            "params": {"name": "does_not_exist", "arguments": {}}
        }
        out = self._simulate_request(payload)
        self.assertIn("Error: Unknown tool", out)
        self.assertIn("does_not_exist", out)

    def test_invalid_json_silent_continue(self) -> None:
        """Test handling of invalid JSON input silently ignores it."""
        inputs = ["invalid json string\n"]

        def fake_readline() -> str:
            return inputs.pop(0) if inputs else ""

        with patch("sys.stdin.readline", side_effect=fake_readline), \
             patch("sys.stdout.write") as mock_write:
            main()
            mock_write.assert_not_called()

    def test_invalid_json_with_content_length(self) -> None:
        """Test JSON decoding exception ignores gracefully."""
        inputs = ["Content-Length: 10\r\n", "\r\n"]

        def fake_readline() -> str:
            return inputs.pop(0) if inputs else ""

        def fake_read(n: int) -> str:
            return "bad json {"

        with patch("sys.stdin.readline", side_effect=fake_readline), \
             patch("sys.stdin.read", side_effect=fake_read):
            # The JSON decode error crashes the loop gracefully, ending execution without writing response
            with self.assertRaises(Exception):
                main()


    def test_ui_tools_registered(self) -> None:
        tool_names = {t["name"] for t in TOOLS}
        self.assertIn("ui_lint", tool_names)
        self.assertIn("ui_evidence_summary", tool_names)

    @patch("adt.mcp.server.run_command_tool")
    def test_handle_ui_lint(self, mock_run: MagicMock) -> None:
        mock_run.return_value = "UI audit passed"
        res = handle_tool_call("ui_lint", {"target": "."})
        self.assertEqual(res, [{"type": "text", "text": "UI audit passed"}])

    @patch("adt.mcp.server.run_command_tool")
    def test_handle_ui_evidence_summary(self, mock_run: MagicMock) -> None:
        mock_run.return_value = "Evidence summary"
        res = handle_tool_call("ui_evidence_summary", {"target": "."})
        self.assertEqual(res, [{"type": "text", "text": "Evidence summary"}])

    def test_manage_skills_registered(self) -> None:
        tool_names = {t["name"] for t in TOOLS}
        self.assertIn("manage_skills", tool_names)

    @patch("adt.mcp.server.run_command_tool")
    def test_handle_manage_skills(self, mock_run: MagicMock) -> None:
        mock_run.return_value = "Skills status OK"
        res = handle_tool_call("manage_skills", {"action": "status"})
        self.assertEqual(res, [{"type": "text", "text": "Skills status OK"}])

    @patch("adt.mcp.server.run_command_tool")
    def test_handle_check_links(self, mock_run: MagicMock) -> None:
        mock_run.return_value = "[OK] Link Checker: All links valid."
        res = handle_tool_call("check_links", {"target": ".", "check_external": True})
        self.assertEqual(res, [{"type": "text", "text": "[OK] Link Checker: All links valid."}])
        mock_run.assert_called_once()
        cmd_arg = mock_run.call_args[0][0]
        self.assertIn("--check-external", cmd_arg)

    @patch("adt.mcp.server.run_command_tool")
    def test_token_reduction_mcp_handlers(self, mock_run: MagicMock) -> None:
        mock_run.return_value = "ok"
        r1 = handle_tool_call("compress_command_output", {"command": "pytest", "raw_output": "1 passed in 0.1s\n"})
        self.assertIn("RTK-Filter", r1[0]["text"])
        handle_tool_call("ctx_execute", {"command_args": ["echo", "hi"]})
        handle_tool_call("ctx_execute", {"language": "python", "code": "print('code-mode')"})
        handle_tool_call("ctx_search_index", {"query": "linter"})
        handle_tool_call("ctx_session_summary", {"action": "summary"})
        handle_tool_call("analyze_blast_radius", {"target": "scripts/cli.py"})
        self.assertEqual(mock_run.call_count, 5)

    @patch("adt.mcp.server.run_command_tool")
    def test_extended_tool_handlers(self, mock_run: MagicMock) -> None:
        mock_run.return_value = "ok"
        handle_tool_call("extract_web_content", {"target": "https://example.com"})
        handle_tool_call("generate_diagram", {"type": "flow", "title": "Test"})
        handle_tool_call("humanize_text", {"target": "doc.md", "fix": True})
        handle_tool_call("lookup_ui_ux_design", {"query": "dark mode", "category": "colors"})
        handle_tool_call("manage_memory", {"action": "record", "topic": "style", "note": "terse"})
        handle_tool_call("run_deep_dive_survey", {"target": ".", "topic": "audit", "scaffold": True})
        handle_tool_call("continue_work", {"target": ".", "plan": "Finish task", "json": True})
        handle_tool_call("generate_3d_model", {"action": "doctor"})
        handle_tool_call("generate_3d_model", {"action": "html_viewer", "model_path": "part.glb", "title": "Part"})
        handle_tool_call("run_linter", {"target": ".", "level": "strict", "full_scan": True, "diff_only": False})
        self.assertEqual(mock_run.call_count, 10)
        last_cmd = mock_run.call_args[0][0]
        self.assertIn("--level", last_cmd)
        self.assertIn("--full", last_cmd)

    def test_tool_handlers_parity_with_tools(self) -> None:
        tool_names = {t["name"] for t in TOOLS}
        handler_names = set(TOOL_HANDLERS.keys())
        self.assertEqual(tool_names, handler_names)

    def test_run_command_tool_timeout_and_new_params(self) -> None:
        with patch("subprocess.run", side_effect=subprocess.TimeoutExpired(cmd="git", timeout=3)):
            res = run_command_tool(["git", "status"], timeout=3)
            self.assertIn("timed out after 3s", res)

        with patch("adt.mcp.server.run_command_tool", return_value="None. Lint clean.") as mock_run:
            out = handle_tool_call("run_linter", {"level": "safe"})
            self.assertIn("None. Lint clean.", out[0]["text"])
            cmd = mock_run.call_args[0][0]
            self.assertIn("--level", cmd)
            self.assertIn("safe", cmd)

        with patch("adt.mcp.server.run_command_tool", return_value="None. Lint clean.") as mock_run:
            handle_tool_call("run_linter", {"profile": "standard"})
            cmd = mock_run.call_args[0][0]
            self.assertIn("--skip", cmd)

        with patch("adt.mcp.server.run_command_tool", return_value="hit") as mock_run:
            handle_tool_call("search_codebase", {"query": "def\\s+foo", "regex": True})
            cmd = mock_run.call_args[0][0]
            self.assertIn("--regex", cmd)

    def test_invalid_cwd_and_required_arg_rejected(self) -> None:
        bad_cwd = handle_tool_call("run_linter", {"cwd": "Z:/nonexistent_dir_adt_check"})
        self.assertIn("Error:", bad_cwd[0]["text"])
        bad_arg = handle_tool_call("search_codebase", {"query": 123})
        self.assertIn("Error:", bad_arg[0]["text"])

    def test_profile_tool_subsets_and_cli_flag(self) -> None:
        core_tools = get_tools_for_profile("core")
        context_tools = get_tools_for_profile("context")
        all_tools = get_tools_for_profile("all")
        self.assertEqual({t["name"] for t in core_tools}, MCP_PROFILE_TOOLS["core"])
        self.assertEqual({t["name"] for t in context_tools}, MCP_PROFILE_TOOLS["context"])
        self.assertEqual(len(all_tools), len(TOOLS))

        req_line = json.dumps({"jsonrpc": "2.0", "id": 99, "method": "tools/list"}) + "\n"
        inputs = [req_line, ""]
        outputs: list[str] = []
        with (
            patch("sys.stdin.readline", side_effect=lambda: inputs.pop(0) if inputs else ""),
            patch("sys.stdout.write", side_effect=lambda txt: outputs.append(txt)),
            patch("sys.stdout.flush"),
        ):
            main(["--profile", "core"])
        resp = json.loads("".join(outputs).strip())
        listed_names = {t["name"] for t in resp["result"]["tools"]}
        self.assertEqual(listed_names, MCP_PROFILE_TOOLS["core"])


if __name__ == "__main__":
    unittest.main()
