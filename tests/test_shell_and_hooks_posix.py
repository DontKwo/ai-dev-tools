"""Cross-platform POSIX shell, symlinked launcher, git worktree, and hook verification tests."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from adt.sync import install_hooks


def _find_posix_sh() -> str | None:
    if os.name == "nt":
        candidates: list[Path] = []
        git_exe = shutil.which("git")
        if git_exe:
            git_root = Path(git_exe).resolve().parent.parent
            candidates.extend([
                git_root / "usr" / "bin" / "sh.exe",
                git_root / "bin" / "sh.exe",
                git_root / "bin" / "bash.exe",
            ])
        for env_key in ("PROGRAMFILES", "ProgramFiles(x86)"):
            base_dir = os.environ.get(env_key, "")
            if base_dir:
                candidates.extend([
                    Path(base_dir) / "Git" / "usr" / "bin" / "sh.exe",
                    Path(base_dir) / "Git" / "bin" / "sh.exe",
                    Path(base_dir) / "Git" / "bin" / "bash.exe",
                ])
        for cand in candidates:
            if cand.is_file():
                return str(cand)
        return None
    return shutil.which("sh") or shutil.which("bash")


def _to_posix_path(path: Path, sh_exe: str) -> str:
    raw = str(path.resolve())
    if os.name == "nt" and len(raw) >= 2 and raw[1] == ":":
        # Convert Windows drive paths to /<drive>/... for MSYS/Git Bash invocations
        drive = raw[0].lower()
        rest = raw[2:].replace("\\", "/")
        if "git" in sh_exe.lower():
            return f"/{drive}{rest}"
    return raw.replace("\\", "/")


class TestShellAndHooksPosix(unittest.TestCase):
    """Verify setup.sh, all 40 POSIX bin/* launchers, and git hooks under real POSIX sh."""

    def setUp(self) -> None:
        self.sh_exe = _find_posix_sh()
        if not self.sh_exe:
            self.skipTest("POSIX sh/bash not available")
        self.tmp_dir = tempfile.TemporaryDirectory(prefix="adt-posix-")
        self.root = Path(self.tmp_dir.name).resolve()

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def _run_sh(self, args: list[str], cwd: Path, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
        assert self.sh_exe is not None
        merged_env = dict(os.environ)
        if env:
            merged_env.update(env)
        return subprocess.run(
            [self.sh_exe] + args,
            cwd=str(cwd),
            env=merged_env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
            check=False,
        )

    def test_setup_sh_and_40_bin_launchers_lf_and_syntax(self) -> None:
        """setup.sh and all 42 POSIX bin/* launchers must have LF endings and pass sh -n."""
        setup_sh = REPO_ROOT / "setup.sh"
        self.assertTrue(setup_sh.is_file())
        self.assertNotIn(b"\r\n", setup_sh.read_bytes(), "setup.sh must use LF line endings")

        syntax_res = self._run_sh(["-n", _to_posix_path(setup_sh, self.sh_exe or "")], cwd=REPO_ROOT)
        self.assertEqual(syntax_res.returncode, 0, f"setup.sh sh -n failed: {syntax_res.stderr}")

        posix_bins = [b for b in sorted((REPO_ROOT / "bin").glob("*")) if b.suffix != ".cmd"]
        cmd_bins = [b for b in sorted((REPO_ROOT / "bin").glob("*")) if b.suffix == ".cmd"]
        self.assertEqual(len(posix_bins), 1)
        self.assertEqual(len(cmd_bins), 1)

        for launcher in posix_bins:
            self.assertNotIn(b"\r\n", launcher.read_bytes(), f"{launcher.name} must use LF line endings")
            res = self._run_sh(["-n", _to_posix_path(launcher, self.sh_exe or "")], cwd=REPO_ROOT)
            self.assertEqual(res.returncode, 0, f"{launcher.name} sh -n failed: {res.stderr}")

    def test_spaced_repo_and_home_symlinks_with_setup_sh(self) -> None:
        """setup.sh --shortcuts-only and symlinked bin/ launchers work with spaces in repo and $HOME."""
        spaced_repo = self.root / "repo with spaces"
        spaced_home = self.root / "home dir with spaces"
        spaced_repo.mkdir()
        spaced_home.mkdir()
        shutil.copy2(REPO_ROOT / "setup.sh", spaced_repo / "setup.sh")
        shutil.copytree(REPO_ROOT / "bin", spaced_repo / "bin")
        shutil.copytree(REPO_ROOT / "src", spaced_repo / "src")
        shutil.copytree(REPO_ROOT / "templates", spaced_repo / "templates")
        (spaced_repo / "pyproject.toml").write_text('[project]\nname = "adt-cli"\n', encoding="utf-8")

        posix_home = _to_posix_path(spaced_home, self.sh_exe or "")
        posix_setup = _to_posix_path(spaced_repo / "setup.sh", self.sh_exe or "")
        env = {"HOME": posix_home}

        res = self._run_sh([posix_setup, "--shortcuts-only"], cwd=spaced_repo, env=env)
        self.assertEqual(res.returncode, 0, f"setup.sh --shortcuts-only failed:\n{res.stdout}\n{res.stderr}")

        local_bin = spaced_home / ".local" / "bin"
        self.assertTrue((local_bin / "adt").exists())
        self.assertFalse((local_bin / "adt.cmd").exists())

        # Invoke installed launcher from an unrelated working directory
        other_cwd = self.root / "other dir"
        other_cwd.mkdir()
        posix_adt = _to_posix_path(spaced_repo / "bin" / "adt", self.sh_exe or "")
        run_res = self._run_sh([posix_adt, "--help"], cwd=other_cwd, env=env)
        self.assertEqual(run_res.returncode, 0, f"Spaced adt --help failed:\n{run_res.stdout}\n{run_res.stderr}")
        self.assertIn("adt / aitools", run_res.stdout)

        # Verify symlinked invocation when OS permits creating symlinks (POSIX + Windows Dev Mode)
        sym_adt = local_bin / "adt_sym"
        try:
            if sym_adt.exists() or sym_adt.is_symlink():
                sym_adt.unlink()
            sym_adt.symlink_to(spaced_repo / "bin" / "adt")
        except (OSError, NotImplementedError):
            return
        sym_res = self._run_sh([_to_posix_path(sym_adt, self.sh_exe or ""), "--help"], cwd=other_cwd, env=env)
        self.assertEqual(sym_res.returncode, 0, f"Symlinked adt --help failed:\n{sym_res.stdout}\n{sym_res.stderr}")
        self.assertIn("adt / aitools", sym_res.stdout)

    def test_git_worktree_and_core_hookspath_under_posix_sh(self) -> None:
        """Hooks install cleanly in worktrees and custom core.hooksPath with spaces, and run under sh."""
        repo = self.root / "git repo with spaces"
        repo.mkdir()
        subprocess.run(["git", "init"], cwd=str(repo), capture_output=True, check=True)
        subprocess.run(["git", "config", "user.name", "Test User"], cwd=str(repo), capture_output=True, check=True)
        subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=str(repo), capture_output=True, check=True)
        sample_py = repo / "clean.py"
        sample_py.write_text('"""Clean module."""\n\ndef add_num(count: int) -> int:\n    return count + 1\n', encoding="utf-8")
        subprocess.run(["git", "add", "clean.py"], cwd=str(repo), capture_output=True, check=True)
        subprocess.run(["git", "commit", "-m", "init"], cwd=str(repo), capture_output=True, check=True)

        # 1. Git worktree test (.git is a file pointing to gitdir)
        worktree_dir = self.root / "worktree with spaces"
        subprocess.run(["git", "worktree", "add", str(worktree_dir), "-b", "wt-branch"], cwd=str(repo), capture_output=True, check=True)
        self.assertTrue((worktree_dir / ".git").is_file())
        install_hooks.install_hook(worktree_dir, action="overwrite", hook_type="pre-commit")
        wt_hook = install_hooks._resolve_hooks_dir(worktree_dir)
        self.assertIsNotNone(wt_hook)
        assert wt_hook is not None
        wt_pre_commit = wt_hook / "pre-commit"
        self.assertTrue(wt_pre_commit.is_file())
        self.assertNotIn(b"\r\n", wt_pre_commit.read_bytes())

        # 2. Custom core.hooksPath with spaces + existing set -e foreign hook merge + real sh execution
        custom_hooks = repo / "custom hooks"
        custom_hooks.mkdir()
        existing_hook = custom_hooks / "pre-commit"
        existing_hook.write_text("#!/bin/sh\nset -e\necho foreign-hook-ran\n", encoding="utf-8", newline="\n")
        subprocess.run(["git", "config", "core.hooksPath", "custom hooks"], cwd=str(repo), capture_output=True, check=True)

        install_hooks.install_hook(repo, action="append", hook_type="pre-commit")
        hook_bytes = existing_hook.read_bytes()
        self.assertNotIn(b"\r\n", hook_bytes)
        hook_text = hook_bytes.decode("utf-8")
        self.assertIn("foreign-hook-ran", hook_text)
        self.assertIn(install_hooks.BEGIN_MARKER, hook_text)

        sh_check = self._run_sh(["-n", _to_posix_path(existing_hook, self.sh_exe or "")], cwd=repo)
        self.assertEqual(sh_check.returncode, 0, sh_check.stderr)

        sh_exec = self._run_sh([_to_posix_path(existing_hook, self.sh_exe or "")], cwd=repo)
        self.assertEqual(sh_exec.returncode, 0, f"Generated hook execution failed:\n{sh_exec.stdout}\n{sh_exec.stderr}")
        self.assertIn("foreign-hook-ran", sh_exec.stdout)

        # Uninstall preserves foreign hook
        install_hooks.uninstall_hook(repo, hook_type="pre-commit")
        after_uninstall = existing_hook.read_text(encoding="utf-8")
        self.assertIn("foreign-hook-ran", after_uninstall)
        self.assertNotIn(install_hooks.BEGIN_MARKER, after_uninstall)


if __name__ == "__main__":
    unittest.main()
