#!/usr/bin/env python3
"""Synchronize AI rule files across Claude, Gemini, Cursor, Cline, and Codex."""

import argparse
import re
import shutil
import stat
import sys
from pathlib import Path

if __package__ in (None, ""):
    _pkg_parent = str(Path(__file__).resolve().parent.parent)
    if _pkg_parent not in sys.path:
        sys.path.insert(0, _pkg_parent)

from scripts.configure import install_file
from scripts.paths import get_package_root, get_resource_path, get_scripts_dir
from scripts.utils import IS_WINDOWS, format_command_path, get_user_home

REPO_ROOT = get_package_root()
TEMPLATE_PATH = get_resource_path("templates", "INSTRUCTIONS_TEMPLATE.md")
ENGINEERING_PATH = get_resource_path("templates", "ENGINEERING_RULES.md")
PYTHON_RULES_PATH = get_resource_path("templates", "PYTHON_RULES.md")
LINTER_SCRIPT = get_scripts_dir() / "ai_linter.py"


def get_rule_targets(ws: Path) -> dict[str, list[Path]]:
    home = get_user_home()
    zed_global = (
        home / "AppData" / "Roaming" / "Zed" / "AGENTS.md"  # noqa: 91
        if IS_WINDOWS
        else home / ".config" / "zed" / "AGENTS.md"
    )
    return {
        "claude": [home / ".claude" / "CLAUDE.md", ws / "CLAUDE.md"],
        "gemini": [home / ".gemini" / "GEMINI.md", ws / "GEMINI.md"],
        "antigravity": [
            home / ".gemini" / "config" / "AGENTS.md",
            home / ".gemini" / "antigravity" / "rules" / "user_rules.md",
            ws / "AGENTS.md",
            ws / ".agent" / "rules" / "user_rules.md",
            ws / ".agents" / "rules" / "user_rules.md",
        ],
        "cursor": [
            home / ".cursor" / "rules" / "developer-rules.mdc",
            home / ".cursorrules",
            ws / ".cursor" / "rules" / "developer-rules.mdc",
            ws / ".cursorrules",
        ],
        "cline": [home / ".clinerules", ws / ".clinerules"],
        "codex": [home / ".codex" / "instructions.md", ws / "AGENTS.md"],
        "windsurf": [home / ".windsurfrules", ws / ".windsurfrules"],
        "copilot": [ws / ".github" / "copilot-instructions.md"],
        "aider": [home / ".aider.conventions.md", ws / ".aider.conventions.md"],
        "zed": [zed_global, ws / ".rules"],
        "kiro": [home / ".kiro" / "steering" / "ai-dev-tools.md", ws / ".kiro" / "steering" / "ai-dev-tools.md"],
    }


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


def sync_rules(source: Path | None, ws: Path, dry_run: bool) -> int:
    targets = get_rule_targets(ws)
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
    expanded_rules = expand_template_variables(core_rules)

    synced_count = 0
    seen_paths: set[Path] = set()
    for tool_name, paths in targets.items():
        for dest in paths:
            resolved_dest = dest.resolve()
            if resolved_dest in seen_paths or resolved_dest == src_file.resolve():
                continue
            seen_paths.add(resolved_dest)
            if not _should_sync_target(tool_name, dest, ws, home):
                continue
            new_text = format_for_target(dest, expanded_rules)
            if dest.is_file():
                before_text = dest.read_text(encoding="utf-8", errors="replace")
                if before_text == new_text:
                    continue
                install_file(dest, new_text, default_action="append", dry_run=dry_run)
                if dry_run or dest.read_text(encoding="utf-8", errors="replace") != before_text:
                    synced_count += 1
            elif dry_run:
                print(f"[DRY-RUN] Would update: {dest}")
                synced_count += 1
            else:
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(new_text, encoding="utf-8")
                print(f"[OK] Synced {tool_name} rule: {dest}")
                synced_count += 1

    print(f"Synchronization complete. Updated {synced_count} file(s) from {src_file}.")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Synchronize rule files across all AI tools.")
    parser.add_argument("--source", type=Path, default=None, help="Specific source file to copy from")
    parser.add_argument("--workspace", type=Path, default=Path.cwd(), help="Target workspace path")
    parser.add_argument("--dry-run", action="store_true", help="Preview sync actions without writing")
    args = parser.parse_args()

    sys.exit(sync_rules(args.source, args.workspace, args.dry_run))


if __name__ == "__main__":
    main()
