"""Applies declarative YAML configuration to setup AI tools, skills, and hooks."""

from __future__ import annotations

import argparse
import difflib
import json
import os
import re
import shutil
import sys
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from adt.paths import get_package_root, get_resource_path
from adt.sync.configure import (
    SKILL_BUNDLES,
    _split_frontmatter,
    build_instructions,
    configure_mcp_servers,
    configure_skills,
    get_tool_definitions,
)
from adt.sync.install_hooks import install_hook, uninstall_hook
from adt.tools_config import BUILTIN_PROFILES
from adt.utils import get_user_home
from adt.yaml_utils import load_yaml_file, validate_config_schema

from adt.sync.apply_planner import build_plan_from_config, calculate_planned_content, detect_workspace_integrations, format_plan_preview
from adt.sync.apply_safety import (
    BEGIN_MARKER,
    END_MARKER,
    REPO_ROOT,
    STATE_MANIFEST_FILE,
    ConfigExecutionPlan,
    RuleActionItem,
    _record_manifest_path,
    _resolve_manifest_path,
    atomic_write_text,
    create_safe_backup,
    validate_workspace_path,
)

def execute_plan(plan: ConfigExecutionPlan, dry_run: bool = False) -> tuple[int, int]:
    workspace_directory = Path(plan.workspace_path)
    user_home = get_user_home()
    success_count = 0
    failure_count = 0
    recorded_files: list[dict[str, Any]] = []

    print(f"\n>>> Applying AI-Dev-Tools Configuration ({'DRY-RUN' if dry_run else 'LIVE'})...")

    for item in plan.rule_actions:
        target_file = Path(item.target_path)
        try:
            if plan.scope == "workspace":
                validate_workspace_path(target_file, workspace_directory)
            else:
                try:
                    validate_workspace_path(target_file, workspace_directory)
                except ValueError:
                    validate_workspace_path(target_file, user_home)

            if item.file_exists and item.action_type == "skip":
                print(f"[-] Skipped existing file: {target_file}")
                recorded_files.append(
                    {
                        "path": _record_manifest_path(target_file, workspace_directory),
                        "action": "skipped",
                        "backup_path": None,
                        "owned_markers": False,
                    }
                )
                success_count += 1
                continue

            backup_path_str: str | None = None
            if item.file_exists and item.action_type == "overwrite" and not dry_run:
                backup_dest = create_safe_backup(target_file)
                backup_path_str = _record_manifest_path(backup_dest, workspace_directory)
                print(f"[BACKUP] Created collision-safe backup: {backup_dest}")

            if dry_run:
                action_label = "create" if not item.file_exists else item.action_type
                print(f"[DRY-RUN] Would {action_label}: {target_file}")
            else:
                atomic_write_text(target_file, item.planned_content)
                print(f"[+] Wrote instructions to: {target_file}")

            recorded_files.append(
                {
                    "path": _record_manifest_path(target_file, workspace_directory),
                    "action": "created" if not item.file_exists else item.action_type,
                    "backup_path": backup_path_str,
                    "owned_markers": True,
                }
            )
            success_count += 1
        except Exception as exc:
            sys.stderr.write(f"[ERROR] Failed to write {target_file}: {exc}\n")
            failure_count += 1

    if plan.mcp_enabled:
        try:
            configure_mcp_servers(REPO_ROOT, scope=plan.scope, workspace=workspace_directory, dry_run=dry_run)
            success_count += 1
        except Exception as exc:
            sys.stderr.write(f"[ERROR] Failed to configure MCP servers: {exc}\n")
            failure_count += 1

    if plan.skills_enabled and plan.skill_bundle.strip().lower() != "none":
        try:
            chosen_bundle_skills = SKILL_BUNDLES.get(plan.skill_bundle, None) if plan.skill_bundle != "all" else None
            configure_skills(
                REPO_ROOT,
                scope=plan.scope,
                workspace=workspace_directory,
                dry_run=dry_run,
                enabled_skills=chosen_bundle_skills,
            )
            success_count += 1
        except Exception as exc:
            sys.stderr.write(f"[ERROR] Failed to configure skills: {exc}\n")
            failure_count += 1

    if plan.git_hook_enabled:
        try:
            if not dry_run:
                install_hook(workspace_directory, action="append")
            else:
                print(f"[DRY-RUN] Would install git pre-commit hook in {workspace_directory}")
            success_count += 1
        except Exception as exc:
            sys.stderr.write(f"[ERROR] Failed to configure git pre-commit hook: {exc}\n")
            failure_count += 1

    if not dry_run and failure_count == 0:
        manifest_data = {
            "schema_version": 1,
            "applied_at": datetime.now(timezone.utc).isoformat(),
            "workspace_path": str(workspace_directory),
            "scope": plan.scope,
            "write_mode": plan.write_mode,
            "profile_name": plan.profile_name,
            "files": recorded_files,
            "skills_enabled": plan.skills_enabled,
            "skill_bundle": plan.skill_bundle,
            "mcp_enabled": plan.mcp_enabled,
            "git_hook_enabled": plan.git_hook_enabled,
        }
        manifest_path = workspace_directory / STATE_MANIFEST_FILE
        try:
            atomic_write_text(manifest_path, json.dumps(manifest_data, indent=2))
        except OSError as manifest_err:
            _ = manifest_err

    return success_count, failure_count


def uninstall_configuration(
    workspace_dir: Path,
    restore_backups: bool = True,
    dry_run: bool = False,
) -> tuple[int, int]:
    resolved_workspace = workspace_dir.resolve()
    manifest_path = resolved_workspace / STATE_MANIFEST_FILE
    success_count = 0
    failure_count = 0

    print(f"\n>>> Uninstalling AI-Dev-Tools Configuration ({'DRY-RUN' if dry_run else 'LIVE'})...")

    files_to_process: list[dict[str, Any]] = []
    manifest_dict: dict[str, Any] = {}
    if manifest_path.is_file():
        try:
            loaded = json.loads(manifest_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                manifest_dict = loaded
                files_to_process = list(manifest_dict.get("files", []))
        except (OSError, json.JSONDecodeError, ValueError, TypeError):
            files_to_process = []

    uninstall_scope = str(manifest_dict.get("scope", "workspace")).lower()
    if uninstall_scope not in ("workspace", "global", "both"):
        uninstall_scope = "workspace"
    allow_home = uninstall_scope in ("global", "both")

    if not files_to_process:
        all_defs = get_tool_definitions(resolved_workspace)
        for defn in all_defs.values():
            for target_path in defn["workspace_paths"]:
                if target_path.exists():
                    files_to_process.append({"path": str(target_path.relative_to(resolved_workspace))})

    for file_record in reversed(files_to_process):
        relative_path = file_record.get("path", "")
        if not relative_path:
            continue
        try:
            target_path = _resolve_manifest_path(relative_path, resolved_workspace, allow_home=allow_home)
        except ValueError as sec_err:
            sys.stderr.write(f"[ERROR] {sec_err}\n")
            failure_count += 1
            continue
        if not target_path.exists():
            continue

        try:
            backup_rel = file_record.get("backup_path")
            backup_file = (
                _resolve_manifest_path(backup_rel, resolved_workspace, allow_home=allow_home)
                if backup_rel
                else None
            )

            if restore_backups and backup_file and backup_file.is_file():
                if dry_run:
                    print(f"[DRY-RUN] Would restore backup {backup_file} -> {target_path}")
                else:
                    shutil.copy2(backup_file, target_path)
                    backup_file.unlink()
                    print(f"[OK] Restored backup: {target_path}")
                success_count += 1
                continue

            current_text = target_path.read_text(encoding="utf-8", errors="replace")
            if BEGIN_MARKER in current_text and END_MARKER in current_text:
                pattern = rf"\n*{re.escape(BEGIN_MARKER)}.*?{re.escape(END_MARKER)}\n*"
                cleaned_text = re.sub(pattern, "\n\n", current_text, flags=re.DOTALL)
                _, remaining_body = _split_frontmatter(cleaned_text.lstrip("\n"))
                if not remaining_body.strip():
                    if dry_run:
                        print(f"[DRY-RUN] Would remove owned instruction file: {target_path}")
                    else:
                        target_path.unlink()
                        print(f"[OK] Removed owned instruction file: {target_path}")
                else:
                    if dry_run:
                        print(f"[DRY-RUN] Would excise owned block from: {target_path}")
                    else:
                        atomic_write_text(target_path, cleaned_text.strip() + "\n")
                        print(f"[OK] Excised owned block from: {target_path}")
                success_count += 1
            else:
                print(f"[-] No owned block found in: {target_path}")
        except Exception as exc:
            sys.stderr.write(f"[ERROR] Failed to clean {target_path}: {exc}\n")
            failure_count += 1

    if manifest_dict.get("mcp_enabled", True):
        try:
            configure_mcp_servers(REPO_ROOT, scope=uninstall_scope, workspace=resolved_workspace, dry_run=dry_run, remove=True)
            success_count += 1
        except Exception as exc:
            sys.stderr.write(f"[ERROR] Failed to remove MCP servers: {exc}\n")
            failure_count += 1

    try:
        configure_skills(REPO_ROOT, scope=uninstall_scope, workspace=resolved_workspace, dry_run=dry_run, remove=True)
        success_count += 1
    except Exception as exc:
        sys.stderr.write(f"[ERROR] Failed to remove skills: {exc}\n")
        failure_count += 1

    try:
        if not dry_run:
            uninstall_hook(resolved_workspace)
        else:
            print(f"[DRY-RUN] Would uninstall git pre-commit hook from {resolved_workspace}")
        success_count += 1
    except Exception as exc:
        sys.stderr.write(f"[ERROR] Failed to uninstall git hook: {exc}\n")
        failure_count += 1

    if not dry_run and manifest_path.is_file():
        try:
            manifest_path.unlink()
        except OSError as unlink_err:
            _ = unlink_err

    return success_count, failure_count


def parse_cli_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Apply YAML configuration for AI assistants, linter rules, skills, and hooks."
    )
    parser.add_argument(
        "--config",
        "-c",
        type=Path,
        default=get_resource_path("config.yaml"),
        help="Path to YAML configuration file (default: config.yaml)",
    )
    parser.add_argument(
        "--workspace",
        "-w",
        type=Path,
        default=Path.cwd(),
        help="Target workspace directory (default: current directory)",
    )
    parser.add_argument(
        "--dry-run",
        "-d",
        action="store_true",
        help="Preview changes and display data loss risks without writing files",
    )
    parser.add_argument(
        "--diff",
        action="store_true",
        help="Display detailed unified diffs for every affected file in plan preview",
    )
    parser.add_argument(
        "--detect",
        action="store_true",
        help="Detect existing workspace tool configurations and apply only relevant tools",
    )
    parser.add_argument(
        "--uninstall",
        action="store_true",
        help="Cleanly remove ai-dev-tools instructions, skills, hooks, and restore backups",
    )
    parser.add_argument(
        "--restore-backups",
        action="store_true",
        default=True,
        help="Restore original backups (.bak) during uninstall if available (default: True)",
    )
    parser.add_argument(
        "--write-mode",
        "-m",
        choices=["append", "overwrite", "skip"],
        default=None,
        help="Override file write mode ('append', 'overwrite', 'skip')",
    )
    parser.add_argument(
        "--tools",
        "-t",
        type=str,
        default=None,
        help="Comma-separated list of tools to configure (e.g. 'claude,cursor,antigravity')",
    )
    parser.add_argument(
        "--profile",
        "-p",
        choices=["full", "strict", "standard", "safe", "minimal"],
        default=None,
        help="Override rule profile",
    )
    parser.add_argument(
        "--no-hooks",
        action="store_true",
        help="Disable git pre-commit hook installation",
    )
    parser.add_argument(
        "--no-mcp",
        action="store_true",
        help="Disable Model Context Protocol server registration",
    )
    parser.add_argument(
        "--no-skills",
        action="store_true",
        help="Disable AI agent skill installation",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Output the calculated execution plan as JSON",
    )
    parser.add_argument(
        "--yes",
        "-y",
        action="store_true",
        help="Automatically approve and execute changes without interactive confirmation",
    )
    parser.add_argument(
        "--template",
        choices=["starter", "full"],
        default="full",
        help="Instruction template variant to apply ('starter' or 'full', default: 'full')",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_cli_args()
    workspace_directory = args.workspace.resolve()

    if args.uninstall:
        successes, errors = uninstall_configuration(
            workspace_directory,
            restore_backups=args.restore_backups,
            dry_run=args.dry_run,
        )
        if errors > 0:
            print(f"\n[!] Uninstall completed with {errors} error(s).")
            return 1
        print("\n[OK] Uninstall completed successfully!")
        return 0

    cfg_file = args.config
    if not cfg_file.is_file():
        sys.stderr.write(f"Configuration file not found: {cfg_file}\n")
        return 1

    loaded_cfg = load_yaml_file(cfg_file)
    schema_warnings = validate_config_schema(loaded_cfg)
    for warn_text in schema_warnings:
        print(f"[WARNING] Schema notice: {warn_text}")

    target_tools = [tool_entry.strip() for tool_entry in args.tools.split(",")] if args.tools else None

    plan = build_plan_from_config(
        loaded_cfg,
        workspace_directory,
        mode_override=args.write_mode,
        tools_override=target_tools,
        profile_override=args.profile,
        disable_hooks=args.no_hooks,
        disable_mcp=args.no_mcp,
        disable_skills=args.no_skills,
        detect_tools=args.detect,
        template_name=args.template,
    )

    if args.json:
        data_dict = asdict(plan)
        print(json.dumps(data_dict, indent=2))
        return 0

    preview_output = format_plan_preview(plan, show_diff=args.diff)
    print(preview_output)

    if args.dry_run:
        print("\n[DRY-RUN] Execution completed. No files modified.")
        return 0

    if not args.yes and sys.stdin.isatty():
        try:
            choice = input("\nProceed with applying these changes? [y/N]: ").strip().lower()
            if choice not in ("y", "yes"):
                print("[-] Operation cancelled by user.")
                return 0
        except (KeyboardInterrupt, EOFError):
            print("\n[-] Operation cancelled.")
            return 0

    _, errs = execute_plan(plan, dry_run=False)
    if errs > 0:
        print(f"\n[!] Completed with {errs} warning(s)/error(s).")
        return 1
    print("\n[OK] Configuration successfully applied!")
    return 0


if __name__ == "__main__":
    sys.exit(main())
