"""Unit tests for MCP config path resolution in checkout and wheel installs."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.configure_registry import get_mcp_server_configs


class TestMcpConfigPaths(unittest.TestCase):
    """Verify MCP registration resolves mcp/server.py across install layouts."""

    def test_checkout_uses_repo_mcp_server(self) -> None:
        with tempfile.TemporaryDirectory(prefix="adt-mcp-checkout-") as temp_dir:
            root = Path(temp_dir)
            home = root / "home"
            home.mkdir()
            configs = get_mcp_server_configs(REPO_ROOT, scope="global", tools=["claude"], home_fn=lambda: home)
            self.assertGreaterEqual(len(configs), 1)
            entry = configs[0][2]
            expected_server = str(REPO_ROOT / "mcp" / "server.py")
            self.assertIn(expected_server, entry["args"])
            self.assertTrue(Path(expected_server).is_file())

    def test_installed_wheel_falls_back_to_site_packages_mcp(self) -> None:
        with tempfile.TemporaryDirectory(prefix="adt-mcp-wheel-") as temp_dir:
            base = Path(temp_dir)
            share_root = base / "share" / "ai-dev-tools"
            (share_root / "templates").mkdir(parents=True)
            site_pkg = base / "site-packages"
            scripts_dir = site_pkg / "scripts"
            mcp_dir = site_pkg / "mcp"
            scripts_dir.mkdir(parents=True)
            mcp_dir.mkdir(parents=True)
            installed_server = mcp_dir / "server.py"
            installed_server.write_text("# mcp server stub\n", encoding="utf-8")
            home = base / "home"
            home.mkdir()

            with (
                patch("scripts.configure_registry.get_scripts_dir", return_value=scripts_dir),
                patch("scripts.configure_registry.is_repo_checkout", return_value=False),
            ):
                configs = get_mcp_server_configs(share_root, scope="global", tools=["claude"], home_fn=lambda: home)

            self.assertGreaterEqual(len(configs), 1)
            entry = configs[0][2]
            self.assertEqual(entry["command"], sys.executable)
            self.assertEqual(entry["args"], [str(installed_server)])
            self.assertTrue(Path(entry["args"][-1]).is_file())
            json.dumps(entry)


if __name__ == "__main__":
    unittest.main()
