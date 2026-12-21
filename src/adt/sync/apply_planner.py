"""Workspace tool detection, planned instruction diffing, and plan formatting."""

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

from adt.sync.apply_safety import BEGIN_MARKER, END_MARKER, ConfigExecutionPlan, RuleActionItem

def detect_workspace_integrations(workspace_dir: Path) -> dict[str, Any]:
    resolved_workspace = workspace_dir.resolve()
    detected_tools: list[str] = []
    tool_reasons: dict[str, str] = {}

    indicators: list[tuple[str, str, list[str]]] = [
        ("claude", "Found Claude configuration", ["CLAUDE.md", ".claude"]),
        ("gemini", "Found Gemini CLI instructions", ["GEMINI.md"]),
        ("cursor", "Found Cursor rules directory", [".cursorrules", ".cursor"]),
        ("antigravity", "Found Antigravity or Agent workspace", ["AGENTS.md", ".agent", ".agents", ".gemini"]),
        ("windsurf", "Found Windsurf configuration", [".windsurfrules", ".windsurf"]),
        ("cline", "Found Cline configuration", [".clinerules", ".cline"]),
        ("codex", "Found Codex configuration", [".codex"]),
        ("copilot", "Found GitHub workflows or Copilot folder", [".github"]),
        ("zed", "Found Zed rules", [".rules"]),
        ("kiro", "Found Kiro steering folder", [".kiro"]),
    ]

    for tool_name, reason_label, marker_names in indicators:
        for marker_name in marker_names:
            if (resolved_workspace / marker_name).exists():
                detected_tools.append(tool_name)
                tool_reasons[tool_name] = f"{reason_label} ({marker_name})"
                break

    has_git = (resolved_workspace / ".git").is_dir()
    is_python = (
        (resolved_workspace / "pyproject.toml").is_file()
        or (resolved_workspace / "requirements.txt").is_file()
        or (resolved_workspace / "setup.py").is_file()
    )

    return {
        "detected_tools": detected_tools,
        "tool_reasons": tool_reasons,
        "has_git": has_git,
        "is_python": is_python,
    }


def calculate_planned_content(
    target_dest: Path,
    instructions_body: str,
    action_type: str,
) -> tuple[str, str, str]:
    frontmatter, body = _split_frontmatter(instructions_body)
    bounded_body = f"{BEGIN_MARKER}\n{body.rstrip()}\n{END_MARKER}"
    full_bounded = f"{frontmatter}{bounded_body}\n"

    if not target_dest.exists():
        existing_text = ""
        planned_text = full_bounded
    else:
        existing_text = target_dest.read_text(encoding="utf-8", errors="replace")
        if action_type == "overwrite":
            planned_text = full_bounded
        elif action_type == "append":
            if BEGIN_MARKER in existing_text and END_MARKER in existing_text:
                pattern = rf"{re.escape(BEGIN_MARKER)}.*?{re.escape(END_MARKER)}"
                planned_text = re.sub(pattern, lambda _m: bounded_body, existing_text, count=1, flags=re.DOTALL)
                if not planned_text.endswith("\n"):
                    planned_text += "\n"
            elif not existing_text.strip():
                planned_text = full_bounded
            elif frontmatter and not _split_frontmatter(existing_text)[0]:
                planned_text = f"{frontmatter}{existing_text.rstrip()}\n\n{bounded_body}\n"
            else:
                planned_text = f"{existing_text.rstrip()}\n\n{bounded_body}\n"
        else:
            planned_text = existing_text

    diff_lines = list(
        difflib.unified_diff(
            existing_text.splitlines(keepends=True),
            planned_text.splitlines(keepends=True),
            fromfile=f"a/{target_dest.name}",
            tofile=f"b/{target_dest.name}",
        )
    )
    diff_text = "".join(diff_lines)
    return existing_text, planned_text, diff_text


def build_plan_from_config(
    config_dict: dict[str, Any],
    workspace_dir: Path,
    home_dir: Path | None = None,
    mode_override: str | None = None,
    tools_override: list[str] | None = None,
    profile_override: str | None = None,
    disable_hooks: bool = False,
    disable_mcp: bool = False,
    disable_skills: bool = False,
    detect_tools: bool = False,
    template_name: str = "full",
) -> ConfigExecutionPlan:
    user_home = home_dir or get_user_home()
    scope_val = str(config_dict.get("scope", "workspace")).lower()
    active_mode = mode_override or str(config_dict.get("write_mode", "append")).lower()
    if active_mode not in ("append", "overwrite", "skip"):
        active_mode = "append"

    prof_data = config_dict.get("profile", {})
    if isinstance(prof_data, dict):
        prof_name = profile_override or str(prof_data.get("level", "strict"))
        skip_codes = list(prof_data.get("skip_rules", []))
    else:
        prof_name = profile_override or str(prof_data or "strict")
        skip_codes = []

    if prof_name in BUILTIN_PROFILES and not skip_codes:
        skip_codes = list(BUILTIN_PROFILES[prof_name].get("skip", []))

    all_tool_defs = get_tool_definitions(workspace_dir)
    tools_config = config_dict.get("tools", {})

    chosen_tools: list[str] = []
    if tools_override:
        chosen_tools = [tool_id.strip().lower() for tool_id in tools_override if tool_id.strip()]
    elif detect_tools:
        detection_result = detect_workspace_integrations(workspace_dir)
        chosen_tools = detection_result["detected_tools"]
        if not chosen_tools:
            chosen_tools = ["claude", "cursor", "antigravity"]
    elif isinstance(tools_config, dict):
        for tool_name, is_enabled in tools_config.items():
            if is_enabled:
                chosen_tools.append(tool_name.lower())
    elif isinstance(tools_config, list):
        chosen_tools = [str(tool_item).lower() for tool_item in tools_config]
    else:
        chosen_tools = list(all_tool_defs.keys())

    targets_toggle = config_dict.get("targets", {})
    rule_items: list[RuleActionItem] = []
    seen_targets: set[Path] = set()

    for tool_key in chosen_tools:
        if tool_key not in all_tool_defs:
            continue
        definition = all_tool_defs[tool_key]
        if scope_val == "global":
            dest_candidates = list(definition["global_paths"])
        elif scope_val == "both":
            dest_candidates = list(definition["global_paths"]) + list(definition["workspace_paths"])
        else:
            dest_candidates = list(definition["workspace_paths"])

        for target_dest in dest_candidates:
            resolved_dest = target_dest.resolve()
            if resolved_dest in seen_targets:
                continue
            seen_targets.add(resolved_dest)
            if isinstance(targets_toggle, dict) and targets_toggle:
                fname_key = target_dest.name.lower().replace(".", "_").replace("-", "_")
                stripped_key = fname_key.strip("_")
                stem_key = stripped_key[:-3] if stripped_key.endswith("_md") else stripped_key
                if (
                    targets_toggle.get(fname_key) is False
                    or targets_toggle.get(stripped_key) is False
                    or targets_toggle.get(stem_key) is False
                ):
                    continue

            exists_flag = target_dest.exists()
            size_val = target_dest.stat().st_size if exists_flag else 0
            tpl_override = (
                get_resource_path("templates", "STARTER_TEMPLATE.md")
                if template_name == "starter"
                else None
            )
            instructions_body = build_instructions(
                frontmatter=definition.get("frontmatter", "") if target_dest.suffix == ".mdc" else "",
                workspace=workspace_dir,
                template_path=tpl_override,
            )

            _, planned_text, diff_text = calculate_planned_content(target_dest, instructions_body, active_mode)

            if not exists_flag:
                loss_flag = False
                desc_text = "New file: clean creation with zero data loss."
                expl_text = f"Creates standard instructions for {definition['name']} at {target_dest.name}."
            elif active_mode == "overwrite":
                loss_flag = True
                desc_text = (
                    f"DATA LOSS RISK: {target_dest.name} exists ({size_val} bytes). "
                    f"Overwriting replaces file content. Backup saved to {target_dest.name}.bak."
                )
                expl_text = f"Full rewrite of {target_dest.name} with {prof_name} rule profile."
            elif active_mode == "append":
                loss_flag = False
                desc_text = "Safe append: preserves user rules outside markers; updates bounded block."
                expl_text = f"Updates instructions in {target_dest.name} while retaining custom rules."
            else:
                loss_flag = False
                desc_text = "Skip mode: existing file preserved as-is with no modifications."
                expl_text = f"File {target_dest.name} exists and will not be touched."

            rule_items.append(
                RuleActionItem(
                    tool_key=tool_key,
                    target_path=str(target_dest),
                    action_type=active_mode,
                    file_exists=exists_flag,
                    existing_bytes=size_val,
                    data_loss_risk=loss_flag,
                    risk_description=desc_text,
                    explanation=expl_text,
                    content=instructions_body,
                    planned_content=planned_text,
                    diff=diff_text,
                )
            )

    mcp_section = config_dict.get("mcp", {})
    mcp_active = (
        False
        if disable_mcp
        else bool(mcp_section.get("enabled", True) if isinstance(mcp_section, dict) else mcp_section)
    )

    skills_section = config_dict.get("skills", {})
    skills_active = (
        False
        if disable_skills
        else bool(skills_section.get("enabled", True) if isinstance(skills_section, dict) else skills_section)
    )
    bundle_selected = (
        str(skills_section.get("bundle", "all")) if isinstance(skills_section, dict) else "all"
    )
    if bundle_selected.strip().lower() == "none":
        skills_active = False

    hooks_section = config_dict.get("hooks", {})
    hook_active = (
        False
        if disable_hooks
        else bool(hooks_section.get("git_pre_commit", True) if isinstance(hooks_section, dict) else hooks_section)
    )
    hook_cmd = (
        str(hooks_section.get("command", "uv run --no-project python scripts/ai_linter.py . --diff"))
        if isinstance(hooks_section, dict)
        else "uv run --no-project python scripts/ai_linter.py . --diff"
    )

    return ConfigExecutionPlan(
        workspace_path=str(workspace_dir),
        scope=scope_val,
        write_mode=active_mode,
        profile_name=prof_name,
        rule_actions=rule_items,
        mcp_enabled=mcp_active,
        skills_enabled=skills_active,
        skill_bundle=bundle_selected,
        git_hook_enabled=hook_active,
        git_hook_command=hook_cmd,
    )


def format_plan_preview(plan: ConfigExecutionPlan, show_diff: bool = False) -> str:
    lines: list[str] = [
        "=" * 72,
        "                    AI-DEV-TOOLS CONFIGURATION PLAN",
        "=" * 72,
        f"Workspace  : {plan.workspace_path}",
        f"Scope      : {plan.scope}",
        f"Write Mode : {plan.write_mode.upper()}",
        f"Profile    : {plan.profile_name}",
        "-" * 72,
        "[1. Instruction Rules & Target Files]",
    ]

    loss_warnings: list[str] = []
    for item_index, item in enumerate(plan.rule_actions, start=1):
        target_name = Path(item.target_path).name
        status_label = "NEW FILE" if not item.file_exists else f"EXISTS ({item.existing_bytes} bytes)"
        lines.append(f"  {item_index:2d}. [{item.tool_key.upper()}] -> {target_name} ({status_label})")
        lines.append(f"      Action      : {item.action_type.upper()}")
        lines.append(f"      Explanation : {item.explanation}")
        lines.append(f"      Safety Note : {item.risk_description}")
        if item.data_loss_risk:
            loss_warnings.append(f"  - {target_name}: {item.risk_description}")

    lines.append("-" * 72)
    lines.append("[2. Model Context Protocol (MCP)]")
    mcp_text = "Enabled (Registers repository MCP tools)" if plan.mcp_enabled else "Disabled"
    lines.append(f"  Status: {mcp_text}")

    lines.append("-" * 72)
    lines.append("[3. Agent Skills]")
    skills_text = f"Enabled (Bundle: '{plan.skill_bundle}')" if plan.skills_enabled else "Disabled"
    lines.append(f"  Status: {skills_text}")

    lines.append("-" * 72)
    lines.append("[4. Git Hooks]")
    hook_text = f"Enabled -> {plan.git_hook_command}" if plan.git_hook_enabled else "Disabled"
    lines.append(f"  Status: {hook_text}")

    if loss_warnings:
        lines.append("=" * 72)
        lines.append("                 POTENTIAL DATA LOSS WARNINGS")
        lines.append("=" * 72)
        for warn_item in loss_warnings:
            lines.append(warn_item)

    if show_diff:
        lines.append("=" * 72)
        lines.append("                    DETAILED FILE DIFFS")
        lines.append("=" * 72)
        diff_count = 0
        for item in plan.rule_actions:
            if item.diff.strip():
                lines.append(f"--- File: {Path(item.target_path).name} ---")
                lines.append(item.diff.rstrip())
                lines.append("")
                diff_count += 1
        if diff_count == 0:
            lines.append("No textual differences detected.")

    lines.append("=" * 72)
    return "\n".join(lines)


