#!/usr/bin/env python3
"""Configures AI developer tools (Claude, Cursor, Cline, Antigravity, Codex, etc.)
with Developer's unified style rules and automated AST linter instructions.
"""

from __future__ import annotations

import argparse
from pathlib import Path
import subprocess
import sys

if __package__ in (None, ""):
    _pkg_parent = str(Path(__file__).resolve().parent.parent)
    if _pkg_parent not in sys.path:
        sys.path.insert(0, _pkg_parent)

from scripts.configure_plan import (  # noqa: 12
    PlannedAction,
    ask_user_plan_confirmation as _ask_user_plan_confirmation_impl,
    create_setup_plan as _create_setup_plan_impl,
    execute_setup_plan as _execute_setup_plan_impl,
    render_plan_summary,
)
from scripts.configure_registry import (  # noqa: 12
    ENGINEERING_PATH,
    FRONTMATTER_RE,
    LINTER_SCRIPT,
    PYTHON_RULES_PATH,
    REPO_ROOT,
    SKILL_BUNDLES,
    TEMPLATE_PATH,
    _split_frontmatter,
    build_instructions as _build_instructions_impl,
    calc_linter_command as _calc_linter_command_impl,
    configure_mcp_servers as _configure_mcp_servers_impl,
    configure_skills as _configure_skills_impl,
    configure_tools as _configure_tools_impl,
    detect_installed_tools as _detect_installed_tools_impl,
    ensure_custom_linter_config as _ensure_custom_linter_config_impl,
    get_mcp_server_configs as _get_mcp_server_configs_impl,
    get_tool_definitions as _get_tool_definitions_impl,
    install_file,
    remove_tool_targets as _remove_tool_targets_impl,
)
from scripts.paths import get_scripts_dir  # noqa: 12
from scripts.tools_config import generate_default_config, load_tools_config  # noqa: 12
from scripts.utils import format_command_path, get_user_home  # noqa: 12


def get_tool_definitions(workspace: Path | None = None) -> dict[str, dict]:
    return _get_tool_definitions_impl(workspace, home_fn=get_user_home)


def detect_installed_tools(workspace: Path | None = None) -> list[str]:
    return _detect_installed_tools_impl(workspace, home_fn=get_user_home)


def calc_linter_command(workspace: Path | None = None) -> str:
    return _calc_linter_command_impl(
        workspace,
        repo_root=REPO_ROOT,
        linter_script=LINTER_SCRIPT,
        format_path_fn=format_command_path,
    )


def build_instructions(frontmatter: str = "", workspace: Path | None = None, template_path: Path | None = None) -> str:
    return _build_instructions_impl(
        frontmatter,
        workspace=workspace,
        repo_root=REPO_ROOT,
        template_path=template_path or TEMPLATE_PATH,
        engineering_path=ENGINEERING_PATH,
        python_rules_path=PYTHON_RULES_PATH,
        calc_cmd_fn=calc_linter_command,
        format_path_fn=format_command_path,
    )


def remove_tool_targets(selected_tools: list[str], scope: str, workspace: Path, dry_run: bool = False) -> None:
    _remove_tool_targets_impl(selected_tools, scope, workspace, dry_run=dry_run, home_fn=get_user_home)


def configure_tools(
    selected_tools: list[str],
    scope: str,
    workspace: Path,
    action: str,
    dry_run: bool = False,
) -> None:
    _configure_tools_impl(
        selected_tools,
        scope,
        workspace,
        action,
        dry_run=dry_run,
        build_instructions_fn=build_instructions,
        home_fn=get_user_home,
    )


def get_mcp_server_configs(
    repo_root: Path,
    scope: str = "global",
    workspace: Path | None = None,
    tools: list[str] | None = None,
) -> list[tuple[str, Path, dict]]:
    return _get_mcp_server_configs_impl(
        repo_root,
        scope=scope,
        workspace=workspace,
        tools=tools,
        home_fn=get_user_home,
    )


def configure_mcp_servers(
    repo_root: Path,
    scope: str = "global",
    workspace: Path | None = None,
    tools: list[str] | None = None,
    dry_run: bool = False,
    remove: bool = False,
) -> None:
    _configure_mcp_servers_impl(
        repo_root,
        scope=scope,
        workspace=workspace,
        tools=tools,
        dry_run=dry_run,
        remove=remove,
        home_fn=get_user_home,
    )


def configure_skills(
    repo_root: Path,
    scope: str = "global",
    workspace: Path | None = None,
    tools: list[str] | None = None,
    enabled_skills: list[str] | None = None,
    disabled_skills: list[str] | None = None,
    dry_run: bool = False,
    remove: bool = False,
) -> None:
    _configure_skills_impl(
        repo_root,
        scope=scope,
        workspace=workspace,
        tools=tools,
        enabled_skills=enabled_skills,
        disabled_skills=disabled_skills,
        dry_run=dry_run,
        remove=remove,
        home_fn=get_user_home,
    )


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
) -> list[PlannedAction]:
    return _create_setup_plan_impl(
        repo_root=repo_root,
        selected_tools=selected_tools,
        scope=scope,
        workspace=workspace,
        action=action,
        setup_rules=setup_rules,
        setup_mcp=setup_mcp,
        setup_skills=setup_skills,
        skill_targets=skill_targets,
        enabled_skills=enabled_skills,
        disabled_skills=disabled_skills,
        init_custom_config=init_custom_config,
        linter_profile=linter_profile,
        linter_disable=linter_disable,
        linter_enable=linter_enable,
        setup_git_hook=setup_git_hook,
        home_fn=get_user_home,
    )


def ask_user_plan_confirmation(
    plan: list[PlannedAction],
    workspace: Path,
) -> list[PlannedAction]:
    return _ask_user_plan_confirmation_impl(plan, workspace, build_instructions_fn=build_instructions)


def execute_setup_plan(
    plan: list[PlannedAction],
    workspace: Path,
    action: str = "append",
    dry_run: bool = False,
) -> None:
    _execute_setup_plan_impl(
        plan,
        workspace,
        action=action,
        dry_run=dry_run,
        repo_root=REPO_ROOT,
        build_instructions_fn=build_instructions,
    )


def ensure_custom_linter_config(target_root: Path, dry_run: bool = False) -> None:
    _ensure_custom_linter_config_impl(target_root, dry_run=dry_run, repo_root=REPO_ROOT)


def run_interactive_wizard(workspace_override: Path | None = None, dry_run: bool = False) -> None:
    print("=" * 70)
    print("             Developer AI Tools Setup & Configuration Wizard")
    print("=" * 70)
    print("This wizard configures AI assistants (Claude Code, Cursor, Cline,")
    print("Google Antigravity, OpenAI Codex, Windsurf, Copilot, and Aider)")
    print("with unified coding standards, AST linting, MCP tools, and skills.")
    print(f"Repository directory: {REPO_ROOT}")
    print(f"Linter script:        {LINTER_SCRIPT}")

    target_workspace = (workspace_override or Path.cwd()).resolve()
    print(f"Workspace directory:  {target_workspace}\n")

    tool_defs = get_tool_definitions(target_workspace)
    tool_keys = list(tool_defs.keys())

    detected = detect_installed_tools(target_workspace)
    if detected:
        detected_names = [tool_defs[k]["name"] for k in detected if k in tool_defs]
        print(f"[+] Detected AI tools on your system: {', '.join(detected_names)}")
    else:
        print("[i] No existing AI assistant configurations detected.")

    print("\nChoose setup mode:")
    print("  [1] Express Setup (Recommended: auto-detects tools, sets up workspace with Standard profile)")
    print("  [2] Custom Guided Setup (Configure tools, scope, profile, skills, and hooks step-by-step)")
    print("  [3] Diagnostic Health Doctor (Audit installed tools, paths, and skills)")
    print("  [4] Revert / Clean Uninstall (Remove ai-dev-tools rules and settings)")
    print("")

    try:
        mode_input = input("Select mode [1-4, default 1]: ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        print("\n[-] Setup cancelled.")
        return

    if mode_input in ("3", "doctor", "health"):
        print("\n>>> Running Environment Health Doctor...")
        subprocess.run([sys.executable, str(get_scripts_dir() / "doctor.py")])
        return

    if mode_input in ("4", "revert", "uninstall", "remove"):
        print("\n>>> Reverting ai-dev-tools configurations...")
        selected = detected if detected else tool_keys
        remove_tool_targets(selected, "workspace", target_workspace, dry_run=dry_run)
        configure_mcp_servers(REPO_ROOT, "workspace", target_workspace, selected, dry_run=dry_run, remove=True)
        configure_skills(REPO_ROOT, "workspace", target_workspace, tools=selected, dry_run=dry_run, remove=True)
        print("\n[OK] Cleanup complete.")
        return

    if mode_input in ("2", "custom", "guided"):
        print("\nStep 1: Choose AI Tools to Configure")
        print("  0) [ALL] Configure all supported AI tools")
        for index, key in enumerate(tool_keys, 1):
            tag = " [detected]" if key in detected else ""
            print(f"  {index}) {tool_defs[key]['name']} ({key}){tag}")
        print("")

        default_tool_sel = "0" if not detected else ",".join(str(tool_keys.index(k) + 1) for k in detected)
        selection = input(f"Select tools [0-{len(tool_keys)} or comma-separated, default {default_tool_sel}]: ").strip()
        if not selection:
            selected_tools = detected if detected else tool_keys
        elif selection == "0":
            selected_tools = tool_keys
        else:
            selected_tools = []
            for part in selection.split(","):
                part_str = part.strip()
                if part_str.isdigit():
                    num_idx = int(part_str) - 1
                    if 0 <= num_idx < len(tool_keys):
                        selected_tools.append(tool_keys[num_idx])
                elif part_str in tool_defs:
                    selected_tools.append(part_str)
            if not selected_tools:
                selected_tools = detected if detected else tool_keys

        print(f"\n[+] Selected tools: {', '.join(selected_tools)}")

        print("\nStep 2: Choose Configuration Scope")
        print("  1) Workspace (Recommended: applies only to this project directory)")
        print("  2) Global (User profile: applies to all projects on this machine)")
        print("  3) Both (Configures global user profile and this project directory)")
        scope_choice = input("Select scope [1-3, default 1]: ").strip()
        scope_map = {"1": "workspace", "2": "global", "3": "both"}
        chosen_scope = scope_map.get(scope_choice, "workspace")

        if chosen_scope in ("workspace", "both"):
            ws_in = input(f"Target workspace folder [default: {target_workspace}]: ").strip()
            if ws_in:
                target_workspace = Path(ws_in).resolve()

        print("\nStep 3: Choose Linter Rule Profile")
        print("  1) Standard (Recommended: AST safety, dependencies, and secrets with relaxed prose/comment rules)")
        print("  2) Safe (Core safety only: bugs, runtime crashes, hallucinated imports, secrets)")
        print("  3) Strict (All 115 rules active: full AST safety, style, and anti-slop)")
        print("  4) Custom (Specify custom profile name or rule exclusions)")
        prof_choice = input("Select profile [1-4, default 1]: ").strip()

        prof_map = {"1": "standard", "2": "safe", "3": "strict", "4": "custom"}
        chosen_profile = prof_map.get(prof_choice, "standard")
        chosen_disable: list[int] = []

        if chosen_profile == "custom":
            custom_name = input("Custom profile name [default: team]: ").strip() or "team"
            chosen_profile = custom_name
            skips_in = input("Enter rule codes to disable/skip (comma-separated, e.g. 1, 5, 38) [optional]: ").strip()
            if skips_in:
                for part in skips_in.split(","):
                    part_clean = part.strip()
                    if part_clean.isdigit():
                        chosen_disable.append(int(part_clean))

        print("\nStep 4: Choose Agent Skills Bundle")
        print("  1) All Skills (Recommended: 47 agent runbooks for planning, testing, and debugging)")
        print("  2) Core Safety & Testing (smart-test, tdd, exhaustive-testing, lint-and-fix, diagnosing-bugs, deps, sec)")
        print("  3) Architecture & Design (codebase-design, domain-modeling, improve-codebase-architecture, to-spec)")
        print("  4) Context & Optimization (codebase-context, doc-to-markdown, clean-encoding, pack-context)")
        print("  5) None (Skip skills installation)")
        skill_choice = input("Select skill bundle [1-5, default 1]: ").strip()
        skill_map = {"1": "all", "2": "core", "3": "architecture", "4": "context", "5": "none"}
        chosen_bundle = skill_map.get(skill_choice, "all")
        if chosen_bundle == "none":
            setup_skills = False
            enabled_skills = None
        elif chosen_bundle == "all":
            setup_skills = True
            enabled_skills = None
        else:
            setup_skills = True
            enabled_skills = SKILL_BUNDLES.get(chosen_bundle, None)

        print("\nStep 5: Choose Components to Configure")
        rules_in = input("  Install instruction rules (coding guidelines and linter commands)? [Y/n, default Y]: ").strip().lower()
        setup_rules = rules_in not in ("n", "no")

        mcp_in = input("  Configure Model Context Protocol (MCP) server for selected tools? [Y/n, default Y]: ").strip().lower()
        setup_mcp = mcp_in not in ("n", "no")

        has_git = (target_workspace / ".git").is_dir()
        if has_git:
            hook_in = input("  Install Git pre-commit hook to verify staged changes with linter? [Y/n, default Y]: ").strip().lower()
            setup_hook = hook_in not in ("n", "no")
        else:
            setup_hook = False

        plan = create_setup_plan(
            repo_root=REPO_ROOT,
            selected_tools=selected_tools,
            scope=chosen_scope,
            workspace=target_workspace,
            setup_rules=setup_rules,
            setup_mcp=setup_mcp,
            setup_skills=setup_skills,
            enabled_skills=enabled_skills,
            linter_profile=chosen_profile,
            linter_disable=chosen_disable,
            setup_git_hook=setup_hook,
        )

    else:
        selected_tools = detected if detected else tool_keys
        has_git = (target_workspace / ".git").is_dir()
        plan = create_setup_plan(
            repo_root=REPO_ROOT,
            selected_tools=selected_tools,
            scope="workspace",
            workspace=target_workspace,
            setup_rules=True,
            setup_mcp=True,
            setup_skills=True,
            linter_profile="standard",
            setup_git_hook=has_git,
        )

    approved = ask_user_plan_confirmation(plan, target_workspace)
    if approved:
        print("\n>>> Applying approved configuration actions...")
        execute_setup_plan(approved, target_workspace, action="append", dry_run=dry_run)
        print("\nSetup finished. Selected AI tools configured successfully.")


def interactive_menu() -> tuple[list[str], str, Path, bool]:
    tool_defs = get_tool_definitions()
    tool_keys = list(tool_defs.keys())
    return tool_keys, "global", Path.cwd(), True


def main() -> None:
    parser = argparse.ArgumentParser(description="Configure Developer's AI development tools across platforms.")
    parser.add_argument(
        "--tools",
        help="Comma-separated list of tools (claude, cursor, cline, antigravity, codex, windsurf, copilot, aider, all)",
    )
    parser.add_argument(
        "--scope",
        choices=["global", "workspace", "both"],
        default="global",
        help="Installation scope: global user profile, workspace project, or both.",
    )
    parser.add_argument(
        "--workspace",
        type=Path,
        default=Path.cwd(),
        help="Path to workspace root (used when scope is workspace or both).",
    )
    parser.add_argument(
        "--action",
        choices=["ask", "overwrite", "append", "skip"],
        default="append",
        help="Action when a destination file already exists (default: append).",
    )
    parser.add_argument(
        "-y",
        "--yes",
        action="store_true",
        help="Automatically approve all planned actions without interactive prompts.",
    )
    parser.add_argument(
        "--quick",
        action="store_true",
        help="Quick express configuration using auto-detected tools and standard profile.",
    )
    parser.add_argument(
        "--hooks",
        action="store_true",
        help="Install git pre-commit hook to lint staged files before commit.",
    )
    parser.add_argument(
        "--skill-bundle",
        choices=["all", "core", "architecture", "context", "workflow"],
        help="Install a predefined bundle of agent skills.",
    )
    parser.add_argument(
        "--no-mcp",
        action="store_true",
        help="Skip automatic configuration of Model Context Protocol (MCP) servers.",
    )
    parser.add_argument(
        "--no-skills",
        action="store_true",
        help="Skip automatic installation of agent skills.",
    )
    parser.add_argument(
        "--skills-tools",
        help="Comma-separated tools for skill installation (antigravity, claude, cursor, windsurf, cline, codex, all)",
    )
    parser.add_argument(
        "--skills",
        help="Comma-separated whitelist of skills to install (e.g. lint-and-fix,smart-test)",
    )
    parser.add_argument(
        "--exclude-skills",
        help="Comma-separated blacklist of skills to exclude (e.g. doc-to-markdown)",
    )
    parser.add_argument(
        "--init-config",
        action="store_true",
        help="Generate default .aitools.toml configuration file in workspace.",
    )
    parser.add_argument(
        "--profile",
        choices=["strict", "standard", "safe", "minimal"],
        help="Linter rule profile to configure in .aitools.toml (default: strict).",
    )
    parser.add_argument(
        "--disable-rules",
        help="Comma-separated rule codes to disable in .aitools.toml (e.g. 1,5,38).",
    )
    parser.add_argument(
        "--enable-rules",
        help="Comma-separated rule codes to enable in .aitools.toml (e.g. 11,25).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview actions without modifying files.",
    )
    parser.add_argument(
        "--remove",
        action="store_true",
        help="Remove configured rules and MCP servers for selected tools.",
    )
    args = parser.parse_args()

    if args.init_config:
        target_cfg = args.workspace / ".aitools.toml"
        if args.dry_run:
            print(f"[DRY-RUN] Would generate default configuration: {target_cfg}")
        else:
            target_cfg.write_text(generate_default_config(), encoding="utf-8")
            print(f"[OK] Generated default configuration: {target_cfg}")
        ensure_custom_linter_config(args.workspace, dry_run=args.dry_run)
        return

    loaded_cfg = load_tools_config(args.workspace)
    tool_defs = get_tool_definitions(args.workspace)

    if not args.tools and not args.quick and len(sys.argv) == 1:
        run_interactive_wizard(workspace_override=args.workspace, dry_run=args.dry_run)
        return

    if args.quick:
        detected_tools = detect_installed_tools(args.workspace)
        selected = detected_tools if detected_tools else list(tool_defs.keys())
        scope = "workspace"
        profile = args.profile or "standard"
        setup_hook = (args.workspace / ".git").is_dir() or args.hooks
        plan = create_setup_plan(
            repo_root=REPO_ROOT,
            selected_tools=selected,
            scope=scope,
            workspace=args.workspace,
            action=args.action,
            setup_rules=True,
            setup_mcp=not args.no_mcp,
            setup_skills=not args.no_skills,
            init_custom_config=True,
            linter_profile=profile,
            setup_git_hook=setup_hook,
        )
        approved = plan
        print("\n>>> Applying express configuration actions...")
        execute_setup_plan(approved, args.workspace, action=args.action, dry_run=args.dry_run)
        print("\n[OK] Express setup complete. AI tools configured successfully.")
        return

    tools_arg = args.tools or "all"
    if tools_arg.strip().lower() == "all":
        selected = list(tool_defs.keys())
    else:
        selected = [tool.strip().lower() for tool in tools_arg.split(",") if tool.strip()]

    skill_targets = [item.strip().lower() for item in args.skills_tools.split(",")] if args.skills_tools else loaded_cfg.skill_targets
    if "all" in skill_targets:
        skill_targets = ["antigravity", "claude", "cursor", "windsurf", "cline", "codex"]

    if args.skill_bundle and args.skill_bundle in SKILL_BUNDLES:
        bundle_skills = SKILL_BUNDLES[args.skill_bundle]
        enabled_skills = bundle_skills if bundle_skills else None
    else:
        enabled_skills = [name.strip() for name in args.skills.split(",")] if args.skills else loaded_cfg.enabled_skills

    disabled_skills = [name.strip() for name in args.exclude_skills.split(",")] if args.exclude_skills else loaded_cfg.disabled_skills

    if args.remove:
        remove_tool_targets(selected, args.scope, args.workspace, dry_run=args.dry_run)
        configure_mcp_servers(REPO_ROOT, args.scope, args.workspace, selected, dry_run=args.dry_run, remove=True)
        if not args.no_skills:
            configure_skills(
                REPO_ROOT,
                args.scope,
                args.workspace,
                tools=skill_targets,
                enabled_skills=enabled_skills,
                disabled_skills=disabled_skills,
                dry_run=args.dry_run,
                remove=True,
            )
        return

    disable_rules = (
        [int(c.strip()) for c in args.disable_rules.split(",") if c.strip().isdigit()]
        if args.disable_rules
        else None
    )
    enable_rules = (
        [int(c.strip()) for c in args.enable_rules.split(",") if c.strip().isdigit()]
        if args.enable_rules
        else None
    )

    plan = create_setup_plan(
        repo_root=REPO_ROOT,
        selected_tools=selected,
        scope=args.scope,
        workspace=args.workspace,
        action=args.action,
        setup_rules=True,
        setup_mcp=not args.no_mcp,
        setup_skills=not args.no_skills,
        skill_targets=skill_targets,
        enabled_skills=enabled_skills,
        disabled_skills=disabled_skills,
        init_custom_config=True,
        linter_profile=args.profile,
        linter_disable=disable_rules,
        linter_enable=enable_rules,
        setup_git_hook=args.hooks,
    )

    if not args.yes and sys.stdin.isatty():
        approved = ask_user_plan_confirmation(plan, args.workspace)
    else:
        approved = plan

    if approved:
        print("\n>>> Applying approved configuration actions...")
        execute_setup_plan(approved, args.workspace, action=args.action, dry_run=args.dry_run)
        print("\nConfiguration finished! All AI tools reference:")
        print(f"  Linter: {LINTER_SCRIPT}")
        print(f"  Rules:  {ENGINEERING_PATH}")


if __name__ == "__main__":
    main()
