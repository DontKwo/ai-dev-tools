"""Unit tests for MCP config resolution in checkout and installed wheel layouts."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from adt.sync.mcp_registry import get_mcp_server_configs


class TestMcpConfigPaths(unittest.TestCase):
    """Verify MCP registration configures `adt.mcp` cleanly across checkout and wheels."""

    def test_checkout_uses_uv_adt_mcp(self) -> None:
        with tempfile.TemporaryDirectory(prefix="adt-mcp-checkout-") as temp_dir:
            root = Path(temp_dir)
            home = root / "home"
            home.mkdir()
            configs = get_mcp_server_configs(REPO_ROOT, scope="global", tools=["claude"], home_fn=lambda: home)
            self.assertGreaterEqual(len(configs), 1)
            entry = configs[0][2]
            self.assertIn("-m", entry["args"])
            self.assertIn("adt.mcp", entry["args"])

    def test_installed_wheel_uses_python_module_adt_mcp(self) -> None:
        with tempfile.TemporaryDirectory(prefix="adt-mcp-wheel-") as temp_dir:
            base = Path(temp_dir)
            share_root = base / "share" / "ai-dev-tools"
            (share_root / "templates").mkdir(parents=True)
            home = base / "home"
            home.mkdir()

            with patch("adt.sync.mcp_registry.is_repo_checkout", return_value=False):
                configs = get_mcp_server_configs(share_root, scope="global", tools=["claude"], home_fn=lambda: home)

            self.assertGreaterEqual(len(configs), 1)
            entry = configs[0][2]
            self.assertEqual(entry["command"], sys.executable)
            self.assertEqual(entry["args"], ["-m", "adt.mcp"])
            json.dumps(entry)


if __name__ == "__main__":
    unittest.main()
