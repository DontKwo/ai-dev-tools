"""Discover, inspect, edit, diff, and explain AI instruction files and linter rules."""

from __future__ import annotations

import argparse
import ctypes
import difflib
import json
import os
import re
import sys
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any

from adt.context.plan_tool import list_active_plans
from adt.paths import get_package_root, get_resource_path
from adt.sync.apply_safety import BEGIN_MARKER, END_MARKER, atomic_write_text, create_safe_backup
from adt.sync.configure_registry import get_tool_definitions
from adt.sync.mcp_registry import get_mcp_server_configs
from adt.sync.skills_manager import get_tool_skill_dirs, list_available_skills
from adt.sync.sync_rules import expand_template_variables, format_for_target, strip_frontmatter
from adt.tools_config import BUILTIN_PROFILES, load_tools_config
from adt.utils import get_user_home
from adt.yaml_utils import load_yaml_file

RULE_ROW_RE = re.compile(r"^\|\s*\*\*(\d+)\*\*\s*\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|")


@lru_cache(maxsize=4)
def _load_rule_legend_rows(docs_path_str: str) -> tuple[dict[str, Any], ...]:
    """Parse rule numbers, categories, and plain descriptions from docs/LINTER_RULES.md."""
    docs_path = Path(docs_path_str)
    if not docs_path.is_file():
        return ()
    rows: list[dict[str, Any]] = []
    for line in docs_path.read_text(encoding="utf-8", errors="replace").splitlines():
        match = RULE_ROW_RE.match(line.strip())
        if not match:
            continue
        rows.append(
            {
                "code": int(match.group(1)),
                "category": match.group(2).strip(),
                "summary": match.group(3).strip(),
                "fix": match.group(4).strip(),
            }
        )
    return tuple(rows)


def _format_display_path(target: Path, workspace: Path, home: Path) -> str:
    try:
        return f"./{target.resolve().relative_to(workspace.resolve()).as_posix()}"
    except ValueError:
        try:
            return f"~/{target.resolve().relative_to(home.resolve()).as_posix()}"
        except ValueError:
            return str(target)


def _extract_heading_preview(text: str) -> str:
    for line in text.splitlines():
        clean = line.strip()
        if not clean or clean.startswith("<!--") or clean == "---":
            continue
        if clean.startswith("#"):
            return clean.lstrip("#").strip()[:90]
        return clean[:90]
    return ""


def _latest_backup_path(target: Path) -> Path | None:
    base_bak = target.with_suffix(target.suffix + ".bak")
    candidates: list[Path] = []
    if base_bak.is_file():
        candidates.append(base_bak)
    for item in target.parent.glob(f"{target.name}.bak.*"):
        if item.is_file():
            candidates.append(item)
    if not candidates:
        return None
    candidates.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return candidates[0]


def _extra_rule_files(workspace: Path, home: Path) -> dict[str, list[tuple[str, Path]]]:
    extra: dict[str, list[tuple[str, Path]]] = {}
    dir_probes: list[tuple[str, str, Path, str]] = [
        ("cursor", "workspace", workspace / ".cursor" / "rules", "*.mdc"),
        ("cursor", "global", home / ".cursor" / "rules", "*.mdc"),
        ("antigravity", "workspace", workspace / ".agent" / "rules", "*.md"),
        ("antigravity", "workspace", workspace / ".agents" / "rules", "*.md"),
        ("antigravity", "global", home / ".gemini" / "antigravity" / "rules", "*.md"),
        ("kiro", "workspace", workspace / ".kiro" / "steering", "*.md"),
        ("kiro", "global", home / ".kiro" / "steering", "*.md"),
    ]
    for tool_key, scope, folder, pattern in dir_probes:
        if folder.is_dir():
            for file_path in sorted(folder.glob(pattern)):
                if file_path.is_file():
                    extra.setdefault(tool_key, []).append((scope, file_path))
    return extra


def _render_shipped_for_target(target: Path, template_name: str = "full") -> str:
    if template_name == "starter":
        tpl_path = get_resource_path("templates", "STARTER_TEMPLATE.md")
        raw = tpl_path.read_text(encoding="utf-8", errors="replace") if tpl_path.is_file() else ""
        return format_for_target(target, expand_template_variables(strip_frontmatter(raw))).rstrip() + "\n"
    tpl_path = get_resource_path("templates", "INSTRUCTIONS_TEMPLATE.md")
    raw = tpl_path.read_text(encoding="utf-8", errors="replace") if tpl_path.is_file() else ""
    return format_for_target(target, expand_template_variables(strip_frontmatter(raw))).rstrip() + "\n"


def discover_instruction_files(
    workspace: Path,
    tool_filter: str = "",
    *,
    existing_only: bool = False,
) -> list[dict[str, Any]]:
    """Find all instruction files used by AI coding assistants on this machine and workspace."""
    ws = workspace.resolve()
    home = get_user_home()
    tool_defs = get_tool_definitions(ws, home_fn=get_user_home)
    extras = _extra_rule_files(ws, home)
    filter_key = tool_filter.strip().lower()
    shipped_cache: dict[str, str] = {}

    results: list[dict[str, Any]] = []
    for tool_key, meta in tool_defs.items():
        if filter_key and filter_key != "all" and tool_key != filter_key:
            continue

        scoped_paths: list[tuple[str, Path]] = [
            ("workspace", Path(p)) for p in meta.get("workspace_paths", [])
        ] + [
            ("global", Path(p)) for p in meta.get("global_paths", [])
        ] + extras.get(tool_key, [])

        seen_resolved: set[Path] = set()
        for scope, raw_path in scoped_paths:
            resolved = raw_path.resolve() if raw_path.exists() else raw_path
            if resolved in seen_resolved:
                continue
            seen_resolved.add(resolved)
            exists = raw_path.is_file()
            if existing_only and not exists:
                continue

            size_bytes = 0
            line_count = 0
            modified_at = ""
            has_managed = False
            matches_shipped = False
            excerpt = ""

            if exists:
                try:
                    stat_res = raw_path.stat()
                    size_bytes = stat_res.st_size
                    modified_at = datetime.fromtimestamp(stat_res.st_mtime, tz=timezone.utc).isoformat()
                    text = raw_path.read_text(encoding="utf-8", errors="replace")
                    line_count = len(text.splitlines())
                    has_managed = BEGIN_MARKER in text and END_MARKER in text
                    excerpt = _extract_heading_preview(text)
                    suffix_key = raw_path.suffix.lower()
                    if suffix_key not in shipped_cache:
                        shipped_cache[suffix_key] = _render_shipped_for_target(raw_path, "full")
                    shipped_body = shipped_cache[suffix_key].strip()
                    if text.strip() == shipped_body:
                        matches_shipped = True
                    elif has_managed:
                        match = re.search(
                            rf"{re.escape(BEGIN_MARKER)}\s*(.*?)\s*{re.escape(END_MARKER)}",
                            text,
                            flags=re.DOTALL,
                        )
                        if match:
                            expected_inner = strip_frontmatter(shipped_body).strip()
                            matches_shipped = match.group(1).strip() == expected_inner
                except OSError:
                    excerpt = "Unreadable file"

            backup_path = _latest_backup_path(raw_path) if raw_path.parent.exists() else None
            results.append(
                {
                    "id": f"{tool_key}:{scope}:{raw_path}",
                    "tool_key": tool_key,
                    "tool_name": meta["name"],
                    "scope": scope,
                    "path": str(raw_path),
                    "display_path": _format_display_path(raw_path, ws, home),
                    "filename": raw_path.name,
                    "exists": exists,
                    "has_backup": backup_path is not None,
                    "size_bytes": size_bytes,
                    "line_count": line_count,
                    "modified_at": modified_at,
                    "has_managed_block": has_managed,
                    "matches_shipped": matches_shipped,
                    "preview_excerpt": excerpt,
                }
            )
    return results


def _allowed_instruction_paths(workspace: Path) -> set[Path]:
    ws = workspace.resolve()
    home = get_user_home()
    allowed: set[Path] = set()
    for meta in get_tool_definitions(ws, home_fn=get_user_home).values():
        for raw in list(meta.get("global_paths", [])) + list(meta.get("workspace_paths", [])):
            allowed.add(Path(raw).resolve())
    for items in _extra_rule_files(ws, home).values():
        for _, item_path in items:
            allowed.add(item_path.resolve())
    return allowed


def _win_short_path(path_text: str) -> str | None:
    if sys.platform != "win32":
        return None
    kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
    needed = kernel32.GetShortPathNameW(path_text, None, 0)
    if needed <= 0:
        return None
    buf = ctypes.create_unicode_buffer(needed)
    written = kernel32.GetShortPathNameW(path_text, buf, needed)
    return buf.value if written > 0 else None


def allowed_path_variants(allowed_path: Path) -> set[str]:
    """Return normalized path strings including Windows 8.3 short-path aliases."""
    variants = {os.path.normcase(os.path.normpath(str(allowed_path)))}
    if sys.platform != "win32":
        return variants
    parts = allowed_path.parts
    for split_idx in range(1, len(parts) + 1):
        prefix = Path(*parts[:split_idx])
        if not prefix.exists():
            break
        short_prefix = _win_short_path(str(prefix))
        if short_prefix:
            rel_parts = parts[split_idx:]
            cand = os.path.join(short_prefix, *rel_parts) if rel_parts else short_prefix
            variants.add(os.path.normcase(os.path.normpath(cand)))
    return variants


def _validate_target_path(raw_path: str, workspace: Path) -> Path:
    if not raw_path or any(ord(ch) < 32 for ch in raw_path):
        raise ValueError("Invalid instruction file path.")
    cleaned = raw_path.strip()
    if cleaned.startswith("~") and (len(cleaned) == 1 or cleaned[1] in ("/", "\\")):
        cleaned = f"{get_user_home()}{cleaned[1:]}"
    norm_raw = os.path.normcase(os.path.normpath(cleaned))
    allowed_paths = _allowed_instruction_paths(workspace)
    for allowed_path in allowed_paths:
        if norm_raw in allowed_path_variants(allowed_path):
            return allowed_path
    raise ValueError(f"Path '{raw_path}' is outside known AI instruction file locations.")


def _plain_sections_from_markdown(text: str) -> list[dict[str, Any]]:
    sections: list[dict[str, Any]] = []
    current_title = "General Instructions"
    current_bullets: list[str] = []

    for line in text.splitlines():
        clean = line.strip()
        if not clean or clean in ("---", BEGIN_MARKER, END_MARKER):
            continue
        if clean.startswith("#"):
            if current_bullets:
                sections.append({"heading": current_title, "rules": current_bullets})
                current_bullets = []
            current_title = clean.lstrip("#").strip()
            continue
        if clean.startswith("- ") or clean.startswith("* "):
            current_bullets.append(clean[2:].strip())
        elif re.match(r"^\d+\.\s+", clean):
            current_bullets.append(re.sub(r"^\d+\.\s+", "", clean))
        elif current_bullets:
            current_bullets[-1] = f"{current_bullets[-1]} {clean}"
        else:
            current_bullets.append(clean)

    if current_bullets:
        sections.append({"heading": current_title, "rules": current_bullets})
    return sections


def read_instruction_file(raw_path: str, workspace: Path) -> dict[str, Any]:
    """Read an AI instruction file (or shipped starter content if not created yet)."""
    target = _validate_target_path(raw_path, workspace)
    exists = target.is_file()
    content = target.read_text(encoding="utf-8", errors="replace") if exists else ""
    default_template = _render_shipped_for_target(target, "full")
    effective_text = content if exists else default_template
    return {
        "path": str(target),
        "exists": exists,
        "has_backup": _latest_backup_path(target) is not None,
        "content": content,
        "default_template": default_template,
        "sections": _plain_sections_from_markdown(strip_frontmatter(effective_text)),
    }


def save_instruction_file(raw_path: str, content: str, workspace: Path) -> dict[str, Any]:
    """Atomically save an edited AI instruction file with automatic .bak backup."""
    target = _validate_target_path(raw_path, workspace)
    backup_created: str | None = None
    if target.is_file():
        backup_path = create_safe_backup(target)
        backup_created = str(backup_path)
    normalized = content.replace("\r\n", "\n")
    if normalized and not normalized.endswith("\n"):
        normalized += "\n"
    atomic_write_text(target, normalized)
    return {
        "ok": True,
        "path": str(target),
        "backup_path": backup_created,
        "bytes": len(normalized.encode("utf-8")),
    }


def restore_instruction_backup(raw_path: str, workspace: Path) -> dict[str, Any]:
    """Restore the most recent .bak backup for an instruction file."""
    target = _validate_target_path(raw_path, workspace)
    backup_path = _latest_backup_path(target)
    if backup_path is None:
        raise FileNotFoundError(f"No backup found for {target.name}")
    restored_text = backup_path.read_text(encoding="utf-8", errors="replace")
    atomic_write_text(target, restored_text)
    return {"ok": True, "path": str(target), "restored_from": str(backup_path), "content": restored_text}


def _structured_diff(
    left_text: str,
    right_text: str,
    left_label: str,
    right_label: str,
) -> dict[str, Any]:
    left_lines = left_text.splitlines(keepends=True)
    right_lines = right_text.splitlines(keepends=True)
    diff_iter = list(
        difflib.unified_diff(
            left_lines,
            right_lines,
            fromfile=left_label,
            tofile=right_label,
            n=3,
        )
    )
    added = 0
    removed = 0
    parsed_lines: list[dict[str, str]] = []
    for raw_ln in diff_iter:
        text = raw_ln.rstrip("\r\n")
        if raw_ln.startswith(("---", "+++")):
            parsed_lines.append({"type": "meta", "text": text})
        elif raw_ln.startswith("@@"):
            parsed_lines.append({"type": "hunk", "text": text})
        elif raw_ln.startswith("+"):
            added += 1
            parsed_lines.append({"type": "add", "text": text})
        elif raw_ln.startswith("-"):
            removed += 1
            parsed_lines.append({"type": "del", "text": text})
        else:
            parsed_lines.append({"type": "context", "text": text})

    return {
        "identical": len(diff_iter) == 0,
        "left_label": left_label,
        "right_label": right_label,
        "stats": {"added": added, "removed": removed},
        "unified_diff": "".join(diff_iter),
        "lines": parsed_lines,
    }


def _resolve_custom_linter_path(workspace: Path) -> Path | None:
    home = get_user_home()
    candidates = [
        workspace.resolve() / "linter_custom.yaml",
        home / ".config" / "ai-dev-tools" / "linter_custom.yaml",
        get_package_root() / "linter_custom.yaml",
    ]
    for cand in candidates:
        if cand.is_file():
            return cand
    return None


def compute_diff_payload(
    workspace: Path,
    kind: str,
    *,
    target_path: str = "",
    tool_a: str = "claude",
    tool_b: str = "antigravity",
    profile_name: str = "",
) -> dict[str, Any]:
    """Compare user instruction files, custom linter configs, or profiles against shipped defaults."""
    ws = workspace.resolve()
    clean_kind = kind.strip().lower()

    if clean_kind in ("template", "starter"):
        if not target_path:
            raise ValueError("Select an instruction file to compare.")
        target = _validate_target_path(target_path, ws)
        current_text = target.read_text(encoding="utf-8", errors="replace") if target.is_file() else ""
        shipped_text = _render_shipped_for_target(target, "starter" if clean_kind == "starter" else "full")
        label = "Shipped Starter Template" if clean_kind == "starter" else "Shipped Full Template"
        diff = _structured_diff(shipped_text, current_text, label, f"Your File ({target.name})")
        diff["title"] = f"{target.name} vs {label}"
        return diff

    if clean_kind == "linter_custom":
        example_path = get_resource_path("linter_custom.example.yaml")
        example_text = example_path.read_text(encoding="utf-8", errors="replace") if example_path.is_file() else ""
        active_path = _resolve_custom_linter_path(ws)
        active_text = active_path.read_text(encoding="utf-8", errors="replace") if active_path else example_text
        active_label = f"Active ({active_path})" if active_path else "No custom linter_custom.yaml (using empty defaults)"
        diff = _structured_diff(example_text, active_text, "Shipped linter_custom.example.yaml", active_label)
        diff["title"] = "Custom Linter Rules vs Shipped Example"
        active_yaml = load_yaml_file(active_path) if active_path else {}
        diff["custom_summary"] = {
            "path": str(active_path) if active_path else "",
            "remove_count": len(active_yaml.get("remove", []) or []),
            "replace_count": len(active_yaml.get("replace", []) or []),
            "allowed_vars_count": len(active_yaml.get("allowed_vars", []) or []),
            "banned_vars_count": len(active_yaml.get("banned_vars", []) or []),
            "banned_imports_count": len(active_yaml.get("banned_imports", []) or []),
            "file_guards_count": len(active_yaml.get("file_guards", []) or []),
            "ignore_paths_count": len(active_yaml.get("ignore_paths", []) or []),
            "rule_overrides_count": len(active_yaml.get("rule_overrides", []) or []),
        }
        return diff

    if clean_kind == "profile_rules":
        ai_cfg = load_tools_config(ws)
        chosen_profile = (profile_name or ai_cfg.linter_profile or "strict").strip().lower()
        shipped_yaml_path = get_resource_path("configs", f"{chosen_profile}.yaml")
        shipped_cfg_text = shipped_yaml_path.read_text(encoding="utf-8", errors="replace") if shipped_yaml_path.is_file() else ""
        local_toml_path = ai_cfg.config_path if ai_cfg.config_path and ai_cfg.config_path.is_file() else (ws / ".aitools.toml")
        local_toml_text = local_toml_path.read_text(encoding="utf-8", errors="replace") if local_toml_path.is_file() else "(No .aitools.toml in workspace; using built-in strict defaults)"
        diff = _structured_diff(
            shipped_cfg_text,
            local_toml_text,
            f"Shipped configs/{chosen_profile}.yaml",
            f"Workspace {local_toml_path.name}",
        )
        diff["title"] = f"Active Linter Rules ({chosen_profile}) vs Shipped Profile"

        builtin_skip = set(int(c) for c in BUILTIN_PROFILES.get(chosen_profile, {}).get("skip", []))
        active_skip = set(ai_cfg.linter_skip)
        legend_rows = _load_rule_legend_rows(str(get_resource_path("docs", "LINTER_RULES.md")))
        rule_breakdown: list[dict[str, Any]] = []
        for row in legend_rows:
            code = row["code"]
            if code in active_skip and code not in builtin_skip:
                state = "disabled_by_you"
            elif code in active_skip:
                state = "skipped_by_profile"
            elif code in builtin_skip and code not in active_skip:
                state = "enabled_by_you"
            else:
                state = "active"
            rule_breakdown.append({**row, "state": state})
        diff["rule_breakdown"] = rule_breakdown
        diff["profile_summary"] = {
            "profile": ai_cfg.linter_profile,
            "level": ai_cfg.linter_level,
            "diff_only": ai_cfg.linter_diff_only,
            "skip": ai_cfg.linter_skip,
            "disable": ai_cfg.linter_disable,
            "enable": ai_cfg.linter_enable,
            "active_rule_count": sum(1 for r in rule_breakdown if r["state"] in ("active", "enabled_by_you")),
            "total_rule_count": len(rule_breakdown),
        }
        return diff

    if clean_kind == "tool_compare":
        files_a = [f for f in discover_instruction_files(ws, tool_a, existing_only=True)]
        files_b = [f for f in discover_instruction_files(ws, tool_b, existing_only=True)]
        text_a = Path(files_a[0]["path"]).read_text(encoding="utf-8", errors="replace") if files_a else ""
        text_b = Path(files_b[0]["path"]).read_text(encoding="utf-8", errors="replace") if files_b else ""
        label_a = f"{tool_a} ({files_a[0]['display_path']})" if files_a else f"{tool_a} (missing)"
        label_b = f"{tool_b} ({files_b[0]['display_path']})" if files_b else f"{tool_b} (missing)"
        diff = _structured_diff(text_a, text_b, label_a, label_b)
        diff["title"] = f"Compare {tool_a} vs {tool_b}"
        return diff

    raise ValueError(f"Unknown diff kind '{kind}'.")


def _plain_language_behaviors(
    ws: Path,
    discovered: list[dict[str, Any]],
    profile_name: str,
    custom_summary: dict[str, int],
    mcp_count: int,
    skill_count: int,
    has_pre_commit: bool,
    has_pre_push: bool,
) -> list[dict[str, Any]]:
    """Translate technical AI rules and tooling into plain, jargon-free guidance."""
    all_texts = "\n".join(
        Path(item["path"]).read_text(encoding="utf-8", errors="ignore")
        for item in discovered
        if item["exists"]
    ).lower()

    cards: list[dict[str, Any]] = []

    plan_points = []
    if "adt plan" in all_texts or "manage_plan" in all_texts or "sequential plan" in all_texts or "plan-first" in all_texts:
        plan_points.append("Before making any multi-file or non-trivial change, your AI writes a numbered step-by-step plan first and checks off each step as it goes.")
        plan_points.append("Plans live in a separate folder outside your project so they never clutter your code repo, and are deleted automatically once all steps are tested.")
    else:
        plan_points.append("No plan-first instruction was found in your active rule files yet. Syncing the latest template enables automatic sequential planning.")
    if "never spawn parallel" in all_texts or "one step at a time" in all_texts:
        plan_points.append("Your AI works sequentially one step at a time instead of launching extra background agents unless you ask for them.")
    cards.append({"topic": "How Your AIs Plan & Work", "points": plan_points})

    profile_desc = {
        "strict": "Strict mode checks bugs, security secrets, type safety, UI polish, and clean prose across all 155 rules.",
        "standard": "Standard mode catches bugs, security issues, and bad dependencies while keeping writing style rules relaxed.",
        "safe": "Safe mode focuses only on preventing crashes, bad imports, and leaked passwords without enforcing style rules.",
        "minimal": "Minimal mode runs only essential crash and security checks.",
        "full": "Full mode checks all 155 rules plus live browser/desktop layout evidence.",
    }.get(profile_name, f"Custom profile '{profile_name}' is active.")
    quality_points = [profile_desc]
    if has_pre_commit or has_pre_push:
        hooks_active = []
        if has_pre_commit:
            hooks_active.append("before every commit")
        if has_pre_push:
            hooks_active.append("before every push")
        quality_points.append(f"Automatic safety checks run {' and '.join(hooks_active)} so broken code is caught early.")
    if "gh run watch" in all_texts or "ci/cd" in all_texts:
        quality_points.append("When pushing changes to GitHub, your AI watches GitHub Actions, pages, and releases until everything finishes green.")
    cards.append({"topic": "Code Quality & GitHub Checks", "points": quality_points})

    privacy_points = [
        f"Custom privacy & word guardrails: {custom_summary['remove_count']} blocked patterns and {custom_summary['replace_count']} automatic cleanup rules active.",
        "Secret scanning prevents accidentally saving API keys, passwords, or private tokens into your project.",
    ]
    if custom_summary["allowed_vars_count"] > 0:
        privacy_points.append(f"{custom_summary['allowed_vars_count']} domain-specific short variable names (like physics or finance symbols) are allowed without warnings.")
    cards.append({"topic": "Privacy & Safety Guardrails", "points": privacy_points})

    cards.append({
        "topic": "Connected Helpers (Skills & Tools)",
        "points": [
            f"{skill_count} built-in playbooks (Skills) are available so your AI automatically knows how to debug bugs, design UIs, and review changes.",
            f"{mcp_count} local MCP tool connection(s) let compatible assistants inspect files, run tests, and check rules safely without guessing.",
        ],
    })
    return cards


def explain_ai_setup(workspace: Path) -> dict[str, Any]:
    """Build a beginner-friendly overview of how every AI assistant on this PC is configured."""
    ws = workspace.resolve()
    home = get_user_home()
    discovered = discover_instruction_files(ws)
    ai_cfg = load_tools_config(ws)
    tool_defs = get_tool_definitions(ws, home_fn=get_user_home)

    mcp_entries = get_mcp_server_configs(get_package_root(), scope="both", workspace=ws, home_fn=get_user_home)
    configured_mcp_files: list[dict[str, Any]] = []
    for label, cfg_path, _entry in mcp_entries:
        exists = cfg_path.is_file()
        has_adt = False
        if exists:
            try:
                parsed = json.loads(cfg_path.read_text(encoding="utf-8", errors="replace"))
                servers = parsed.get("mcpServers", parsed.get("context_servers", {}))
                has_adt = isinstance(servers, dict) and any("ai-dev-tools" in k or "adt" in k for k in servers)
            except (OSError, ValueError):
                has_adt = False
        configured_mcp_files.append({"label": label, "path": str(cfg_path), "exists": exists, "has_adt": has_adt})

    skill_dirs = get_tool_skill_dirs(home, ws, scope="both")
    installed_skill_locations: list[dict[str, Any]] = []
    for label, root_list in skill_dirs.items():
        for skill_root in root_list:
            if skill_root.is_dir():
                count = sum(1 for item in skill_root.iterdir() if item.is_dir() and (item / "SKILL.md").is_file())
                if count > 0:
                    installed_skill_locations.append({"label": f"{label} ({'global' if home in skill_root.parents else 'workspace'})", "path": str(skill_root), "skill_count": count})

    assistants: list[dict[str, Any]] = []
    for tool_key, meta in tool_defs.items():
        tool_files = [f for f in discovered if f["tool_key"] == tool_key]
        existing_ws = [f for f in tool_files if f["exists"] and f["scope"] == "workspace"]
        existing_global = [f for f in tool_files if f["exists"] and f["scope"] == "global"]
        if existing_ws and existing_global:
            status_plain = "Active globally and in this workspace"
            status_kind = "both"
        elif existing_ws:
            status_plain = "Active in this workspace only"
            status_kind = "workspace"
        elif existing_global:
            status_plain = "Active globally across projects"
            status_kind = "global"
        else:
            status_plain = "No instruction file created yet"
            status_kind = "inactive"

        any_outdated = any(f["exists"] and not f["matches_shipped"] for f in tool_files)
        assistants.append(
            {
                "tool_key": tool_key,
                "tool_name": meta["name"],
                "status_plain": status_plain,
                "status_kind": status_kind,
                "existing_count": len(existing_ws) + len(existing_global),
                "total_locations": len(tool_files),
                "has_customizations": any_outdated,
                "files": tool_files,
            }
        )

    custom_path = _resolve_custom_linter_path(ws)
    custom_yaml = load_yaml_file(custom_path) if custom_path else {}
    custom_summary = {
        "remove_count": len(custom_yaml.get("remove", []) or []),
        "replace_count": len(custom_yaml.get("replace", []) or []),
        "allowed_vars_count": len(custom_yaml.get("allowed_vars", []) or []),
    }

    git_hooks_dir = ws / ".git" / "hooks"
    has_pre_commit = (git_hooks_dir / "pre-commit").is_file()
    has_pre_push = (git_hooks_dir / "pre-push").is_file()
    available_skills = list_available_skills(get_package_root())
    active_mcp_count = sum(1 for item in configured_mcp_files if item["has_adt"])
    active_plans = list_active_plans()

    behavior_cards = _plain_language_behaviors(
        ws,
        discovered,
        ai_cfg.linter_profile,
        custom_summary,
        active_mcp_count,
        len(available_skills),
        has_pre_commit,
        has_pre_push,
    )

    return {
        "workspace": str(ws),
        "home": str(home),
        "profile": ai_cfg.linter_profile,
        "level": ai_cfg.linter_level,
        "assistants": assistants,
        "behavior_cards": behavior_cards,
        "mcp_connections": configured_mcp_files,
        "skill_locations": installed_skill_locations,
        "active_plans": active_plans,
        "git_hooks": {"pre_commit": has_pre_commit, "pre_push": has_pre_push},
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect, diff, and explain AI instruction files and linter rules.")
    parser.add_argument("action", nargs="?", default="summary", help="instructions|diff|summary")
    parser.add_argument("--workspace", "-w", type=Path, default=Path.cwd(), help="Workspace root")
    parser.add_argument("--tool", "-t", default="", help="Filter by AI assistant key (e.g. claude, antigravity, cursor)")
    parser.add_argument("--kind", default="linter_custom", help="Diff kind: template|starter|linter_custom|profile_rules|tool_compare")
    parser.add_argument("--file", default="", help="Instruction file path for template/starter diff")
    parser.add_argument("--existing-only", action="store_true", help="List only files that currently exist on disk")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args(argv)

    ws = args.workspace.resolve()
    action = args.action.lower()
    try:
        if action == "instructions":
            items = discover_instruction_files(ws, tool_filter=args.tool, existing_only=args.existing_only)
            if args.json:
                print(json.dumps(items, indent=2))
            else:
                for item in items:
                    marker = "[EXISTS]" if item["exists"] else "[missing]"
                    print(f"{marker} {item['tool_name']} ({item['scope']}): {item['path']}")
            return 0
        if action == "diff":
            res = compute_diff_payload(ws, args.kind, target_path=args.file)
            if args.json:
                print(json.dumps(res, indent=2))
            else:
                print(res["title"])
                print(res["unified_diff"] or "(No differences found)")
            return 0
        if action == "summary":
            res = explain_ai_setup(ws)
            if args.json:
                print(json.dumps(res, indent=2))
            else:
                print(f"Workspace: {res['workspace']} | Linter Profile: {res['profile']} ({res['level']})\n")
                for card in res["behavior_cards"]:
                    print(f"== {card['topic']} ==")
                    for pt in card["points"]:
                        print(f"  - {pt}")
                    print("")
                print("== Active Assistants ==")
                for a in res["assistants"]:
                    print(f"  - {a['tool_name']}: {a['status_plain']} ({a['existing_count']}/{a['total_locations']} files)")
            return 0
        raise ValueError(f"Unknown inspect action '{action}'.")
    except (OSError, ValueError) as err:
        sys.stderr.write(f"Error: {err}\n")
        return 1


if __name__ == "__main__":
    sys.exit(main())
