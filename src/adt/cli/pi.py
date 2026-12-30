"""Install the ai-dev-tools Pi profile and optional account launcher."""

from __future__ import annotations

import argparse
import json
import os
import shlex
import shutil
import stat
import subprocess
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile

from adt.paths import get_package_dir, get_package_root, get_resource_path, is_repo_checkout
from adt.utils import get_user_home

_BEGIN = "<!-- BEGIN AI-DEV-TOOLS PI -->"
_END = "<!-- END AI-DEV-TOOLS PI -->"
_LAUNCHER = "# ai-dev-tools Pi launcher"
_WINDOWS_LAUNCHER = "rem ai-dev-tools Pi launcher"


def _write(path: Path, content: str) -> None:
    if path.is_file() and path.read_text(encoding="utf-8-sig") == content:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8", delete=False) as file:
        file.write(content)
        staged = Path(file.name)
    try:
        staged.replace(path)
    finally:
        staged.unlink(missing_ok=True)


def _load(path: Path) -> dict:
    if not path.exists():
        return {}
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict):
        raise ValueError(f"Expected an object in {path}")
    return value


def _save(path: Path, value: dict) -> None:
    _write(path, json.dumps(value, indent=2, ensure_ascii=False) + "\n")


def _managed_prompt(existing: str, prompt: str) -> str:
    start = existing.find(_BEGIN)
    end = existing.find(_END)
    block = f"{_BEGIN}\n{prompt.strip()}\n{_END}"
    if start == end == -1:
        return f"{existing.rstrip()}\n\n{block}\n" if existing.strip() else f"{block}\n"
    if start < 0 or end < start:
        raise ValueError("Incomplete ai-dev-tools block in Pi's APPEND_SYSTEM.md")
    return existing[:start] + block + existing[end + len(_END):]


def _is_managed_skill_entry(entry: str, skills: Path, managed_paths: list[str]) -> bool:
    if entry == str(skills) or entry in managed_paths:
        return True
    parts = Path(entry).parts
    return parts[-3:] == (".pi", "adt", "skills") or parts[-4:-1] == (".pi", "adt", "skills")


def _is_managed_extension_entry(entry: str, extension: Path) -> bool:
    return entry == str(extension) or Path(entry).parts[-3:] == (".pi", "adt", "continue-command.ts")


def _configure_profile(directory: Path, skills: Path, shared_skills: Path, prompt: str, extension: Path) -> None:
    settings_file = directory / "settings.json"
    mcp_file = directory / "mcp.json"
    prompt_file = directory / "APPEND_SYSTEM.md"
    keybindings_file = directory / "keybindings.json"
    settings = _load(settings_file)
    keybindings = _load(keybindings_file)
    keybindings.update({"tui.input.copy": "ctrl+shift+c", "app.message.copy": "ctrl+shift+c",
                        "app.clipboard.pasteImage": "ctrl+shift+v", "tui.editor.undo": "ctrl+shift+z",
                        "app.suspend": []})
    settings["fullscreenCopyOnSelect"] = False
    settings["showHardwareCursor"] = True
    settings["enableSkillCommands"] = True
    settings.setdefault("defaultThinkingLevel", "high")
    settings.setdefault("defaultModel", "gpt-6.2-sol")
    settings.setdefault("quietStartup", "header")
    skill_paths = settings.setdefault("skills", [])
    if not isinstance(skill_paths, list):
        raise ValueError(f"Expected a skill path list in {settings_file}")
    managed_paths = [str(path) for path in sorted(skills.iterdir()) if (path / "SKILL.md").is_file()]
    local_sources = (shared_skills, directory / "skills")
    missing = [path for path in managed_paths if not any(
        (source / Path(path).name / "SKILL.md").is_file() for source in local_sources
    )]
    unmanaged = [path for path in skill_paths if not _is_managed_skill_entry(path, skills, managed_paths)]
    settings["skills"] = unmanaged + ([str(skills)] if missing == managed_paths else missing)
    extensions = settings.setdefault("extensions", [])
    if not isinstance(extensions, list):
        raise ValueError(f"Expected an extension path list in {settings_file}")
    cleaned_extensions = [item for item in extensions if not _is_managed_extension_entry(item, extension)]
    cleaned_extensions.append(str(extension))
    settings["extensions"] = cleaned_extensions

    mcp = _load(mcp_file)
    servers = mcp.setdefault("mcpServers", {})
    if not isinstance(servers, dict):
        raise ValueError(f"Expected an MCP server object in {mcp_file}")
    servers.setdefault("ai-dev-tools", {
        "command": sys.executable,
        "args": ["-m", "adt.mcp"],
        "env": {"PYTHONPATH": str(get_package_dir().parent)},
    })
    prior = prompt_file.read_text(encoding="utf-8-sig") if prompt_file.is_file() else ""
    merged = _managed_prompt(prior, prompt)
    _save(settings_file, settings)
    _save(keybindings_file, keybindings)
    _save(mcp_file, mcp)
    _write(prompt_file, merged)


def _npm(*args: str, cwd: Path | None = None) -> str:
    runner = ["cmd.exe", "/d", "/c", "npm.cmd"] if os.name == "nt" else ["npm"]
    return subprocess.run([*runner, *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def _wrapper(path: Path, node: str, pi_root: Path, launcher: Path) -> None:
    old = path.read_text(encoding="utf-8-sig") if path.exists() else ""
    legacy = "agent-launcher\\launcher.ts" in old and "%~1" in old and "pi.cmd" in old
    if old and not (legacy or _LAUNCHER in old or _WINDOWS_LAUNCHER in old):
        raise ValueError(f"Pi launcher {path} is user-managed. Rerun setup with --profile-only.")
    if os.name == "nt":
        def set_path(name: str, value: str | Path) -> str:
            line = f'set "{name}={value}"'
            return line + " " * max(0, 1024 - len(line.encode("utf-8")))

        lines = [
            "@echo off", _WINDOWS_LAUNCHER, "setlocal", set_path("AGENT_LAUNCHER_PI_ROOT", pi_root),
            set_path("ADT_PI_LAUNCHER", launcher), set_path("ADT_PI_NODE", node),
            'set "ADT_PI_MODE="', 'if /i not "%~1"=="-b" set "ADT_PI_MODE=--native"',
            '"%ADT_PI_NODE%" "%ADT_PI_LAUNCHER%" pi %ADT_PI_MODE% %*',
        ]
    else:
        lines = [
            "#!/bin/sh", _LAUNCHER,
            f'export AGENT_LAUNCHER_PI_ROOT={shlex.quote(str(pi_root))}',
            'if [ "${1:-}" != "-b" ]; then set -- --native "$@"; fi',
            f'exec {shlex.quote(node)} {shlex.quote(str(launcher))} pi "$@"',
        ]
    _write(path, "\n".join(lines) + "\n")
    if os.name != "nt":
        path.chmod(path.stat().st_mode | stat.S_IXUSR)


def install_pi(home: Path, agent: Path, *, profile_only: bool = False) -> None:
    """Manage Pi files while preserving existing account credentials and settings."""
    if home.name.startswith("agent-launcher-agy-"):
        raise ValueError("Refusing to configure Pi inside a temporary agent-launcher sandbox.")
    resources = get_resource_path("packages", "pi-launcher")
    managed = home / ".pi" / "adt"
    launcher = managed / "launcher"
    skills = managed / "skills"
    extension = managed / "continue-command.ts"
    source = get_resource_path("skills")
    prompt = (resources / "APPEND_SYSTEM.md").read_text(encoding="utf-8")
    if not profile_only:
        node = shutil.which("node")
        if not node:
            raise ValueError("Install Node.js 22.18 or newer before running Pi setup.")
        pi_root = Path(_npm("root", "-g")) / "@earendil-works" / "pi-coding-agent"
        if not (pi_root / "dist" / "cli.js").is_file():
            raise ValueError("Install @earendil-works/pi-coding-agent globally before running Pi setup.")
        lock = (resources / "package-lock.json").read_bytes()
        current_lock = launcher / "package-lock.json"
        dependency = launcher / "node_modules" / "pi-antigravity-acp-provider" / "package.json"
        dependencies_changed = not dependency.is_file() or not current_lock.is_file() or current_lock.read_bytes() != lock
        launcher.mkdir(parents=True, exist_ok=True)
        for item in resources.iterdir():
            if item.suffix in {".ts", ".json"} and not item.name.endswith(".test.ts") and item.name != extension.name:
                _write(launcher / item.name, item.read_text(encoding="utf-8"))
        if dependencies_changed:
            _npm("ci", "--legacy-peer-deps", "--omit=dev", "--no-audit", "--no-fund", cwd=launcher)
        executable = home / ".local" / "bin" / ("pi.cmd" if os.name == "nt" else "pi")
        _wrapper(executable, node, pi_root, launcher / "launcher.ts")
        if os.name == "nt" and is_repo_checkout():
            adt_cmd = get_package_root() / "bin" / "adt.cmd"
            if adt_cmd.is_file():
                _write(home / ".local" / "bin" / "adt.cmd", f'@echo off\n"{adt_cmd}" %*\n')

    shutil.copytree(source, skills, dirs_exist_ok=True)
    _write(extension, (resources / extension.name).read_text(encoding="utf-8"))
    shared_skills = home / ".agents" / "skills"
    accounts = (path.parent for path in sorted((home / ".pi" / "accounts").glob("*/settings.json")))
    for directory in dict.fromkeys((agent, home / ".pi" / "agent", *accounts)):
        _configure_profile(directory, skills, shared_skills, prompt, extension)


def main(argv: list[str] | None = None) -> int:
    """Dispatch the Pi-specific configuration command."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("setup",))
    parser.add_argument("--profile-only", action="store_true", help="Configure Pi prompts, skills and MCP without installing the launcher.")
    args = parser.parse_args(argv)
    home = get_user_home()
    agent = Path(os.environ.get("PI_CODING_AGENT_DIR", str(home / ".pi" / "agent"))).expanduser()
    try:
        install_pi(home, agent, profile_only=args.profile_only)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print(f"Pi setup failed: {error}", file=sys.stderr)
        return 1
    print(f"Configured Pi at {agent}.")
    if not args.profile_only:
        print("Start with pi -b and open /settings or /resume.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

