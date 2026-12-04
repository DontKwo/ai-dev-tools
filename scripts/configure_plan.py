"""Transactional setup planning, summary preview, confirmation, and execution."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
import json
from pathlib import Path
import shutil
import sys

from scripts.configure_registry import (
    REPO_ROOT,
    build_instructions,
    get_mcp_server_configs,
    get_tool_definitions,
    install_file,
)
import scripts.install_hooks as install_hooks
from scripts.skills_manager import get_tool_skill_dirs, install_single_skill
from scripts.tools_config import load_tools_config, save_tools_config
from scripts.utils import get_user_home


@dataclass
class PlannedAction:
    category: str
    title: str
    description: str
    target_path: Path
    action_type: str
    tool_key: str = ""
    metadata: dict = field(default_factory=dict)


def create_setup_plan(
    repo_root: Path,
    selected_tools: list[str],
    scope: str,
    workspace: Path,
    action: str = "append",
    setup_rules: bool = True,
    setup_mcp: bool = True,
    setup_skills: bool = True,
    skill_targets: list[str] | None = None,
    enabled_skills: list[str] | None = None,
    disabled_skills: list[str] | None = None,
    init_custom_config: bool = True,
    linter_profile: str | None = None,
    linter_disable: list[int] | None = None,
    linter_enable: list[int] | None = None,
    setup_git_hook: bool = False,
    *,
    home_fn: Callable[[], Path] | None = None,
) -> list[PlannedAction]:
    plan: list[PlannedAction] = []
    tool_defs = get_tool_definitions(workspace, home_fn=home_fn)

    if setup_rules:
        for tool_key in selected_tools:
            if tool_key not in tool_defs:
                continue
            tool_def = tool_defs[tool_key]
            targets: list[Path] = []
            if scope in ("global", "both"):
                targets.extend(tool_def["global_paths"])
            if scope in ("workspace", "both"):
                targets.extend(tool_def["workspace_paths"])

            for target in targets:
                frontmatter = tool_def["frontmatter"] if target.suffix == ".mdc" else ""
                if target.exists():
                    text = target.read_text(encoding="utf-8", errors="replace")
                    if "<!-- BEGIN AI-DEV-TOOLS -->" in text:
                        action_type = "update"
                        desc = f"Update existing ai-dev-tools rules block in {target}"
                    else:
                        action_type = "append"
                        desc = f"Append ai-dev-tools rules block to existing file at {target}"
                else:
                    action_type = "create"
                    desc = f"Create new rules file at {target}"

                plan.append(
                    PlannedAction(
                        category="rule",
                        title=f"{tool_def['name']} Rules",
                        description=desc,
                        target_path=target,
                        action_type=action_type,
                        tool_key=tool_key,
                        metadata={"frontmatter": frontmatter, "default_action": action},
                    )
                )

    if setup_mcp:
        mcp_configs = get_mcp_server_configs(
            repo_root,
            scope=scope,
            workspace=workspace,
            tools=selected_tools,
            home_fn=home_fn,
        )
        for client_name, target_path, entry_dict in mcp_configs:
            action_type = "update" if target_path.exists() else "create"
            desc = f"Register 'ai-dev-tools' MCP server in {client_name} ({target_path})"
            plan.append(
                PlannedAction(
                    category="mcp",
                    title=f"MCP Server: {client_name}",
                    description=desc,
                    target_path=target_path,
                    action_type=action_type,
                    metadata={"name": client_name, "entry": entry_dict},
                )
            )

    if setup_skills:
        source_skills = repo_root / "skills"
        if source_skills.is_dir():
            home_dir = (home_fn or get_user_home)()
            active_skill_tools = (
                skill_targets
                if skill_targets is not None
                else [tk for tk in selected_tools if tk in ("antigravity", "claude", "cursor", "windsurf", "cline", "codex")]
            )
            tool_dirs = get_tool_skill_dirs(home_dir, workspace, scope=scope)

            available_skill_names = [
                skill_dir.name
                for skill_dir in source_skills.iterdir()
                if skill_dir.is_dir()
                and (not enabled_skills or skill_dir.name in enabled_skills)
                and (not disabled_skills or skill_dir.name not in disabled_skills)
            ]
            skills_count = len(available_skill_names)

            for tool_name in active_skill_tools:
                if tool_name in tool_dirs:
                    for dest_path in tool_dirs[tool_name]:
                        desc = f"Install {skills_count} agent skill runbooks into {dest_path}"
                        plan.append(
                            PlannedAction(
                                category="skill",
                                title=f"Agent Skills ({tool_name})",
                                description=desc,
                                target_path=dest_path,
                                action_type="copy",
                                tool_key=tool_name,
                                metadata={
                                    "enabled_skills": enabled_skills,
                                    "disabled_skills": disabled_skills,
                                    "skill_count": skills_count,
                                },
                            )
                        )

    if init_custom_config:
        custom_cfg_path = workspace / "linter_custom.yaml"
        example_cfg_path = repo_root / "linter_custom.example.yaml"
        if not custom_cfg_path.exists() and example_cfg_path.is_file():
            desc = f"Initialize custom linter config at {custom_cfg_path} from template"
            plan.append(
                PlannedAction(
                    category="config",
                    title="Custom Linter Config",
                    description=desc,
                    target_path=custom_cfg_path,
                    action_type="create",
                    metadata={"example_path": example_cfg_path},
                )
            )

    if linter_profile:
        config_target = workspace / ".aitools.toml"
        desc = f"Configure linter profile '{linter_profile}' in {config_target}"
        action_type = "update" if config_target.exists() else "create"
        plan.append(
            PlannedAction(
                category="config",
                title=f"Linter Profile ({linter_profile.title()})",
                description=desc,
                target_path=config_target,
                action_type=action_type,
                metadata={
                    "profile": linter_profile,
                    "disable": linter_disable or [],
                    "enable": linter_enable or [],
                },
            )
        )

    if setup_git_hook:
        git_dir = workspace / ".git"
        if git_dir.is_dir():
            hook_target = git_dir / "hooks" / "pre-commit"
            action_type = "update" if hook_target.exists() else "create"
            desc = f"Install git pre-commit hook to verify staged changes with linter in {hook_target}"
            plan.append(
                PlannedAction(
                    category="git-hook",
                    title="Git Pre-Commit Hook",
                    description=desc,
                    target_path=hook_target,
                    action_type=action_type,
                )
            )

    return plan


def render_plan_summary(plan: list[PlannedAction]) -> str:
    if not plan:
        return "No configuration actions planned."

    lines: list[str] = [
        "=" * 70,
        "                         AI-DEV-TOOLS SETUP PLAN",
        "=" * 70,
        "ai-dev-tools will configure the following components for your AI assistants:",
        "",
    ]

    by_category: dict[str, list[PlannedAction]] = {}
    for planned_action in plan:
        by_category.setdefault(planned_action.category, []).append(planned_action)

    category_labels = {
        "rule": "1. Instruction Rules (Coding Guidelines and Linter Commands)",
        "mcp": "2. Model Context Protocol (MCP) Server Registrations",
        "skill": "3. Agent Skills (Workflow Runbooks)",
        "config": "4. Custom Project Configuration",
        "git-hook": "5. Git Pre-Commit Hooks",
    }

    action_index = 1
    for category_key in ("rule", "mcp", "skill", "config", "git-hook"):
        category_items = by_category.get(category_key, [])
        if not category_items:
            continue
        lines.append(f"[{category_labels.get(category_key, category_key)}]")
        for planned_action in category_items:
            lines.append(f"  {action_index}. {planned_action.title}")
            lines.append(f"     Action: {planned_action.description}")
            action_index += 1
        lines.append("")

    lines.append("=" * 70)
    return "\n".join(lines)


def ask_user_plan_confirmation(
    plan: list[PlannedAction],
    workspace: Path,
    *,
    build_instructions_fn: Callable[..., str] | None = None,
) -> list[PlannedAction]:
    build_fn = build_instructions_fn or build_instructions
    if not plan:
        print("\n[OK] Everything is already configured. No actions needed.")  # noqa: 25
        return []

    print("\n" + render_plan_summary(plan))  # noqa: 25
    print("\nHow would you like to proceed?")  # noqa: 25
    print("  [A] Approve all actions and proceed")  # noqa: 25
    print("  [I] Review and approve or reject each item individually")  # noqa: 25
    print("  [C] Cancel setup and make no changes")  # noqa: 25

    try:
        user_choice = input("\nSelect an option [A/I/C, default A]: ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        print("\n[-] Setup cancelled.")  # noqa: 25
        return []

    if user_choice in ("c", "cancel", "q", "quit"):
        print("\n[-] Setup cancelled. No files or settings were modified.")  # noqa: 25
        return []

    if user_choice in ("i", "individual", "review"):
        print("\n--- Reviewing Individual Actions ---")  # noqa: 25
        approved_items: list[PlannedAction] = []
        for index, planned_action in enumerate(plan, 1):
            print(f"\n[{index}/{len(plan)}] {planned_action.title}")  # noqa: 25
            print(f"      Action: {planned_action.description}")  # noqa: 25
            print(f"      Target: {planned_action.target_path}")  # noqa: 25

            while True:
                try:
                    response_text = (
                        input("      Approve this action? [Y/n/v(iew preview), default Y]: ")
                        .strip()
                        .lower()
                    )
                except (EOFError, KeyboardInterrupt):
                    print("\n[-] Individual review aborted. No changes applied.")  # noqa: 25
                    return []

                if response_text in ("v", "view", "preview"):
                    if planned_action.category == "rule":
                        frontmatter = planned_action.metadata.get("frontmatter", "")
                        preview_content = build_fn(frontmatter, workspace=workspace)
                        preview_lines = preview_content.splitlines()[:12]
                        print("\n      --- Content Preview (first 12 lines) ---")  # noqa: 25
                        for line_text in preview_lines:
                            print(f"      | {line_text}")  # noqa: 25
                        print("      ----------------------------------------\n")  # noqa: 25
                    elif planned_action.category == "mcp":
                        entry_json = json.dumps(planned_action.metadata.get("entry", {}), indent=2)
                        print(f"\n      --- MCP Entry Preview ---\n{entry_json}\n      -------------------------\n")  # noqa: 25
                    else:
                        print(f"\n      --- Preview ---\n      {planned_action.description}\n      ---------------\n")  # noqa: 25
                    continue
                elif response_text in ("n", "no", "reject", "skip"):
                    print(f"      [-] Rejected: {planned_action.title}")  # noqa: 25
                    break
                else:
                    print(f"      [+] Approved: {planned_action.title}")  # noqa: 25
                    approved_items.append(planned_action)
                    break

        print(f"\nReview complete: {len(approved_items)} approved, {len(plan) - len(approved_items)} rejected.")  # noqa: 25
        if not approved_items:
            print("[-] No actions approved. Exiting without making changes.")  # noqa: 25
            return []

        try:
            proceed_resp = (
                input(f"\nProceed with applying the {len(approved_items)} approved action(s)? [Y/n, default Y]: ")
                .strip()
                .lower()
            )
        except (EOFError, KeyboardInterrupt):
            print("\n[-] Setup cancelled.")  # noqa: 25
            return []

        if proceed_resp in ("n", "no"):
            print("[-] Cancelled by user. No changes applied.")  # noqa: 25
            return []

        return approved_items

    return plan


def execute_setup_plan(
    plan: list[PlannedAction],
    workspace: Path,
    action: str = "append",
    dry_run: bool = False,
    *,
    repo_root: Path | None = None,
    build_instructions_fn: Callable[..., str] | None = None,
) -> None:
    if not plan:
        return

    build_fn = build_instructions_fn or build_instructions
    source_skills = (repo_root or REPO_ROOT) / "skills"
    for planned_action in plan:
        if planned_action.category == "rule":
            frontmatter = planned_action.metadata.get("frontmatter", "")
            content = build_fn(frontmatter, workspace=workspace)
            install_file(planned_action.target_path, content, default_action=action, dry_run=dry_run)

        elif planned_action.category == "mcp":
            target_path = planned_action.target_path
            client_name = planned_action.metadata.get("name", "MCP Client")
            entry_dict = planned_action.metadata.get("entry", {})
            if dry_run:
                print(f"[DRY-RUN] Would configure MCP for {client_name} -> {target_path}")  # noqa: 25
                continue
            try:
                target_path.parent.mkdir(parents=True, exist_ok=True)
                existing_data: dict = {}
                if target_path.is_file():
                    try:
                        existing_data = json.loads(target_path.read_text(encoding="utf-8"))
                    except Exception as err:
                        print(f"[!] Warning: Could not parse {target_path} as valid JSON ({err}). Skipping.")  # noqa: 25
                        continue
                    try:
                        backup_path = target_path.with_suffix(target_path.suffix + ".bak")
                        backup_path.write_bytes(target_path.read_bytes())
                    except OSError:
                        backup_path = None
                if "mcpServers" not in existing_data or not isinstance(existing_data["mcpServers"], dict):
                    existing_data["mcpServers"] = {}
                existing_data["mcpServers"]["ai-dev-tools"] = entry_dict
                target_path.write_text(json.dumps(existing_data, indent=2), encoding="utf-8")
                print(f"[OK] Configured MCP server for {client_name} -> {target_path}")  # noqa: 25
            except OSError as exc:
                print(f"[!] Note: Could not configure MCP for {client_name} ({exc})")  # noqa: 25

        elif planned_action.category == "skill":
            dest_root = planned_action.target_path
            tool_name = planned_action.tool_key
            enabled_skills = planned_action.metadata.get("enabled_skills")
            disabled_skills = planned_action.metadata.get("disabled_skills")
            if source_skills.is_dir():
                for skill_dir in source_skills.iterdir():
                    if not skill_dir.is_dir():
                        continue
                    skill_name = skill_dir.name
                    if enabled_skills and skill_name not in enabled_skills:
                        continue
                    if disabled_skills and skill_name in disabled_skills:
                        continue
                    target_dir = dest_root / skill_name
                    if dry_run:
                        print(f"[DRY-RUN] Would install skill {skill_name} ({tool_name}) -> {target_dir}")  # noqa: 25
                        continue
                    install_single_skill(skill_dir, dest_root)
                if not dry_run:
                    print(f"[OK] Installed skills for {tool_name} -> {dest_root}")  # noqa: 25

        elif planned_action.category == "config":
            example_path = planned_action.metadata.get("example_path")
            target_path = planned_action.target_path
            profile_name = planned_action.metadata.get("profile")
            if dry_run:
                print(f"[DRY-RUN] Would configure {planned_action.title}: {target_path}")  # noqa: 25
                continue
            if profile_name:
                cfg = load_tools_config(target_path)
                cfg.linter_profile = profile_name
                if "disable" in planned_action.metadata:
                    cfg.linter_disable = planned_action.metadata["disable"]
                if "enable" in planned_action.metadata:
                    cfg.linter_enable = planned_action.metadata["enable"]
                save_tools_config(target_path, cfg)
                print(f"[OK] Configured linter profile '{profile_name}': {target_path}")  # noqa: 25
            elif example_path and Path(example_path).is_file() and not target_path.exists():
                shutil.copy2(example_path, target_path)
                print(f"[OK] Initialized custom linter config: {target_path}")  # noqa: 25

        elif planned_action.category == "git-hook":
            if dry_run:
                print(f"[DRY-RUN] Would install git pre-commit hook in: {workspace}")  # noqa: 25
                continue
            hooks_mod = sys.modules.get("install_hooks") or install_hooks
            hooks_mod.install_hook(workspace, action=action)
