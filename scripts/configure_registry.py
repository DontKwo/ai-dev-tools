"""Tool registry, instruction template rendering, MCP config, and skill installers."""

from __future__ import annotations

from collections.abc import Callable
import json
from pathlib import Path
import platform
import re
import shutil
import sys

from scripts.paths import get_package_root, get_resource_path, get_scripts_dir, is_repo_checkout
from scripts.skills_manager import get_tool_skill_dirs, install_single_skill
from scripts.utils import IS_WINDOWS, format_command_path, get_user_home

REPO_ROOT = get_package_root()
TEMPLATE_PATH = get_resource_path("templates", "INSTRUCTIONS_TEMPLATE.md")
ENGINEERING_PATH = get_resource_path("templates", "ENGINEERING_RULES.md")
PYTHON_RULES_PATH = get_resource_path("templates", "PYTHON_RULES.md")
LINTER_SCRIPT = get_scripts_dir() / "ai_linter.py"

FRONTMATTER_RE = re.compile(r"^(---\s*\n.*?\n---\s*\n+)", re.DOTALL)

SKILL_BUNDLES: dict[str, list[str]] = {
    "all": [],
    "core": [
        "smart-test",
        "tdd",
        "exhaustive-testing",
        "lint-and-fix",
        "diagnosing-bugs",
        "dependency-guard",
        "secret-sanitizer",
        "security-audit",
        "codebase-health",
        "repo-triage",
    ],
    "architecture": [
        "codebase-design",
        "improve-codebase-architecture",
        "domain-modeling",
        "to-spec",
        "to-tickets",
        "ponytail",
        "wayfinder",
        "rust-anything",
        "ui-ux-pro-max",
        "impeccable",
        "ux-audit",
        "react-astryx",
        "diagram-design",
        "sculta-3d",
        "cad-as-code",
        "threejs-3d",
    ],
    "context": [
        "codebase-context",
        "doc-to-markdown",
        "clean-encoding",
        "caveman",
        "scrapling",
        "humanizer",
        "wait-what",
        "research",
        "deep-dive",
        "continue",
    ],
    "workflow": [
        "ask-aitools",
        "grill-user",
        "workspace-checkpoint",
        "handoff",
        "session-wrap-up",
        "triage",
        "writing-for-agents",
        "implicit-requirements",
        "definition-of-done",
        "executing-plans",
        "implement",
        "code-review",
        "prompt",
        "prototype",
        "setup-ai-dev-tools",
    ],
}


def get_tool_definitions(
    workspace: Path | None = None,
    *,
    home_fn: Callable[[], Path] | None = None,
) -> dict[str, dict]:
    home = (home_fn or get_user_home)()
    ws = workspace or Path.cwd()

    return {
        "claude": {
            "name": "Claude Code",
            "global_paths": [home / ".claude" / "CLAUDE.md"],
            "workspace_paths": [ws / "CLAUDE.md"],
            "frontmatter": "",
        },
        "cursor": {
            "name": "Cursor IDE",
            "global_paths": [
                home / ".cursor" / "rules" / "developer-rules.mdc",
                home / ".cursorrules",
            ],
            "workspace_paths": [
                ws / ".cursor" / "rules" / "developer-rules.mdc",
                ws / ".cursorrules",
            ],
            "frontmatter": "---\ndescription: Developer AI Development and Linting Rules\nglobs: *\nalwaysApply: true\n---\n\n",
        },
        "cline": {
            "name": "Cline & Roo Code",
            "global_paths": [home / ".clinerules"],
            "workspace_paths": [ws / ".clinerules"],
            "frontmatter": "",
        },
        "antigravity": {
            "name": "Google Antigravity (AGY)",
            "global_paths": [
                home / ".gemini" / "config" / "AGENTS.md",
                home / ".gemini" / "antigravity" / "rules" / "user_rules.md",
            ],
            "workspace_paths": [
                ws / "AGENTS.md",
                ws / ".agent" / "rules" / "user_rules.md",
                ws / ".agents" / "rules" / "user_rules.md",
            ],
            "frontmatter": "",
        },
        "codex": {
            "name": "OpenAI Codex & ChatGPT",
            "global_paths": [home / ".codex" / "instructions.md"],
            "workspace_paths": [ws / "AGENTS.md"],
            "frontmatter": "",
        },
        "windsurf": {
            "name": "Windsurf IDE",
            "global_paths": [home / ".windsurfrules"],
            "workspace_paths": [ws / ".windsurfrules"],
            "frontmatter": "",
        },
        "copilot": {
            "name": "GitHub Copilot",
            "global_paths": [],
            "workspace_paths": [ws / ".github" / "copilot-instructions.md"],
            "frontmatter": "",
        },
        "aider": {
            "name": "Aider CLI",
            "global_paths": [home / ".aider.conventions.md"],
            "workspace_paths": [ws / ".aider.conventions.md"],
            "frontmatter": "",
        },
        "gemini": {
            "name": "Gemini CLI",
            "global_paths": [home / ".gemini" / "GEMINI.md"],
            "workspace_paths": [ws / "GEMINI.md"],
            "frontmatter": "",
        },
        "zed": {
            "name": "Zed Editor",
            "global_paths": [
                home / "AppData" / "Roaming" / "Zed" / "AGENTS.md"  # noqa: 91
                if IS_WINDOWS
                else home / ".config" / "zed" / "AGENTS.md"
            ],
            "workspace_paths": [ws / ".rules"],
            "frontmatter": "",
        },
        "kiro": {
            "name": "Kiro IDE",
            "global_paths": [home / ".kiro" / "steering" / "ai-dev-tools.md"],
            "workspace_paths": [ws / ".kiro" / "steering" / "ai-dev-tools.md"],
            "frontmatter": "",
        },
    }


def detect_installed_tools(
    workspace: Path | None = None,
    *,
    home_fn: Callable[[], Path] | None = None,
) -> list[str]:
    home = (home_fn or get_user_home)()
    ws = workspace or Path.cwd()
    detected: list[str] = []

    if (home / ".claude").is_dir() or (ws / "CLAUDE.md").is_file() or shutil.which("claude"):
        detected.append("claude")

    if (
        (home / ".cursor").is_dir()
        or (ws / ".cursor").is_dir()
        or (ws / ".cursorrules").is_file()
        or shutil.which("cursor")
    ):
        detected.append("cursor")

    if (
        (home / ".gemini").is_dir()
        or (ws / ".agent").is_dir()
        or (ws / ".agents").is_dir()
        or (ws / "AGENTS.md").is_file()
        or shutil.which("agy")
    ):
        detected.append("antigravity")

    if (
        (home / ".codeium" / "windsurf").is_dir()
        or (ws / ".windsurfrules").is_file()
        or shutil.which("windsurf")
    ):
        detected.append("windsurf")

    code_storage = (
        home / "AppData" / "Roaming" / "Code" / "User" / "globalStorage"  # noqa: 91
        if IS_WINDOWS
        else home / ".config" / "Code" / "User" / "globalStorage"
    )
    if (
        (code_storage / "saoudrizwan.claude-dev").is_dir()
        or (code_storage / "rooveterinaryinc.roo-cline").is_dir()
        or (ws / ".clinerules").is_file()
    ):
        detected.append("cline")

    if (home / ".codex").is_dir() or shutil.which("codex"):
        detected.append("codex")

    if (ws / ".github" / "copilot-instructions.md").is_file() or (ws / ".github").is_dir():
        detected.append("copilot")

    if (
        (home / ".aider.conventions.md").is_file()
        or (ws / ".aider.conventions.md").is_file()
        or shutil.which("aider")
    ):
        detected.append("aider")

    if (home / ".gemini" / "GEMINI.md").is_file() or (ws / "GEMINI.md").is_file() or shutil.which("gemini"):
        detected.append("gemini")

    zed_cfg_dir = (
        home / "AppData" / "Roaming" / "Zed"  # noqa: 91
        if IS_WINDOWS
        else home / ".config" / "zed"
    )
    if zed_cfg_dir.is_dir() or (ws / ".rules").is_file() or shutil.which("zed"):
        detected.append("zed")

    if (home / ".kiro").is_dir() or (ws / ".kiro").is_dir() or shutil.which("kiro"):
        detected.append("kiro")

    return detected


def calc_linter_command(
    workspace: Path | None = None,
    *,
    repo_root: Path | None = None,
    linter_script: Path | None = None,
    format_path_fn: Callable[[Path], str] | None = None,
) -> str:
    root = repo_root or REPO_ROOT
    script_path = linter_script or LINTER_SCRIPT
    fmt_fn = format_path_fn or format_command_path
    if workspace is not None and workspace.resolve() == root.resolve():
        return "uv run --no-project python scripts/ai_linter.py"
    if shutil.which("adt"):
        return "adt lint"
    if shutil.which("ailint"):
        return "ailint"
    if shutil.which("aitools"):
        return "aitools lint"
    script_str = fmt_fn(script_path)
    if shutil.which("uv"):
        return f"uv run --no-project python {script_str}"
    py_bin = "python" if IS_WINDOWS else "python3"
    return f"{py_bin} {script_str}"


def build_instructions(
    frontmatter: str = "",
    workspace: Path | None = None,
    *,
    repo_root: Path | None = None,
    template_path: Path | None = None,
    engineering_path: Path | None = None,
    python_rules_path: Path | None = None,
    calc_cmd_fn: Callable[[Path | None], str] | None = None,
    format_path_fn: Callable[[Path], str] | None = None,
) -> str:
    root = repo_root or REPO_ROOT
    tpl = template_path or TEMPLATE_PATH
    eng = engineering_path or ENGINEERING_PATH
    py_rules = python_rules_path or PYTHON_RULES_PATH
    fmt_fn = format_path_fn or format_command_path
    calc_fn = calc_cmd_fn or calc_linter_command

    template = tpl.read_text(encoding="utf-8")
    linter_cmd = calc_fn(workspace)
    if workspace is not None and workspace.resolve() == root.resolve():
        eng_path = "templates/ENGINEERING_RULES.md"
        py_rules_path = "templates/PYTHON_RULES.md"
    else:
        eng_path = fmt_fn(eng)
        py_rules_path = fmt_fn(py_rules)

    content = template.replace("{{LINTER_COMMAND}}", linter_cmd)
    content = content.replace("{{ENGINEERING_RULES_PATH}}", eng_path)
    content = content.replace("{{PYTHON_RULES_PATH}}", py_rules_path)
    if frontmatter:
        content = frontmatter + content
    return content


def _split_frontmatter(text: str) -> tuple[str, str]:
    match = FRONTMATTER_RE.match(text)
    if match:
        return match.group(1), text[match.end():]
    return "", text


def install_file(dest: Path, content: str, default_action: str = "append", dry_run: bool = False) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)

    action = default_action
    begin_marker = "<!-- BEGIN AI-DEV-TOOLS -->"
    end_marker = "<!-- END AI-DEV-TOOLS -->"
    frontmatter, body = _split_frontmatter(content)
    bounded_body = f"{begin_marker}\n{body.rstrip()}\n{end_marker}"
    full_bounded = f"{frontmatter}{bounded_body}\n"

    if dest.exists():
        if action == "ask":
            if not sys.stdin.isatty():
                action = "append"
            else:
                print(f"\n[!] File already exists: {dest}")  # noqa: 25
                print("    [A] Append to existing file (default)")  # noqa: 25
                print("    [O] Overwrite")  # noqa: 25
                print("    [S] Skip")  # noqa: 25
                choice = input("    Choose action [A/O/S, default A]: ").strip().lower()
                if choice in ("o", "overwrite"):
                    action = "overwrite"
                elif choice in ("s", "skip"):
                    action = "skip"
                else:
                    action = "append"

        if action == "skip":
            print(f"[-] Skipped: {dest}")  # noqa: 25
            return
        if action == "append":
            if dry_run:
                print(f"[DRY-RUN] Would append bounded block to: {dest}")  # noqa: 25
                return
            existing = dest.read_text(encoding="utf-8")
            if begin_marker in existing and end_marker in existing:
                pattern = rf"{re.escape(begin_marker)}.*?{re.escape(end_marker)}"
                updated = re.sub(pattern, lambda _m: bounded_body, existing, count=1, flags=re.DOTALL)
                if not updated.endswith("\n"):
                    updated += "\n"
            elif not existing.strip():
                updated = full_bounded
            elif frontmatter and not _split_frontmatter(existing)[0]:
                updated = f"{frontmatter}{existing.rstrip()}\n\n{bounded_body}\n"
            else:
                updated = f"{existing.rstrip()}\n\n{bounded_body}\n"
            dest.write_text(updated, encoding="utf-8")
            print(f"[+] Appended instructions to: {dest}")  # noqa: 25
            return
        if action == "overwrite":
            if dry_run:
                print(f"[DRY-RUN] Would overwrite: {dest}")  # noqa: 25
                return
            dest.write_text(full_bounded, encoding="utf-8")
            print(f"[+] Overwrote: {dest}")  # noqa: 25
            return
    else:
        if dry_run:
            print(f"[DRY-RUN] Would create: {dest}")  # noqa: 25
            return
        dest.write_text(full_bounded, encoding="utf-8")
        print(f"[+] Created: {dest}")  # noqa: 25


def remove_tool_targets(
    selected_tools: list[str],
    scope: str,
    workspace: Path,
    dry_run: bool = False,
    *,
    home_fn: Callable[[], Path] | None = None,
) -> None:
    tool_defs = get_tool_definitions(workspace, home_fn=home_fn)
    begin_marker = "<!-- BEGIN AI-DEV-TOOLS -->"
    end_marker = "<!-- END AI-DEV-TOOLS -->"

    for tool_key in selected_tools:
        if tool_key not in tool_defs:
            continue
        defn = tool_defs[tool_key]
        targets: list[Path] = []
        if scope in ("global", "both"):
            targets.extend(defn["global_paths"])
        if scope in ("workspace", "both"):
            targets.extend(defn["workspace_paths"])

        for target in targets:
            if not target.is_file():
                continue
            text = target.read_text(encoding="utf-8", errors="replace")
            if begin_marker in text and end_marker in text:
                pattern = rf"\n*{re.escape(begin_marker)}.*?{re.escape(end_marker)}\n*"
                cleaned = re.sub(pattern, "\n\n", text, flags=re.DOTALL)
                _, remaining_body = _split_frontmatter(cleaned.lstrip("\n"))
                if not remaining_body.strip():
                    if dry_run:
                        print(f"[DRY-RUN] Would delete: {target}")  # noqa: 25
                    else:
                        target.unlink()
                        print(f"[OK] Deleted: {target}")  # noqa: 25
                elif dry_run:
                    print(f"[DRY-RUN] Would remove ai-dev-tools block from: {target}")  # noqa: 25
                else:
                    target.write_text(cleaned.strip("\n") + "\n", encoding="utf-8")
                    print(f"[OK] Removed ai-dev-tools block from: {target}")  # noqa: 25


def configure_tools(
    selected_tools: list[str],
    scope: str,
    workspace: Path,
    action: str,
    dry_run: bool = False,
    *,
    build_instructions_fn: Callable[..., str] | None = None,
    home_fn: Callable[[], Path] | None = None,
) -> None:
    tool_defs = get_tool_definitions(workspace, home_fn=home_fn)
    build_fn = build_instructions_fn or build_instructions

    for tool_key in selected_tools:
        if tool_key not in tool_defs:
            print(f"[!] Warning: Unknown tool '{tool_key}' ignored.")  # noqa: 25
            continue

        defn = tool_defs[tool_key]
        print(f"\n>>> Configuring {defn['name']}...")  # noqa: 25

        targets: list[Path] = []
        if scope in ("global", "both"):
            targets.extend(defn["global_paths"])
        if scope in ("workspace", "both"):
            targets.extend(defn["workspace_paths"])

        if not targets:
            if scope == "global" and not defn["global_paths"]:
                print(f"[-] Note: {defn['name']} is workspace-only (configure with --scope workspace).")  # noqa: 25
            else:
                print(f"[-] No target paths configured for {defn['name']} under scope '{scope}'.")  # noqa: 25
            continue

        for target in targets:
            frontmatter = defn["frontmatter"] if target.suffix == ".mdc" else ""
            content = build_fn(frontmatter, workspace=workspace)
            install_file(target, content, default_action=action, dry_run=dry_run)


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
    mcp_script = repo_root / "mcp" / "server.py"
    if not mcp_script.is_file():
        installed_mcp = get_scripts_dir().parent / "mcp" / "server.py"
        if installed_mcp.is_file():
            mcp_script = installed_mcp

    uv_binary = shutil.which("uv")
    if uv_binary and is_repo_checkout():
        resolved_uv = str(Path(uv_binary).resolve())
        base_entry: dict = {
            "command": resolved_uv,
            "args": ["run", "--no-project", "python", str(mcp_script)],
        }
    else:
        server_command = sys.executable or ("python" if IS_WINDOWS else "python3")
        base_entry = {
            "command": server_command,
            "args": [str(mcp_script)],
        }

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
