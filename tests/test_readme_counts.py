"""README numbers must match the code."""

from __future__ import annotations

import sys

import re
import tomllib
import unittest
from pathlib import Path

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from adt.mcp.server import TOOLS
from adt.linter.catalog import LEGEND

README = (REPO_ROOT / "README.md").read_text(encoding="utf-8")


class TestReadmeCounts(unittest.TestCase):
    """Ensure rule, MCP tool, skill, and launcher counts match README.md."""

    def _claimed(self, pattern: str) -> set[int]:
        return {int(num) for num in re.findall(pattern, README)}

    def test_rule_count(self) -> None:
        self.assertEqual(self._claimed(r"(\d+)-rule"), {len(LEGEND)})

    def test_mcp_tool_count(self) -> None:
        self.assertEqual(self._claimed(r"(\d+) MCP tools"), {len(TOOLS)})

    def test_skill_count(self) -> None:
        skills = [p for p in (REPO_ROOT / "skills").iterdir() if p.is_dir()]
        self.assertEqual(self._claimed(r"(\d+) agent skills"), {len(skills)})

    def test_command_count(self) -> None:
        scripts = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["scripts"]
        self.assertEqual(self._claimed(r"(\d+) launchers"), {len(scripts)})


if __name__ == "__main__":
    unittest.main()
