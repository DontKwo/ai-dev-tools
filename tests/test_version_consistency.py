"""Verify package, plugin manifest, and MCP server report one consistent version."""

from __future__ import annotations

import json
import re
import sys
import tomllib
import unittest
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from mcp import server as mcp_server
from scripts import __version__


class TestVersionConsistency(unittest.TestCase):
    """Ensure scripts.__version__ is the single source of truth across manifests."""

    def test_semver_format(self) -> None:
        self.assertRegex(__version__, r"^\d+\.\d+\.\d+$")

    def test_pyproject_uses_dynamic_version(self) -> None:
        pyproject = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        project = pyproject["project"]
        self.assertIn("version", project.get("dynamic", []))
        self.assertNotIn("version", project)
        self.assertEqual(project.get("requires-python"), ">=3.11")
        deps = project.get("dependencies", [])
        self.assertFalse(any("tomli" in str(dep) for dep in deps))
        dynamic_attr = pyproject["tool"]["setuptools"]["dynamic"]["version"]["attr"]
        self.assertEqual(dynamic_attr, "scripts.__version__")

    def test_plugin_json_matches_version(self) -> None:
        plugin = json.loads((REPO_ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
        self.assertEqual(plugin.get("version"), __version__)

    def test_mcp_server_initialize_matches_version(self) -> None:
        payload = {"jsonrpc": "2.0", "id": 1, "method": "initialize"}
        body = json.dumps(payload)
        lines = [f"Content-Length: {len(body.encode('utf-8'))}\r\n", "\r\n"]
        captured: list[str] = []

        with (
            patch("sys.stdin.readline", side_effect=lambda: lines.pop(0) if lines else ""),
            patch("sys.stdin.read", side_effect=lambda _n: body),
            patch("sys.stdout.write", side_effect=captured.append),
            patch("sys.stdout.flush"),
        ):
            mcp_server.main()

        raw = "".join(captured)
        match = re.search(r"(\{.*\})", raw, re.DOTALL)
        self.assertIsNotNone(match, f"Expected JSON payload in: {raw!r}")
        if match is not None:
            parsed = json.loads(match.group(1))
            self.assertEqual(parsed["result"]["serverInfo"]["version"], __version__)


if __name__ == "__main__":
    unittest.main()
