#!/usr/bin/env python3
"""Installer for Antigravity lifecycle hooks that triggers linters on task completion."""

import argparse
import json
import shutil
import sys
from pathlib import Path

if __package__ in (None, ""):
    _pkg_parent = str(Path(__file__).resolve().parent.parent)
    if _pkg_parent not in sys.path:
        sys.path.insert(0, _pkg_parent)

from scripts.install_hooks import install_hook as install_git_hook, uninstall_hook as uninstall_git_hook
from scripts.paths import get_package_root, get_scripts_dir
from scripts.utils import IS_WINDOWS, format_command_path, get_user_home

REPO_ROOT = get_package_root()
LINTER_SCRIPT = get_scripts_dir() / "ai_linter.py"


def get_hook_paths(workspace: Path) -> dict[str, list[Path]]:
    home = get_user_home()
    return {
        "workspace": [
            workspace / ".agent" / "hooks.json",
            workspace / ".agents" / "hooks.json",
        ],
        "global": [
            home / ".gemini" / "config" / "hooks.json",
            home / ".gemini" / "antigravity" / "hooks.json",
        ],
    }


def build_hook_config(command_str: str, event: str = "PostInvocation") -> dict:
    return {
        "developer-linter-completion-guard": {
            event: [
                {
                    "type": "command",
                    "command": command_str,
                    "timeout": 60,
                }
            ]
        }
    }


def _prune_other_guard_keys(data: dict) -> bool:
    removed = False
    for key in list(data.keys()):
        if key.endswith("-linter-completion-guard") and key != "developer-linter-completion-guard":
            del data[key]
            removed = True
    return removed


def install_hook(dest: Path, command_str: str, event: str = "PostInvocation") -> bool:
    dest.parent.mkdir(parents=True, exist_ok=True)
    existing_data: dict = {}
    if dest.is_file():
        try:
            loaded = json.loads(dest.read_text(encoding="utf-8"))
        except Exception:
            print(f"[!] Refusing to overwrite malformed hooks JSON: {dest}")
            return False
        if not isinstance(loaded, dict):
            print(f"[!] Refusing to overwrite non-object hooks JSON: {dest}")
            return False
        existing_data = loaded

    _prune_other_guard_keys(existing_data)
    hook_entry = build_hook_config(command_str, event)
    existing_data.update(hook_entry)

    dest.write_text(json.dumps(existing_data, indent=2), encoding="utf-8")
    return True


def remove_hook(dest: Path) -> bool:
    if not dest.is_file():
        return False
    try:
        data = json.loads(dest.read_text(encoding="utf-8"))
        removed = _prune_other_guard_keys(data)
        if "developer-linter-completion-guard" in data:
            del data["developer-linter-completion-guard"]
            removed = True
        if removed:
            dest.write_text(json.dumps(data, indent=2), encoding="utf-8")
            return True
    except Exception:
        return False
    return False


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Configure Antigravity completion hooks (triggers linter when done)."
    )
    parser.add_argument(
        "--scope",
        choices=["workspace", "global", "both"],
        default="workspace",
        help="Installation target scope",
    )
    parser.add_argument(
        "--workspace",
        type=Path,
        default=Path.cwd(),
        help="Target workspace root",
    )
    parser.add_argument(
        "--event",
        choices=["PostInvocation", "Stop"],
        default="PostInvocation",
        help="Lifecycle event (fires only when done, not on every tool call)",
    )
    parser.add_argument(
        "--git",
        action="store_true",
        help="Also install or remove git pre-commit hook in workspace",
    )
    parser.add_argument(
        "--remove",
        action="store_true",
        help="Uninstall the completion hook",
    )
    args = parser.parse_args()

    resolved_ws = args.workspace.resolve()
    paths = get_hook_paths(resolved_ws)
    targets: list[tuple[str, Path]] = []
    if args.scope in ("workspace", "both"):
        for p in paths["workspace"]:
            targets.append(("Workspace", p))
    if args.scope in ("global", "both"):
        for p in paths["global"]:
            targets.append(("Global", p))

    linter_path = format_command_path(LINTER_SCRIPT)
    if shutil.which("uv"):
        cmd = f"uv run --no-project python {linter_path} . --diff"
    else:
        py_bin = "python" if IS_WINDOWS else "python3"
        cmd = f"{py_bin} {linter_path} . --diff"

    for scope_name, path in targets:
        if args.remove:
            if remove_hook(path):
                print(f"[OK] Removed completion hook from {scope_name}: {path}")
            else:
                print(f"[-] Hook was not present in {scope_name}: {path}")
        else:
            install_hook(path, cmd, args.event)
            print(f"[OK] Installed completion hook in {scope_name}: {path}")
            print(f"     Event: {args.event} (triggers when task finishes)")
            print(f"     Command: {cmd}")

    if args.git or (not args.remove and args.scope in ("workspace", "both") and (resolved_ws / ".git").exists()):
        if args.remove:
            uninstall_git_hook(resolved_ws)
        else:
            install_git_hook(resolved_ws, action="append")


if __name__ == "__main__":
    main()

