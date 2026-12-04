#!/usr/bin/env python3
"""Installs or uninstalls git pre-commit and pre-push lint hooks as marked blocks.
Existing hook content is preserved; only the ai-dev-tools block is added, replaced, or removed.
"""

import argparse
import re
import shlex
import stat
import subprocess
import sys
from pathlib import Path

if __package__ in (None, ""):
    _pkg_parent = str(Path(__file__).resolve().parent.parent)
    if _pkg_parent not in sys.path:
        sys.path.insert(0, _pkg_parent)

from scripts.paths import get_package_root, get_scripts_dir
from scripts.utils import IS_WINDOWS

REPO_ROOT = get_package_root()
SCRIPTS_DIR = get_scripts_dir()
LINTER_SCRIPT = SCRIPTS_DIR / "ai_linter.py"

PYTHON_CMD = "python" if IS_WINDOWS else "python3"
SHEBANG = "#!/usr/bin/env sh"
SHELL_INTERPRETERS = {"sh", "bash", "zsh", "dash", "ash", "ksh"}
BEGIN_MARKER = "# BEGIN AI-DEV-TOOLS"
END_MARKER = "# END AI-DEV-TOOLS"
BLOCK_RE = re.compile(rf"\n*{re.escape(BEGIN_MARKER)}.*?{re.escape(END_MARKER)}\n*", re.DOTALL)


def _shell_path(path: Path) -> str:
    return shlex.quote(str(path).replace("\\", "/"))


def _is_posix_shell_shebang(line: str) -> bool:
    if not line.startswith("#!"):
        return True
    parts = line[2:].strip().split()
    if not parts:
        return True
    exe = Path(parts[0]).name.lower()
    if exe == "env" and len(parts) > 1:
        exe = Path(parts[1]).name.lower()
    return exe in SHELL_INTERPRETERS


def _resolve_hooks_dir(target_repo: Path) -> Path | None:
    if not (target_repo / ".git").exists():
        return None
    try:
        proc = subprocess.run(
            ["git", "-C", str(target_repo), "rev-parse", "--git-path", "hooks"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            raw_hooks = proc.stdout.strip()
            hooks_path = Path(raw_hooks)
            return hooks_path if hooks_path.is_absolute() else (target_repo / hooks_path)
    except (OSError, subprocess.SubprocessError) as git_err:
        _ = git_err
    git_entry = target_repo / ".git"
    if git_entry.is_dir():
        return git_entry / "hooks"
    if git_entry.is_file():
        try:
            text = git_entry.read_text(encoding="utf-8", errors="replace")
            if text.startswith("gitdir:"):
                git_dir_raw = text.split(":", 1)[1].strip()
                git_dir = Path(git_dir_raw)
                if not git_dir.is_absolute():
                    git_dir = (target_repo / git_dir).resolve()
                return git_dir / "hooks"
        except OSError:
            return None
    return None


def create_hook_block() -> str:
    linter_arg = _shell_path(LINTER_SCRIPT)
    return f"""{BEGIN_MARKER}
echo "Running ai-linter on staged files..."
status=0
if command -v uv >/dev/null 2>&1; then
    uv run --no-project python {linter_arg} --staged || status=$?
elif command -v python3 >/dev/null 2>&1; then
    python3 {linter_arg} --staged || status=$?
else
    python {linter_arg} --staged || status=$?
fi
if [ "$status" -ne 0 ]; then
    echo ""
    echo "[!] COMMIT REJECTED: ai-linter found rule violations."
    echo "    Fix all violations listed above before committing."
    echo "    To bypass only if truly necessary: git commit --no-verify"
    exit 1
fi
{END_MARKER}"""


def _create_pre_push_block() -> str:
    linter_arg = _shell_path(LINTER_SCRIPT)
    link_arg = _shell_path(SCRIPTS_DIR / "link_checker.py")
    return f"""{BEGIN_MARKER}
echo "Running strict repository lint and documentation link check..."
status=0
if command -v uv >/dev/null 2>&1; then
    uv run --no-project python {linter_arg} . --diff --level strict && uv run --no-project python {link_arg} . || status=$?
elif command -v python3 >/dev/null 2>&1; then
    python3 {linter_arg} . --diff --level strict && python3 {link_arg} . || status=$?
else
    python {linter_arg} . --diff --level strict && python {link_arg} . || status=$?
fi
if [ "$status" -ne 0 ]; then
    echo ""
    echo "[!] PUSH REJECTED: strict linter or link_checker found violations."
    echo "    Fix all violations before pushing or bypass only with: git push --no-verify"
    exit 1
fi
{END_MARKER}"""


def create_hook_content(hook_type: str = "pre-commit") -> str:
    if hook_type == "pre-push":
        return f"{SHEBANG}\n{_create_pre_push_block()}\n"
    return f"{SHEBANG}\n{create_hook_block()}\n"


def merge_block(existing: str, hook_type: str = "pre-commit") -> str:
    block = _create_pre_push_block() if hook_type == "pre-push" else create_hook_block()
    normalized = existing.replace("\r\n", "\n").replace("\r", "\n")
    if BEGIN_MARKER in normalized and END_MARKER in normalized:
        return BLOCK_RE.sub(lambda _match: f"\n{block}\n", normalized, count=1).lstrip("\n")
    lines = normalized.splitlines()
    if lines and lines[0].startswith("#!"):
        if not _is_posix_shell_shebang(lines[0]):
            return existing
        return "\n".join([lines[0], block, *lines[1:]]) + "\n"
    return f"{SHEBANG}\n{block}\n{normalized}"


def _write_lf_hook(hook_file: Path, content: str) -> None:
    lf_content = content.replace("\r\n", "\n").replace("\r", "\n")
    with hook_file.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(lf_content)


def choose_action(hook_file: Path) -> str:
    if not sys.stdin.isatty():
        return "append"
    sys.stdout.write(f"\n[?] Existing pre-commit hook found at: {hook_file}\n")
    sys.stdout.write("    [A] Add lint block to existing hook (default)\n")
    sys.stdout.write("    [O] Overwrite\n")
    sys.stdout.write("    [S] Skip\n")
    choice = input("    Choose action [A/O/S, default A]: ").strip().lower()
    if choice in ("o", "overwrite"):
        return "overwrite"
    if choice in ("s", "skip"):
        return "skip"
    return "append"


def install_hook(target_repo: Path, action: str = "append", hook_type: str = "pre-commit") -> None:
    hooks_dir = _resolve_hooks_dir(target_repo)
    if hooks_dir is None:
        sys.stdout.write(f"[!] Error: {target_repo} is not a git repository (.git not found).\n")
        return

    hooks_dir.mkdir(parents=True, exist_ok=True)
    hook_file = hooks_dir / hook_type

    if hook_file.exists():
        chosen = choose_action(hook_file) if action == "ask" else action
        if chosen == "skip":
            sys.stdout.write(f"[-] Skipped: {hook_file}\n")
            return
        if chosen == "overwrite":
            _write_lf_hook(hook_file, create_hook_content(hook_type))
            sys.stdout.write(f"[+] Overwrote {hook_type} hook at: {hook_file}\n")
        else:
            existing = hook_file.read_text(encoding="utf-8", errors="replace")
            updated = merge_block(existing, hook_type)
            if updated == existing and BEGIN_MARKER not in existing:
                sys.stdout.write(f"[!] Refused to append POSIX shell block to non-shell hook: {hook_file}\n")
                return
            _write_lf_hook(hook_file, updated)
            sys.stdout.write(f"[+] Added linter block to {hook_type} hook: {hook_file}\n")
    else:
        _write_lf_hook(hook_file, create_hook_content(hook_type))
        sys.stdout.write(f"[+] Created {hook_type} hook at: {hook_file}\n")

    try:
        hook_file.chmod(hook_file.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    except OSError:
        return


def uninstall_hook(target_repo: Path, hook_type: str = "pre-commit") -> None:
    hooks_dir = _resolve_hooks_dir(target_repo)
    hook_file = (hooks_dir / hook_type) if hooks_dir is not None else (target_repo / ".git" / "hooks" / hook_type)
    if not hook_file.is_file():
        sys.stdout.write(f"[-] No {hook_type} hook found in {target_repo}\n")
        return

    existing = hook_file.read_text(encoding="utf-8", errors="replace")
    if BEGIN_MARKER not in existing or END_MARKER not in existing:
        sys.stdout.write(f"[-] {hook_type} hook has no ai-dev-tools block, left untouched: {hook_file}\n")
        return

    remainder = BLOCK_RE.sub("\n", existing.replace("\r\n", "\n"), count=1)
    meaningful = [ln for ln in remainder.splitlines() if ln.strip() and not ln.startswith("#!")]
    if meaningful:
        _write_lf_hook(hook_file, remainder.strip("\n") + "\n")
    else:
        hook_file.unlink()
    sys.stdout.write(f"[+] Removed {hook_type} hook block from {hook_file}\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="Install ai-linter git pre-commit and pre-push hooks.")
    parser.add_argument("target", nargs="?", default=".", help="Target git repository path (default: current directory)")
    parser.add_argument("--uninstall", action="store_true", help="Remove only the ai-dev-tools block from the hook")
    parser.add_argument("--pre-push", action="store_true", help="Target the git pre-push hook instead of pre-commit")  # noqa: 5
    parser.add_argument("--all-hooks", action="store_true", help="Install or remove both pre-commit and pre-push hooks")
    parser.add_argument("--action", choices=["ask", "overwrite", "append", "skip"], default="append")
    args = parser.parse_args()

    target = Path(args.target).resolve()
    hook_types = ["pre-commit", "pre-push"] if args.all_hooks else (["pre-push"] if args.pre_push else ["pre-commit"])
    for hook_type in hook_types:
        if args.uninstall:
            uninstall_hook(target, hook_type=hook_type)
        else:
            install_hook(target, action=args.action, hook_type=hook_type)


if __name__ == "__main__":
    main()
