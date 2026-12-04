#!/usr/bin/env python3
"""Snapshot Checkpoint & Rollback Manager for AI Refactoring.
Takes instant lightweight snapshots of workspace files before letting AI tools edit code,
enabling one-key rollback and diff previews if an AI hallucinates or breaks tests.
"""
import argparse
import datetime
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

CHECKPOINT_DIR = Path(".ai_checkpoints")
IGNORE_DIRS = {".git", ".venv", "venv", "__pycache__", ".ai_checkpoints", "node_modules", "dist", "build"}
MAX_CHECKPOINT_FILE_BYTES = 5 * 1024 * 1024

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except OSError:
        sys.stdout = sys.stdout


def get_checkpoint_dir(workspace: Path) -> Path:
    return workspace / ".ai_checkpoints"


def _validate_checkpoint_name(cp_dir: Path, name: str) -> Path:
    cleaned = name.strip()
    if not cleaned or "/" in cleaned or "\\" in cleaned or ".." in cleaned or cleaned in (".", ".."):
        raise ValueError(f"Invalid checkpoint name '{name}'")
    candidate = (cp_dir / f"{cleaned}.json").resolve()
    cp_resolved = cp_dir.resolve()
    try:
        candidate.relative_to(cp_resolved)
    except ValueError as err:
        raise ValueError(f"Checkpoint name '{name}' escapes checkpoint directory") from err
    return candidate


def _collect_workspace_text_files(ws: Path) -> dict[str, str]:
    captured: dict[str, str] = {}
    ws_resolved = ws.resolve()
    for cur_root, dirs, filenames in os.walk(ws_resolved, followlinks=False):
        cur_path = Path(cur_root)
        dirs[:] = sorted(d for d in dirs if d not in IGNORE_DIRS and not (cur_path / d).is_symlink())
        for fname in sorted(filenames):
            fpath = cur_path / fname
            if fpath.is_symlink() or not fpath.is_file():
                continue
            try:
                if fpath.stat().st_size > MAX_CHECKPOINT_FILE_BYTES:
                    continue
                with open(fpath, "rb") as fh:
                    if b"\x00" in fh.read(1024):
                        continue
                rel = fpath.relative_to(ws_resolved).as_posix()
                captured[rel] = fpath.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
    return captured


def _atomic_write_json(dest: Path, payload: dict[str, Any]) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, indent=2)
    fd, tmp_name = tempfile.mkstemp(prefix=".cp_", suffix=".tmp", dir=str(dest.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        os.replace(tmp_name, dest)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError as cleanup_err:
            _ = cleanup_err
        raise


def list_checkpoints(ws: Path) -> list[dict[str, Any]]:
    cp_dir = get_checkpoint_dir(ws)
    if not cp_dir.is_dir():
        return []

    checkpoints: list[dict[str, Any]] = []
    entries: list[tuple[float, Path]] = []
    for p in cp_dir.glob("*.json"):
        try:
            if p.is_file():
                entries.append((p.stat().st_mtime, p))
        except OSError:
            continue
    for _, fpath in sorted(entries, key=lambda item: item[0], reverse=True):
        try:
            data = json.loads(fpath.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                checkpoints.append(data)
        except (OSError, json.JSONDecodeError, UnicodeDecodeError):
            continue
    return checkpoints


def save_checkpoint(ws: Path, name: str | None = None) -> str:
    cp_dir = get_checkpoint_dir(ws)
    cp_dir.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    clean_name = (name if name is not None else f"snapshot_{timestamp}").strip().replace(" ", "_")
    target_file = _validate_checkpoint_name(cp_dir, clean_name)

    captured_files = _collect_workspace_text_files(ws)
    checkpoint_data = {
        "name": clean_name,
        "timestamp": datetime.datetime.now().isoformat(),
        "total_files": len(captured_files),
        "files": captured_files,
    }
    _atomic_write_json(target_file, checkpoint_data)
    return clean_name


def _resolve_checkpoint_file(cp_dir: Path, name: str | None) -> Path | None:
    if name:
        return _validate_checkpoint_name(cp_dir, name)
    candidates: list[tuple[float, Path]] = []
    for p in cp_dir.glob("*.json"):
        try:
            if p.is_file():
                candidates.append((p.stat().st_mtime, p))
        except OSError:
            continue
    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0], reverse=True)
    return candidates[0][1]


def restore_checkpoint(ws: Path, name: str | None = None) -> bool:
    cp_dir = get_checkpoint_dir(ws)
    if not cp_dir.is_dir():
        sys.stderr.write(f"Error: No checkpoints found in {cp_dir}\n")
        return False

    try:
        target_file = _resolve_checkpoint_file(cp_dir, name)
    except ValueError as err:
        sys.stderr.write(f"Error: {err}\n")
        return False

    if target_file is None or not target_file.is_file():
        sys.stderr.write(f"Error: Checkpoint '{name or 'latest'}' does not exist.\n")
        return False

    try:
        data = json.loads(target_file.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not isinstance(data.get("files"), dict):
            raise ValueError("Invalid checkpoint structure")
    except (OSError, json.JSONDecodeError, UnicodeDecodeError, ValueError) as err:
        sys.stderr.write(f"Error reading checkpoint: {err}\n")
        return False

    ws_resolved = ws.resolve()
    restored_count = 0
    for rel_path, content in data["files"].items():
        if not isinstance(rel_path, str) or not isinstance(content, str):
            continue
        rel_obj = Path(rel_path)
        if rel_obj.is_absolute():
            sys.stderr.write(f"Error: Refusing absolute path in checkpoint: {rel_path}\n")
            return False
        file_path = (ws_resolved / rel_obj).resolve()
        try:
            file_path.relative_to(ws_resolved)
        except ValueError:
            sys.stderr.write(f"Error: Refusing path traversal in checkpoint: {rel_path}\n")
            return False
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_text(content, encoding="utf-8")
        restored_count += 1

    sys.stdout.write(f"[OK] Restored checkpoint '{data.get('name')}' ({restored_count} files restored).\n")
    return True


def diff_checkpoint(ws: Path, name: str | None = None) -> bool:
    cp_dir = get_checkpoint_dir(ws)
    if not cp_dir.is_dir():
        sys.stderr.write("No checkpoints found.\n")
        return False

    try:
        target_file = _resolve_checkpoint_file(cp_dir, name)
    except ValueError as err:
        sys.stderr.write(f"Error: {err}\n")
        return False

    if target_file is None or not target_file.is_file():
        sys.stderr.write(f"Error: Checkpoint '{name or 'latest'}' does not exist.\n")
        return False

    try:
        data = json.loads(target_file.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not isinstance(data.get("files"), dict):
            raise ValueError("Invalid checkpoint structure")
    except (OSError, json.JSONDecodeError, UnicodeDecodeError, ValueError) as err:
        sys.stderr.write(f"Error reading checkpoint: {err}\n")
        return False

    saved_files = {k.replace("\\", "/"): v for k, v in data["files"].items() if isinstance(k, str) and isinstance(v, str)}
    current_files = _collect_workspace_text_files(ws)

    modified: list[str] = []
    added: list[str] = []
    deleted: list[str] = []

    for rel, saved_content in saved_files.items():
        if rel not in current_files:
            deleted.append(rel)
        elif current_files[rel] != saved_content:
            modified.append(rel)

    for rel in current_files:
        if rel not in saved_files:
            added.append(rel)

    sys.stdout.write(f"--- Differences against Checkpoint: {data.get('name')} ({data.get('timestamp')}) ---\n")
    if not modified and not added and not deleted:
        sys.stdout.write("[OK] Workspace matches checkpoint exactly. Zero changes.\n")
        return True

    if modified:
        sys.stdout.write(f"\n[~] Modified ({len(modified)}):\n")
        for f in modified:
            sys.stdout.write(f"  * {f}\n")
    if added:
        sys.stdout.write(f"\n[+] Added ({len(added)}):\n")
        for f in added:
            sys.stdout.write(f"  + {f}\n")
    if deleted:
        sys.stdout.write(f"\n[-] Deleted ({len(deleted)}):\n")
        for f in deleted:
            sys.stdout.write(f"  - {f}\n")
    return True


def clear_checkpoints(ws: Path) -> None:
    cp_dir = get_checkpoint_dir(ws)
    if cp_dir.exists():
        shutil.rmtree(cp_dir)
        sys.stdout.write("[OK] All saved checkpoints removed.\n")
    else:
        sys.stdout.write("No checkpoints exist.\n")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Snapshot Checkpoint & Rollback Manager for AI Code Edits"
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    save_parser = subparsers.add_parser("save", help="Create an instant workspace checkpoint")
    save_parser.add_argument("name", nargs="?", help="Optional checkpoint name")

    restore_parser = subparsers.add_parser("restore", help="Restore workspace to a checkpoint")
    restore_parser.add_argument("name", nargs="?", help="Checkpoint name (default: most recent)")

    diff_parser = subparsers.add_parser("diff", help="View changes compared to a checkpoint")
    diff_parser.add_argument("name", nargs="?", help="Checkpoint name (default: most recent)")

    subparsers.add_parser("list", help="List all available checkpoints")
    subparsers.add_parser("clear", help="Clear all stored checkpoints")

    args = parser.parse_args()
    ws = Path.cwd()

    if args.command == "save":
        try:
            saved_name = save_checkpoint(ws, args.name)
        except ValueError as err:
            sys.stderr.write(f"Error: {err}\n")
            return 1
        sys.stdout.write(f"[OK] Checkpoint saved: '{saved_name}'\n")
    elif args.command == "restore":
        if not restore_checkpoint(ws, args.name):
            return 1
    elif args.command == "diff":
        if not diff_checkpoint(ws, args.name):
            return 1
    elif args.command == "list":
        cps = list_checkpoints(ws)
        if not cps:
            sys.stdout.write("No saved checkpoints found.\n")
        else:
            sys.stdout.write(f"Saved Checkpoints ({len(cps)}):\n")
            for checkpoint_info in cps:
                sys.stdout.write(
                    f"  * {checkpoint_info.get('name')}  [{checkpoint_info.get('timestamp')}]  ({checkpoint_info.get('total_files')} files)\n"
                )
    elif args.command == "clear":
        clear_checkpoints(ws)

    return 0


if __name__ == "__main__":
    sys.exit(main())
