"""MCP server registration, skill syncing, and custom linter config scaffolding."""

from __future__ import annotations

from collections.abc import Callable
import json
from pathlib import Path
import platform
import shutil
import sys

from adt.paths import get_package_dir, get_package_root, get_resource_path, is_repo_checkout
from adt.sync.skills_manager import get_tool_skill_dirs, install_single_skill
from adt.utils import IS_WINDOWS, get_user_home

REPO_ROOT = get_package_root()

SKILL_BUNDLES: dict[str, list[str]] = {
    "all": [],
    "core": [
        "tdd",
        "lint-and-fix",
        "diagnosing-bugs",
        "security-audit",
        "repo-triage",
    ],
    "architecture": [
        "architecture",
        "ponytail",
        "rust-anything",
        "ui-redesign",
        "diagram-design",
        "sculta-3d",
        "cad-as-code",
        "threejs-3d",
    ],
    "context": [
        "doc-to-markdown",
        "scrapling",
        "research",
        "deep-dive",
        "continue",
    ],
    "workflow": [
        "ask-aitools",
        "grill-user",
        "session-wrap-up",
        "triage",
        "writing-for-agents",
        "definition-of-done",
        "implement",
        "code-review",
        "prompt",
        "prototype",
        "setup-ai-dev-tools",
    ],
}


def get_mcp_server_configs(
    repo_root: Path,
    scope: str = "global",
    workspace: Path | None = None,
    tools: list[str] | None = None,
    *,
    home_fn: Callable[[], Path] | None = None,
) -> list[tuple[str, Path, dict]]:
    home_dir = (home_fn or get_user_home)()
    workspace_dir = workspace or Path.cwd()
    uv_binary = shutil.which("uv")
    if uv_binary and is_repo_checkout():
        base_entry: dict = {
            "command": str(Path(uv_binary).resolve()),
            "args": ["run", "--no-project", "python", "-m", "adt.mcp"],
            "env": {"PYTHONPATH": str(get_package_dir().parent)},
        }
    else:
        server_command = sys.executable or ("python" if IS_WINDOWS else "python3")
        base_entry = {"command": server_command, "args": ["-m", "adt.mcp"]}

    configs: list[tuple[str, Path, dict]] = []

    if not tools or "claude" in tools:
        if IS_WINDOWS:
            claude_desktop = home_dir / "AppData" / "Roaming" / "Claude" / "claude_desktop_config.json"  # noqa: 91
        elif platform.system() == "Darwin":
            claude_desktop = home_dir / "Library" / "Application Support" / "Claude" / "claude_desktop_config.json"
        else:
            claude_desktop = home_dir / ".config" / "Claude" / "claude_desktop_config.json"

        if scope in ("global", "both"):
            configs.append(("Claude Desktop", claude_desktop, dict(base_entry)))
            configs.append(("Claude Code CLI (Global)", home_dir / ".claude.json", dict(base_entry)))
        if scope in ("workspace", "both"):
            configs.append(("Claude Code CLI (Workspace)", workspace_dir / ".claude.json", dict(base_entry)))

    if not tools or "cursor" in tools:
        if scope in ("global", "both"):
            configs.append(("Cursor IDE (Global)", home_dir / ".cursor" / "mcp.json", dict(base_entry)))
        if scope in ("workspace", "both"):
            configs.append(("Cursor IDE (Workspace)", workspace_dir / ".cursor" / "mcp.json", dict(base_entry)))

    if (not tools or "cline" in tools) and scope in ("global", "both"):
        cline_entry = dict(base_entry)
        cline_entry.update({"disabled": False, "autoApprove": []})

        if IS_WINDOWS:
            code_storage = home_dir / "AppData" / "Roaming" / "Code" / "User" / "globalStorage"  # noqa: 91
        elif platform.system() == "Darwin":
            code_storage = home_dir / "Library" / "Application Support" / "Code" / "User" / "globalStorage"
        else:
            code_storage = home_dir / ".config" / "Code" / "User" / "globalStorage"

        configs.append(
            (
                "Cline (VS Code)",
                code_storage / "saoudrizwan.claude-dev" / "settings" / "cline_mcp_settings.json",
                cline_entry,
            )
        )
        configs.append(
            (
                "Roo Code (VS Code)",
                code_storage / "rooveterinaryinc.roo-cline" / "settings" / "cline_mcp_settings.json",
                cline_entry,
            )
        )

    if (not tools or "windsurf" in tools) and scope in ("global", "both"):
        configs.append(
            (
                "Windsurf IDE",
                home_dir / ".codeium" / "windsurf" / "mcp_config.json",
                dict(base_entry),
            )
        )

    if not tools or "antigravity" in tools:
        if scope in ("global", "both"):
            configs.append(
                (
                    "Google Antigravity (Global Config)",
                    home_dir / ".gemini" / "config" / "mcp_config.json",
                    dict(base_entry),
                )
            )
            configs.append(
                (
                    "Google Antigravity (App Storage)",
                    home_dir / ".gemini" / "antigravity" / "mcp_config.json",
                    dict(base_entry),
                )
            )
        if scope in ("workspace", "both"):
            configs.append(
                (
                    "Google Antigravity (Workspace .agent)",
                    workspace_dir / ".agent" / "mcp_config.json",
                    dict(base_entry),
                )
            )
            configs.append(
                (
                    "Google Antigravity (Workspace .agents)",
                    workspace_dir / ".agents" / "mcp_config.json",
                    dict(base_entry),
                )
            )

    return configs


def configure_mcp_servers(
    repo_root: Path,
    scope: str = "global",
    workspace: Path | None = None,
    tools: list[str] | None = None,
    dry_run: bool = False,
    remove: bool = False,
    *,
    home_fn: Callable[[], Path] | None = None,
) -> None:
    print("\n>>> Configuring Model Context Protocol (MCP) Servers...")  # noqa: 25
    configs = get_mcp_server_configs(repo_root, scope=scope, workspace=workspace, tools=tools, home_fn=home_fn)

    configured_count = 0
    for name, path, mcp_entry in configs:
        if remove:
            if not path.is_file():
                continue
            try:
                cfg_data = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(cfg_data, dict) and isinstance(cfg_data.get("mcpServers"), dict) and "ai-dev-tools" in cfg_data["mcpServers"]:
                    del cfg_data["mcpServers"]["ai-dev-tools"]
                    if dry_run:
                        print(f"[DRY-RUN] Would remove MCP server entry from {name}: {path}")  # noqa: 25
                    else:
                        path.write_text(json.dumps(cfg_data, indent=2), encoding="utf-8")
                        print(f"[OK] Removed MCP server from {name}: {path}")  # noqa: 25
            except (OSError, json.JSONDecodeError, TypeError):
                continue
            continue

        try:
            if dry_run:
                print(f"[DRY-RUN] Would configure MCP for {name} -> {path}")  # noqa: 25
                configured_count += 1
                continue

            path.parent.mkdir(parents=True, exist_ok=True)
            cfg_data: dict = {}
            if path.is_file():
                try:
                    cfg_data = json.loads(path.read_text(encoding="utf-8"))
                except Exception as err:
                    print(f"[!] Warning: Could not parse {path} as valid JSON ({err}). Skipping to prevent corruption.")  # noqa: 25
                    continue
                try:
                    backup_path = path.with_suffix(path.suffix + ".bak")
                    backup_path.write_bytes(path.read_bytes())
                except OSError:
                    backup_path = None

            if "mcpServers" not in cfg_data or not isinstance(cfg_data["mcpServers"], dict):
                cfg_data["mcpServers"] = {}

            cfg_data["mcpServers"]["ai-dev-tools"] = mcp_entry
            path.write_text(json.dumps(cfg_data, indent=2), encoding="utf-8")
            print(f"[OK] Configured MCP server for {name} -> {path}")  # noqa: 25
            configured_count += 1
        except OSError as err:
            print(f"[!] Note: Could not configure MCP for {name} ({err})")  # noqa: 25

    if not remove:
        print(f"[+] Total MCP configs updated: {configured_count}")  # noqa: 25


def configure_skills(
    repo_root: Path,
    scope: str = "global",
    workspace: Path | None = None,
    tools: list[str] | None = None,
    enabled_skills: list[str] | None = None,
    disabled_skills: list[str] | None = None,
    dry_run: bool = False,
    remove: bool = False,
    *,
    home_fn: Callable[[], Path] | None = None,
) -> None:
    source_skills = repo_root / "skills"
    if not source_skills.is_dir():
        return

    home = (home_fn or get_user_home)()
    ws = workspace or Path.cwd()
    target_tools = tools if tools is not None else ["antigravity", "claude", "cursor", "windsurf", "cline", "codex"]
    tool_dirs = get_tool_skill_dirs(home, ws, scope=scope)

    destinations: list[tuple[str, Path]] = []
    for tool_name in target_tools:
        if tool_name in tool_dirs:
            for dest_path in tool_dirs[tool_name]:
                destinations.append((tool_name, dest_path))

    print("\n>>> Configuring AI Agent Skills...")  # noqa: 25
    for tool_name, dest_root in destinations:
        for skill_dir in source_skills.iterdir():
            if not skill_dir.is_dir():
                continue
            skill_name = skill_dir.name
            if enabled_skills and skill_name not in enabled_skills:
                continue
            if disabled_skills and skill_name in disabled_skills:
                continue

            target_dir = dest_root / skill_name
            if remove:
                if target_dir.exists():
                    if dry_run:
                        print(f"[DRY-RUN] Would remove skill: {target_dir}")  # noqa: 25
                    else:
                        shutil.rmtree(target_dir, ignore_errors=True)
                        print(f"[OK] Removed skill: {target_dir}")  # noqa: 25
                continue

            if dry_run:
                print(f"[DRY-RUN] Would install skill {skill_name} ({tool_name}) -> {target_dir}")  # noqa: 25
                continue

            install_single_skill(skill_dir, dest_root)
            print(f"[OK] Installed skill {skill_name} ({tool_name}) -> {target_dir}")  # noqa: 25


def ensure_custom_linter_config(
    target_root: Path,
    dry_run: bool = False,
    *,
    repo_root: Path | None = None,
) -> None:
    custom_cfg_path = target_root / "linter_custom.yaml"
    if custom_cfg_path.exists():
        return
    example_cfg_path = (repo_root or REPO_ROOT) / "linter_custom.example.yaml"
    if not example_cfg_path.is_file():
        return
    if dry_run:
        print(f"[DRY-RUN] Would initialize custom linter config: {custom_cfg_path}")  # noqa: 25
        return
    shutil.copy2(example_cfg_path, custom_cfg_path)
    print(f"[OK] Initialized custom linter config: {custom_cfg_path}")  # noqa: 25
