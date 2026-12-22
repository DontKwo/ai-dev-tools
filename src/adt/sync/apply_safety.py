"""Workspace boundary checks, atomic writes, collision-safe backups, and manifest paths."""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from adt.paths import get_package_root
from adt.utils import get_user_home

REPO_ROOT = get_package_root()
STATE_MANIFEST_FILE = ".adt-state.json"
BEGIN_MARKER = "<!-- BEGIN AI-DEV-TOOLS -->"
END_MARKER = "<!-- END AI-DEV-TOOLS -->"


@dataclass
class RuleActionItem:
    tool_key: str
    target_path: str
    action_type: str
    file_exists: bool
    existing_bytes: int
    data_loss_risk: bool
    risk_description: str
    explanation: str
    content: str
    planned_content: str = ""
    diff: str = ""


@dataclass
class ConfigExecutionPlan:
    workspace_path: str
    scope: str
    write_mode: str
    profile_name: str
    rule_actions: list[RuleActionItem]
    mcp_enabled: bool
    skills_enabled: bool
    skill_bundle: str
    git_hook_enabled: bool
    git_hook_command: str


def validate_workspace_path(target_path: Path, workspace_dir: Path) -> Path:
    resolved_target = target_path.resolve()
    resolved_workspace = workspace_dir.resolve()
    try:
        resolved_target.relative_to(resolved_workspace)
    except ValueError as exc:
        raise ValueError(
            f"Security error: target '{target_path}' escapes workspace boundary '{workspace_dir}'"
        ) from exc
    return resolved_target


def atomic_write_text(dest: Path, content: str, encoding: str = "utf-8") -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    temp_name = f".{dest.name}.adt_tmp_{os.getpid()}_{uuid4().hex[:6]}"
    temp_file = dest.parent / temp_name
    try:
        with open(temp_file, "w", encoding=encoding, newline="") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_file, dest)
    except (OSError, UnicodeError):
        if temp_file.exists():
            try:
                temp_file.unlink()
            except OSError as cleanup_err:
                _ = cleanup_err
        raise


def create_safe_backup(target_file: Path) -> Path:
    base_backup = target_file.with_suffix(target_file.suffix + ".bak")
    if not base_backup.exists():
        backup_destination = base_backup
    else:
        counter = 1
        while True:
            candidate = target_file.with_name(f"{target_file.name}.bak.{counter}")
            if not candidate.exists():
                backup_destination = candidate
                break
            counter += 1

    shutil.copy2(target_file, backup_destination)
    if backup_destination.stat().st_size != target_file.stat().st_size:
        backup_destination.unlink()
        raise OSError(f"Backup verification failed: byte mismatch on {backup_destination}")
    return backup_destination




def _record_manifest_path(target_path: Path, workspace_directory: Path) -> str:
    resolved_target = target_path.resolve()
    resolved_ws = workspace_directory.resolve()
    try:
        return str(resolved_target.relative_to(resolved_ws))
    except ValueError:
        return str(resolved_target)


def _resolve_manifest_path(raw_path: str, resolved_workspace: Path, allow_home: bool = False) -> Path:
    candidate = Path(raw_path)
    if candidate.is_absolute():
        resolved = candidate.resolve()
    else:
        resolved = (resolved_workspace / candidate).resolve()
    try:
        resolved.relative_to(resolved_workspace)
        return resolved
    except ValueError:
        if allow_home:
            resolved_home = get_user_home().resolve()
            try:
                resolved.relative_to(resolved_home)
                return resolved
            except ValueError as home_err:
                _ = home_err
    raise ValueError(f"Security error: manifest path '{raw_path}' escapes allowed boundary")


