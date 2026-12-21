"""Validate .pre-commit-hooks.yaml entries against packaged pyproject entrypoints."""

from __future__ import annotations

import sys
import tomllib
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))


class TestPrecommitManifest(unittest.TestCase):
    """Ensure pre-commit hooks work cleanly in external repos using installed entrypoints."""

    def test_precommit_hooks_use_python_language_and_valid_entrypoints(self) -> None:
        manifest_path = REPO_ROOT / ".pre-commit-hooks.yaml"
        self.assertTrue(manifest_path.is_file())

        pyproject = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        console_scripts = set(pyproject["project"]["scripts"].keys())

        raw_lines = manifest_path.read_text(encoding="utf-8").splitlines()
        hooks: list[dict[str, str]] = []
        current: dict[str, str] | None = None
        for line in raw_lines:
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            if stripped.startswith("- id:"):
                if current is not None:
                    hooks.append(current)
                current = {"id": stripped.split(":", 1)[1].strip()}
            elif ":" in stripped and current is not None:
                key, field_value = stripped.split(":", 1)
                current[key.strip()] = field_value.strip()
        if current is not None:
            hooks.append(current)

        hook_ids = {h.get("id", "") for h in hooks}
        self.assertIn("adt-lint", hook_ids)
        self.assertIn("adt-secrets", hook_ids)

        for hook in hooks:
            self.assertEqual(hook.get("language"), "python", f"{hook.get('id')} must use language: python")
            entry_cmd = hook.get("entry", "").split()[0]
            self.assertIn(
                entry_cmd,
                console_scripts,
                f"Hook {hook.get('id')} entry '{entry_cmd}' must be a packaged console script",
            )
            self.assertNotIn("scripts/", hook.get("entry", ""))
            self.assertNotIn("uv run", hook.get("entry", ""))


if __name__ == "__main__":
    unittest.main()
