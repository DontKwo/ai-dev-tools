"""Tests for in-place tarball and executable update helpers."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from adt.tools.setup_gui import apply_inplace_binary_update, find_existing_app_install


def _find_bash() -> str | None:
    bash_bin = shutil.which("bash")
    if bash_bin is None:
        return None
    if os.name == "nt" and "system32" in bash_bin.lower():
        git_bash = Path(os.environ.get("ProgramFiles", "")) / "Git" / "bin" / "bash.exe"
        return str(git_bash) if git_bash.is_file() else None
    return bash_bin


class TestTarballAndSelfUpdate(unittest.TestCase):
    """Verify in-place binary detection, custom folder search, and tarball updates."""

    def test_find_existing_app_install_and_update_preserves_siblings(self) -> None:
        """Detect existing install in a searched subfolder and update in place without deleting siblings."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            search_root = tmp_path / "custom_apps"
            existing_dir = search_root / "nested" / "ai-dev-tools"
            existing_dir.mkdir(parents=True)
            old_exe = existing_dir / "ai-dev-tools-Windows.exe"
            old_exe.write_bytes(b"old-binary")
            user_config = existing_dir / "user_settings.json"
            user_config.write_text('{"keep": true}', encoding="utf-8")

            new_exe = tmp_path / "downloads" / "ai-dev-tools-Windows.exe"
            new_exe.parent.mkdir(parents=True)
            new_exe.write_bytes(b"new-binary-v2")

            found_by_search = find_existing_app_install(
                "ai-dev-tools",
                ("ai-dev-tools-Windows.exe",),
                search_dir=search_root,
                self_path=new_exe,
            )
            self.assertEqual(found_by_search, existing_dir.resolve())

            found_by_file = find_existing_app_install(
                "ai-dev-tools",
                ("ai-dev-tools-Windows.exe",),
                existing_path=old_exe,
                self_path=new_exe,
            )
            self.assertEqual(found_by_file, existing_dir.resolve())

            assert found_by_search is not None
            updated = apply_inplace_binary_update(new_exe, found_by_search)
            self.assertEqual(updated.resolve(), old_exe.resolve())
            self.assertEqual(old_exe.read_bytes(), b"new-binary-v2")
            self.assertEqual(user_config.read_text(encoding="utf-8"), '{"keep": true}')

    @unittest.skipIf(_find_bash() is None, "bash is required to test install-tarball.sh")
    def test_tarball_installer_updates_existing_and_searches_folder(self) -> None:
        """Verify install-tarball.sh auto-detects, searches custom folders, and updates in place."""
        bash_bin = _find_bash()
        self.assertIsNotNone(bash_bin)
        assert bash_bin is not None

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            template = Path(__file__).resolve().parent.parent / "templates" / "repo_blueprint" / "install-tarball.sh"
            raw = template.read_text(encoding="utf-8")
            script_text = (
                raw.replace("__APP_NAME__", "SampleApp")
                .replace("__PRIMARY_BIN__", "sample-app")
                .replace("__BIN_NAMES__", "sample-app")
                .replace("__CLI_LINK_NAME__", "sample-app")
            )

            stage = tmp_path / "stage"
            stage.mkdir()
            install_sh = stage / "install.sh"
            install_sh.write_text(script_text, encoding="utf-8", newline="\n")
            (stage / "sample-app").write_text("#!/bin/sh\necho v2\n", encoding="utf-8", newline="\n")

            fake_home = tmp_path / "home"
            custom_root = tmp_path / "custom_root"
            existing = custom_root / "sub" / "SampleApp"
            existing.mkdir(parents=True)
            (existing / "sample-app").write_text("#!/bin/sh\necho v1\n", encoding="utf-8", newline="\n")
            (existing / "user_data.txt").write_text("keep-me", encoding="utf-8")

            env = {**os.environ, "HOME": str(fake_home)}
            res = subprocess.run(
                [bash_bin, str(install_sh), "--search", str(custom_root), "-y"],
                cwd=stage,
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertIn("echo v2", (existing / "sample-app").read_text(encoding="utf-8"))
            self.assertEqual((existing / "user_data.txt").read_text(encoding="utf-8"), "keep-me")
            self.assertFalse((fake_home / ".local" / "opt" / "SampleApp").exists())
