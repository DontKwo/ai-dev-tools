import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from adt.cli.main import COMMAND_ALIASES, COMMAND_MAP, main as cli_main, print_usage, run_target_script


class TestCLI(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_command_map_integrity(self) -> None:
        self.assertIn("lint", COMMAND_MAP)
        self.assertIn("fix", COMMAND_MAP)
        self.assertIn("ui", COMMAND_MAP)
        self.assertIn("skills", COMMAND_MAP)
        self.assertIn("doctor", COMMAND_MAP)
        self.assertIn("config", COMMAND_MAP)
        self.assertIn("repo-map", COMMAND_MAP)
        self.assertIn("tree", COMMAND_MAP)
        self.assertIn("slice", COMMAND_MAP)
        self.assertIn("tokens", COMMAND_MAP)
        self.assertIn("search", COMMAND_MAP)

    def test_all_command_map_scripts_exist_and_aliases_resolve(self) -> None:
        for cmd, mod_name in COMMAND_MAP.items():
            self.assertIsNotNone(
                importlib.util.find_spec(mod_name),
                f"Module '{mod_name}' for command '{cmd}' cannot be resolved",
            )
        for alias, target_cmd in COMMAND_ALIASES.items():
            self.assertIn(
                target_cmd,
                COMMAND_MAP,
                f"Alias '{alias}' points to non-existent command '{target_cmd}'",
            )

    @patch("adt.cli.main.run_target_script")
    def test_cli_main_resolves_aliases_and_commands(self, mock_run: MagicMock) -> None:
        mock_run.return_value = 0
        code = cli_main(["repo", "--max-depth=2"])
        self.assertEqual(code, 0)
        mock_run.assert_called_with("adt.context.repo_map", ["--max-depth=2"])

    @patch("adt.cli.main.runpy.run_module")
    def test_run_target_script_invocation(self, mock_run_mod: MagicMock) -> None:
        code = run_target_script("adt.linter.engine", ["--level", "strict"])
        self.assertEqual(code, 0)
        self.assertTrue(mock_run_mod.called)

    def test_run_target_script_missing(self) -> None:
        code = run_target_script("adt.non_existent_module", [])
        self.assertEqual(code, 1)

    @patch("builtins.print")
    def test_print_usage(self, mock_print: MagicMock) -> None:
        print_usage()
        self.assertTrue(mock_print.called)


if __name__ == "__main__":
    unittest.main()
