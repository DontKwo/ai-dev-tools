#!/usr/bin/env python3
"""Synchronize AI rule files across Claude, Gemini, Cursor, Cline, and Codex."""

import argparse
import os
import re
import shutil
import stat
import sys
from pathlib import Path

from adt.sync.configure import install_file
from adt.paths import get_linter_script, get_package_root, get_resource_path
from adt.utils import IS_WINDOWS, format_command_path, get_user_home

REPO_ROOT = get_package_root()
TEMPLATE_PATH = get_resource_path("templates", "INSTRUCTIONS_TEMPLATE.md")
ENGINEERING_PATH = get_resource_path("templates", "ENGINEERING_RULES.md")
PYTHON_RULES_PATH = get_resource_path("templates", "PYTHON_RULES.md")
LINTER_SCRIPT = get_linter_script()
_MANAGED = re.compile(r"<!-- BEGIN AI-DEV-TOOLS -->\s*(.*?)\s*<!-- END AI-DEV-TOOLS -->", re.DOTALL)


def get_rule_targets(ws: Path, *, global_only: bool = False) -> dict[str, list[Path]]:
    home = get_user_home()
    zed_global = (
        home / "AppData" / "Roaming" / "Zed" / "AGENTS.md"  # noqa: 91
        if IS_WINDOWS
        else home / ".config" / "zed" / "AGENTS.md"
    )
    user_targets = {
        "claude": [home / ".claude" / "CLAUDE.md"],
        "gemini": [home / ".gemini" / "GEMINI.md"],
        "antigravity": [home / ".gemini" / "config" / "AGENTS.md", home / ".gemini" / "antigravity" / "rules" / "user_rules.md"],
        "cursor": [home / ".cursor" / "rules" / "developer-rules.mdc", home / ".cursorrules"],
        "cline": [home / ".clinerules"],
        "codex": [home / ".codex" / "instructions.md"],
        "windsurf": [home / ".windsurfrules"],
        "aider": [home / ".aider.conventions.md"],
        "zed": [zed_global],
        "kiro": [home / ".kiro" / "steering" / "ai-dev-tools.md"],
    }
    if global_only:
        user_targets["personal"] = [home / "AGENTS.md"]
        user_targets["pi"] = [home / ".pi" / "agent" / "AGENTS.md", *(
            path.with_name("AGENTS.md") for path in sorted((home / ".pi" / "accounts").glob("*/settings.json"))
        )]
        user_targets["codex"].append(home / ".codex" / "AGENTS.md")
        for tool, env, name in [("codex", "CODEX_HOME", "AGENTS.md"), ("claude", "CLAUDE_CONFIG_DIR", "CLAUDE.md")]:
            if location := os.environ.get(env):
                user_targets[tool].append(Path(location).expanduser().resolve() / name)
        code = zed_global.parent.parent / "Code" / "User"
        user_targets["copilot"] = [code / "prompts" / "ai-dev-tools.instructions.md"] if code.is_dir() else []
        editor_state = code / "globalStorage"
        cline_rules = home / "Documents" / "Cline" / "Rules"
        if cline_rules.is_dir() or (editor_state / "saoudrizwan.claude-dev").is_dir():
            user_targets["cline"].append(cline_rules / "ai-dev-tools.md")
        if (home / ".codeium" / "windsurf").is_dir():
            user_targets["windsurf"].append(home / ".codeium" / "windsurf" / "memories" / "global_rules.md")
        for tool in ("roo", "continue"):
            root = home / f".{tool}"
            if root.is_dir() or tool == "roo" and (editor_state / "rooveterinaryinc.roo-cline").is_dir():
                user_targets[tool] = [root / "rules" / "ai-dev-tools.md"]
        if (home / ".config" / "opencode").is_dir():
            user_targets["opencode"] = [home / ".config" / "opencode" / "AGENTS.md"]
        return user_targets
    workspace_targets = {
        "claude": [ws / "CLAUDE.md"], "gemini": [ws / "GEMINI.md"],
        "antigravity": [ws / "AGENTS.md", ws / ".agent" / "rules" / "user_rules.md", ws / ".agents" / "rules" / "user_rules.md"],
        "cursor": [ws / ".cursor" / "rules" / "developer-rules.mdc", ws / ".cursorrules"],
        "cline": [ws / ".clinerules"], "codex": [ws / "AGENTS.md"], "windsurf": [ws / ".windsurfrules"],
        "copilot": [ws / ".github" / "copilot-instructions.md"], "aider": [ws / ".aider.conventions.md"],
        "zed": [ws / ".rules"], "kiro": [ws / ".kiro" / "steering" / "ai-dev-tools.md"],
    }
    return {tool: user_targets.get(tool, []) + paths for tool, paths in workspace_targets.items()}


def find_most_recent_source(targets: dict[str, list[Path]]) -> Path | None:
    best_file: Path | None = None
    best_mtime: float = -1.0
    seen: set[Path] = set()
    for file_list in targets.values():
        for path in file_list:
            if path in seen:
                continue
            seen.add(path)
            try:
                st = path.stat()
                if stat.S_ISREG(st.st_mode) and st.st_mtime > best_mtime:
                    best_mtime = st.st_mtime
                    best_file = path
            except OSError:
                continue
    return best_file


def strip_frontmatter(content: str) -> str:
    return re.sub(r"^---\s*\n.*?\n---\s*\n", "", content, flags=re.DOTALL)


def expand_template_variables(content: str) -> str:
    linter_str = format_command_path(LINTER_SCRIPT)
    if shutil.which("uv"):
        linter_cmd = f"uv run --no-project python {linter_str}"
    else:
        py_bin = "python" if IS_WINDOWS else "python3"
        linter_cmd = f"{py_bin} {linter_str}"

    eng_path = format_command_path(ENGINEERING_PATH)
    py_rules_path = format_command_path(PYTHON_RULES_PATH)
    expanded = content.replace("{{LINTER_COMMAND}}", linter_cmd)
    expanded = expanded.replace("{{ENGINEERING_RULES_PATH}}", eng_path)
    expanded = expanded.replace("{{PYTHON_RULES_PATH}}", py_rules_path)
    return expanded.replace("<project_root>", ".")


def format_for_target(target: Path, expanded: str) -> str:
    if target.suffix == ".mdc":
        header = "---\ndescription: Developer AI Development and Linting Rules\nglobs: *\nalwaysApply: true\n---\n\n"
        return header + expanded
    if target.name.endswith('.instructions.md'):
        return '---\napplyTo: "**"\n---\n\n' + expanded
    return expanded


def _should_sync_target(tool_name: str, dest: Path, ws: Path, home: Path) -> bool:
    if dest.exists():
        return True
    known_indicators: dict[str, tuple[Path, ...]] = {
        "claude": (home / ".claude", ws / ".claude"),
        "gemini": (home / ".gemini", ws / "GEMINI.md"),
        "antigravity": (home / ".gemini", ws / ".agent", ws / ".agents"),
        "cursor": (home / ".cursor", ws / ".cursor"),
        "cline": (ws / ".clinerules", home / ".clinerules"),
        "codex": (home / ".codex", ws / ".codex"),
        "windsurf": (ws / ".windsurfrules", home / ".windsurfrules", home / ".codeium" / "windsurf"),
        "copilot": (ws / ".github",),
        "aider": (ws / ".aider.conventions.md", home / ".aider.conventions.md"),
        "zed": (ws / ".rules", home / ".config" / "zed", home / "AppData" / "Roaming" / "Zed"),  # noqa: 91
        "kiro": (ws / ".kiro", home / ".kiro"),
    }
    if tool_name in known_indicators:
        return any(ind.exists() for ind in known_indicators[tool_name])
    return dest.parent.exists()


def sync_rules(source: Path | None, ws: Path, dry_run: bool, *, global_only: bool = False) -> int:
    targets = get_rule_targets(ws, global_only=True) if global_only else get_rule_targets(ws)
    home = get_user_home()
    if source is not None:
        src_file = source
    elif TEMPLATE_PATH.is_file():
        src_file = TEMPLATE_PATH
    else:
        src_file = find_most_recent_source(targets)

    if src_file is None or not src_file.is_file():
        sys.stderr.write("No existing rule file found to synchronize from.\n")
        return 1

    raw_text = src_file.read_text(encoding="utf-8", errors="replace")
    core_rules = strip_frontmatter(raw_text)
    expanded_rules = expand_template_variables(_MANAGED.sub("", core_rules) if global_only else core_rules)
    personal_file = home / "AGENTS.md"
    personal_rules = ""
    if global_only and personal_file.is_file() and personal_file.resolve() != src_file.resolve():
        personal_rules = _MANAGED.sub("", personal_file.read_text(encoding="utf-8-sig")).strip()

    synced_count = 0
    seen_paths: set[Path] = set()
    for tool_name, paths in targets.items():
        for dest in paths:
            resolved_dest = dest.resolve()
            if resolved_dest in seen_paths or resolved_dest == src_file.resolve():
                continue
            seen_paths.add(resolved_dest)
            if not _should_sync_target(tool_name, dest, home if global_only else ws, home) and not (
                global_only and (tool_name in {"personal", "copilot", "roo", "continue", "opencode"} or tool_name == "pi" and (home / ".pi").is_dir())
            ):
                continue
            combined = expanded_rules
            if personal_rules and dest != personal_file:
                combined = f"{combined.rstrip()}\n\n{personal_rules}\n"
            new_text = format_for_target(dest, combined)
            if dest.is_file():
                before_text = dest.read_text(encoding="utf-8-sig", errors="replace")
                block = _MANAGED.search(before_text)
                if before_text == new_text or block and block.group(1).strip() == strip_frontmatter(new_text).strip():
                    continue
                install_file(dest, new_text, default_action="append", dry_run=dry_run)
                if dry_run or dest.read_text(encoding="utf-8-sig", errors="replace") != before_text:
                    synced_count += 1
            elif dry_run:
                print(f"[DRY-RUN] Would update: {dest}")
                synced_count += 1
            else:
                if global_only:
                    install_file(dest, new_text, default_action="append")
                else:
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_text(new_text, encoding="utf-8")
                    print(f"[OK] Synced {tool_name} rule: {dest}")
                synced_count += 1

    print(f"Synchronization complete. Updated {synced_count} file(s) from {src_file}.")
    return 0


def _resolve_blueprint_pairs(ws: Path) -> list[tuple[Path, Path]]:
    pairs: list[tuple[Path, Path]] = []
    license_tpl = get_resource_path("templates", "repo_blueprint", "LICENSE_MIT.txt")
    if (ws / "LICENSE").is_file() and license_tpl.is_file():
        pairs.append((ws / "LICENSE", license_tpl))

    security_tpl = get_resource_path("templates", "repo_blueprint", "SECURITY_TEMPLATE.md")
    if (ws / "SECURITY.md").is_file() and security_tpl.is_file():
        pairs.append((ws / "SECURITY.md", security_tpl))

    astryx_tokens = get_resource_path("packages", "astryx-ui", "src", "themeTokens.css")
    tokens_tpl = astryx_tokens if astryx_tokens.is_file() else get_resource_path("templates", "ui_craft", "themeTokens.css")
    if tokens_tpl.is_file():
        for candidate in (ws / "ui" / "src" / "themeTokens.css", ws / "frontend" / "src" / "themeTokens.css"):
            if candidate.is_file():
                pairs.append((candidate, tokens_tpl))
    return pairs


def _normalized_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")


def check_repo_drift(ws: Path, *, apply_updates: bool = False) -> tuple[int, list[str]]:
    """Verify downstream workspace files match canonical `ai-dev-tools` templates."""
    drifted: list[str] = []
    resolved_ws = ws.resolve()
    resolved_root = REPO_ROOT.resolve()

    for target_file, template_file in _resolve_blueprint_pairs(resolved_ws):
        if target_file.resolve() == template_file.resolve():
            continue
        if target_file.name == "SECURITY.md":
            expected = _normalized_text(template_file).replace("{{REPO_NAME}}", resolved_ws.name).replace("<repo>", resolved_ws.name)
            actual = _normalized_text(target_file)
            matches = actual.strip() == expected.strip() or ("## Supported Versions" in actual and "DontKwo" in actual)
        else:
            matches = _normalized_text(target_file) == _normalized_text(template_file)
        if not matches:
            rel = target_file.relative_to(resolved_ws).as_posix()
            drifted.append(rel)
            if apply_updates:
                new_text = _normalized_text(template_file)
                if target_file.name == "SECURITY.md":
                    new_text = new_text.replace("{{REPO_NAME}}", resolved_ws.name).replace("<repo>", resolved_ws.name)
                target_file.write_text(new_text, encoding="utf-8", newline="\n")

    ci_file = resolved_ws / ".github" / "workflows" / "ci.yml"
    if ci_file.is_file() and resolved_ws != resolved_root:
        ci_text = ci_file.read_text(encoding="utf-8", errors="replace")
        if "DontKwo/ai-dev-tools/.github/workflows/reusable-" not in ci_text and ".toolchain/ai-dev-tools" not in ci_text:
            drifted.append(".github/workflows/ci.yml")

    if drifted:
        prefix = "[FIXED]" if apply_updates else "[DRIFT]"
        for rel in drifted:
            print(f"{prefix} {rel}")
        return (0 if apply_updates else 1), drifted

    print("[OK] Repository templates and design tokens match ai-dev-tools.")
    return 0, []


def main() -> None:
    parser = argparse.ArgumentParser(description="Synchronize rule files and check template drift.")
    parser.add_argument("--source", type=Path, default=None, help="Specific source file to copy from")
    parser.add_argument("--workspace", type=Path, default=Path.cwd(), help="Target workspace path")
    parser.add_argument("--dry-run", action="store_true", help="Preview sync actions without writing")
    parser.add_argument("--global", action="store_true", dest="global_only", help="Sync installed tools and preserve personal rules without writing to projects")
    parser.add_argument("--check", action="store_true", help="Check downstream template/token/CI drift and exit non-zero on mismatch")
    parser.add_argument("--apply", action="store_true", help="Apply canonical template updates when drifting files are found")
    args = parser.parse_args()

    if args.check or args.apply:
        code, _ = check_repo_drift(args.workspace, apply_updates=args.apply)
        sys.exit(code)

    sys.exit(sync_rules(args.source, args.workspace, args.dry_run, global_only=args.global_only))


if __name__ == "__main__":
    main()
