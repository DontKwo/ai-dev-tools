"""Context Mode runtime: bounded subprocess execution, SQLite FTS5 indexing, and compaction continuity."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from typing import Any

from adt.context.token_compressor import compress_command_output  # noqa: 12
from adt.utils import IS_WINDOWS, configure_utf8_stdio

configure_utf8_stdio()
_CREATION_FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0) if IS_WINDOWS else 0

DEFAULT_DB_NAME = ".ai_context_index.sqlite"
INDEXABLE_SUFFIXES = {
    ".py", ".ts", ".tsx", ".js", ".jsx", ".rs", ".kt", ".java", ".cs", ".ps1",
    ".go", ".c", ".cpp", ".h", ".hpp", ".dart", ".swift", ".vue", ".svelte", ".sql", ".rb", ".php",
    ".md", ".txt", ".yaml", ".yml", ".toml", ".json", ".html", ".css", ".sh",
}
SKIP_DIRS = {
    ".git", ".venv", "venv", "node_modules", "__pycache__", "dist", "build",
    "target", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".gradle", ".ai_checkpoints",
    ".agent", ".agents", ".claude", ".cline", ".codex", ".cursor", ".windsurf",
    ".next", ".nuxt", "coverage", ".tox", ".eggs", "out",
}


def _open_db(root_dir: Path, db_path: Path | None = None) -> sqlite3.Connection:
    """Open or initialize SQLite database containing FTS5 index and session events."""
    resolved_db = (db_path or (root_dir / DEFAULT_DB_NAME)).resolve()
    resolved_db.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(resolved_db))
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=5000")
    conn.execute(
        "CREATE VIRTUAL TABLE IF NOT EXISTS docs_fts "
        "USING fts5(rel_path, title, body, tokenize='porter unicode61')"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS files_meta "
        "(rel_path TEXT PRIMARY KEY, mtime REAL NOT NULL, size INTEGER NOT NULL)"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS session_events "
        "(id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, event_type TEXT NOT NULL, "
        "detail TEXT NOT NULL, files_json TEXT NOT NULL)"
    )
    conn.commit()
    return conn


def _open_db_readonly(resolved_db: Path) -> sqlite3.Connection | None:
    if not resolved_db.is_file():
        return None
    conn = sqlite3.connect(f"file:{resolved_db}?mode=ro", uri=True)
    conn.execute("PRAGMA busy_timeout=5000")
    return conn


def ctx_execute(
    cmd: list[str],
    cwd: Path | None = None,
    max_lines: int = 80,
    timeout_sec: int = 60,
    env: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Run subprocess without shell and distill verbose output into a bounded summary."""
    if not cmd:
        return {"exit_code": 1, "summary": "No command provided.", "original_chars": 0, "compressed_chars": 20, "savings_pct": 0.0}

    try:
        proc = subprocess.run(
            cmd,
            cwd=str(cwd) if cwd else None,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_sec,
            creationflags=_CREATION_FLAGS,
            check=False,
        )
    except subprocess.TimeoutExpired:
        msg = f"Command timed out after {timeout_sec}s: {' '.join(cmd)}"
        return {"exit_code": 124, "summary": msg, "original_chars": 0, "compressed_chars": len(msg), "savings_pct": 0.0}
    except OSError as err:
        msg = f"Command execution failed: {err}"
        return {"exit_code": 1, "summary": msg, "original_chars": 0, "compressed_chars": len(msg), "savings_pct": 0.0}
    raw_combined = proc.stdout + (("\n" + proc.stderr) if proc.stderr else "")
    compressed_text, savings_ratio = compress_command_output(" ".join(cmd), raw_combined)
    lines = compressed_text.splitlines()
    if max_lines > 0 and len(lines) > max_lines:
        if max_lines < 10:
            lines = lines[:max_lines]
        else:
            head_count = max_lines // 2
            tail_count = max_lines - head_count
            omitted = len(lines) - max_lines
            lines = lines[:head_count] + [f"... [{omitted} lines omitted by ctx_execute] ..."] + lines[-tail_count:]
    summary = "\n".join(lines)
    return {
        "exit_code": proc.returncode,
        "summary": summary,
        "original_chars": len(raw_combined),
        "compressed_chars": len(summary),
        "savings_pct": round(savings_ratio * 100.0, 1),
    }


def index_workspace(root_dir: Path, db_path: Path | None = None) -> dict[str, int]:
    """Index repository text files incrementally into SQLite FTS5 for fast snippet retrieval."""
    resolved_root = root_dir.resolve()
    conn = _open_db(resolved_root, db_path=db_path)
    try:
        existing_meta = {
            row[0]: (float(row[1]), int(row[2]))
            for row in conn.execute("SELECT rel_path, mtime, size FROM files_meta").fetchall()
        }
        seen_paths: set[str] = set()
        indexed_count = 0
        skipped_count = 0

        for dirpath, dirnames, filenames in os.walk(resolved_root):
            dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
            cur_dir = Path(dirpath)
            for fname in sorted(filenames):
                candidate = cur_dir / fname
                if candidate.suffix.lower() not in INDEXABLE_SUFFIXES:
                    continue
                try:
                    stat_info = candidate.stat()
                except OSError:
                    continue
                if stat_info.st_size > 256_000:
                    continue
                rel_path = candidate.relative_to(resolved_root).as_posix()
                seen_paths.add(rel_path)
                prev_meta = existing_meta.get(rel_path)
                if prev_meta and abs(prev_meta[0] - stat_info.st_mtime) < 1e-3 and prev_meta[1] == int(stat_info.st_size):
                    skipped_count += 1
                    continue
                try:
                    with open(candidate, "rb") as fh:
                        if b"\x00" in fh.read(1024):
                            seen_paths.discard(rel_path)
                            continue
                except OSError:
                    continue
                text = candidate.read_text(encoding="utf-8", errors="replace")
                first_line = text.splitlines()[0].strip() if text.splitlines() else candidate.name
                conn.execute("DELETE FROM docs_fts WHERE rel_path = ?", (rel_path,))
                conn.execute(
                    "INSERT INTO docs_fts (rel_path, title, body) VALUES (?, ?, ?)",
                    (rel_path, first_line[:120], text),
                )
                conn.execute(
                    "INSERT OR REPLACE INTO files_meta (rel_path, mtime, size) VALUES (?, ?, ?)",
                    (rel_path, float(stat_info.st_mtime), int(stat_info.st_size)),
                )
                indexed_count += 1

        stale_paths = set(existing_meta.keys()) - seen_paths
        for stale in stale_paths:
            conn.execute("DELETE FROM docs_fts WHERE rel_path = ?", (stale,))
            conn.execute("DELETE FROM files_meta WHERE rel_path = ?", (stale,))
        conn.commit()
        return {"indexed": indexed_count, "unchanged": skipped_count, "removed": len(stale_paths)}
    finally:
        conn.close()


def ctx_exec_script(
    language: str,
    code: str,
    cwd: Path | None = None,
    max_lines: int = 80,
    timeout_sec: int = 60,
) -> dict[str, Any]:
    """Execute an inline analysis script in a temporary directory and return bounded output."""
    lang = language.strip().lower()
    if not code.strip():
        return {"exit_code": 1, "summary": "No script code provided.", "original_chars": 0, "compressed_chars": 24, "savings_pct": 0.0}

    clean_env = {k: v for k, v in os.environ.items() if k not in ("NODE_OPTIONS", "PYTHONINSPECT", "PYTHONSTARTUP")}
    with tempfile.TemporaryDirectory(prefix="adt-ctx-run-") as tmp_dir:
        tmp_root = Path(tmp_dir)
        if lang in ("python", "py"):
            script_path = tmp_root / "snippet.py"
            script_path.write_text(code, encoding="utf-8")
            cmd = [sys.executable, str(script_path)]
        elif lang in ("javascript", "js", "node"):
            node_bin = shutil.which("node")
            if not node_bin:
                msg = "Node.js runtime not found on PATH."
                return {"exit_code": 1, "summary": msg, "original_chars": 0, "compressed_chars": len(msg), "savings_pct": 0.0}
            script_path = tmp_root / "snippet.mjs"
            script_path.write_text(code, encoding="utf-8")
            cmd = [node_bin, str(script_path)]
        elif lang in ("powershell", "pwsh"):
            ps_bin = shutil.which("pwsh") or shutil.which("powershell")
            if not ps_bin:
                msg = "PowerShell runtime not found on PATH."
                return {"exit_code": 1, "summary": msg, "original_chars": 0, "compressed_chars": len(msg), "savings_pct": 0.0}
            script_path = tmp_root / "snippet.ps1"
            script_path.write_text(code, encoding="utf-8")
            cmd = [ps_bin, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script_path)]
        elif lang in ("shell", "sh", "bash"):
            sh_bin = shutil.which("bash") or shutil.which("sh")
            if not sh_bin:
                msg = "POSIX shell runtime not found on PATH."
                return {"exit_code": 1, "summary": msg, "original_chars": 0, "compressed_chars": len(msg), "savings_pct": 0.0}
            script_path = tmp_root / "snippet.sh"
            script_path.write_text(code, encoding="utf-8")
            cmd = [sh_bin, str(script_path)]
        else:
            msg = f"Unsupported script language: {language}"
            return {"exit_code": 1, "summary": msg, "original_chars": 0, "compressed_chars": len(msg), "savings_pct": 0.0}
        return ctx_execute(cmd, cwd=cwd, max_lines=max_lines, timeout_sec=timeout_sec, env=clean_env)


def _sanitize_fts_query(query_text: str, prefix: bool = False) -> str:
    """Convert raw user query text into safe FTS5 search tokens (exact or prefix)."""
    tokens = re.findall(r"[^\W]+", query_text)
    if prefix:
        return " ".join(f'"{tok}"*' if len(tok) >= 2 else f'"{tok}"' for tok in tokens)
    return " ".join(f'"{tok}"' for tok in tokens)


def search_index(
    query: str,
    root_dir: Path,
    limit: int = 8,
    db_path: Path | None = None,
    auto_index: bool = True,
) -> list[dict[str, Any]]:
    """Query local FTS5 index with BM25 ranking and prefix fallback."""
    resolved_root = root_dir.resolve()
    resolved_db = (db_path or (resolved_root / DEFAULT_DB_NAME)).resolve()
    if auto_index:
        index_workspace(resolved_root, db_path=resolved_db)

    fts_query = _sanitize_fts_query(query)
    if not fts_query:
        return []

    conn = _open_db_readonly(resolved_db)
    if conn is None:
        return []
    try:
        sql = (
            "SELECT rel_path, title, snippet(docs_fts, 2, '>>>', '<<<', '...', 20), bm25(docs_fts) "
            "FROM docs_fts WHERE docs_fts MATCH ? ORDER BY bm25(docs_fts) LIMIT ?"
        )
        rows = conn.execute(sql, (fts_query, max(1, limit))).fetchall()
        if not rows:
            prefix_query = _sanitize_fts_query(query, prefix=True)
            if prefix_query and prefix_query != fts_query:
                rows = conn.execute(sql, (prefix_query, max(1, limit))).fetchall()
        return [
            {"path": row[0], "title": row[1], "snippet": row[2], "score": round(float(row[3]), 4)}
            for row in rows
        ]
    except sqlite3.Error as err:
        sys.stderr.write(f"[context_mode] Search error: {err}\n")
        return []
    finally:
        conn.close()


def record_session_event(
    root_dir: Path,
    event_type: str,
    detail: str,
    files: list[str] | None = None,
    db_path: Path | None = None,
) -> None:
    """Persist compact session continuity events for post-compaction recovery."""
    resolved_root = root_dir.resolve()
    conn = _open_db(resolved_root, db_path=db_path)
    try:
        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        conn.execute(
            "INSERT INTO session_events (ts, event_type, detail, files_json) VALUES (?, ?, ?, ?)",
            (now_iso, event_type, detail, json.dumps(files or [])),
        )
        conn.commit()
    finally:
        conn.close()


def build_continuity_summary(
    root_dir: Path,
    limit: int = 20,
    db_path: Path | None = None,
) -> str:
    """Emit concise session recovery markdown combining recent events and live git state."""
    resolved_root = root_dir.resolve()
    conn = _open_db(resolved_root, db_path=db_path)
    try:
        rows = conn.execute(
            "SELECT ts, event_type, detail, files_json FROM session_events ORDER BY id DESC LIMIT ?",
            (max(1, limit),),
        ).fetchall()
    finally:
        conn.close()

    git_stdout = ""
    try:
        git_res = subprocess.run(
            ["git", "status", "-sb"],
            cwd=str(resolved_root),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
            check=False,
        )
        if git_res.returncode == 0 and git_res.stdout.strip():
            git_stdout = git_res.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        git_stdout = ""
    lines = [f"# Session Continuity Summary: {resolved_root.name}"]
    if git_stdout:
        lines.append("## Git State")
        lines.extend(git_stdout.splitlines()[:15])
    lines.append("## Recent Events")
    if not rows:
        lines.append("- No recorded session events yet.")
    else:
        for ts_val, ev_type, detail, files_raw in reversed(rows):
            file_list = json.loads(files_raw) if files_raw else []
            files_suffix = f" ({', '.join(file_list)})" if file_list else ""
            lines.append(f"- [{ts_val}] `{ev_type}`: {detail}{files_suffix}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for Context Mode bounded execution, FTS5 search, and session logs."""
    parser = argparse.ArgumentParser(description="Context Mode token-saving workspace utility.")
    sub = parser.add_subparsers(dest="cmd")

    exec_p = sub.add_parser("exec", help="Execute command with compressed bounded output")
    exec_p.add_argument("--cwd", type=Path, default=Path.cwd())
    exec_p.add_argument("--max-lines", type=int, default=80)
    exec_p.add_argument("command", nargs=argparse.REMAINDER)

    run_p = sub.add_parser("run", help="Run inline python/javascript/powershell/shell snippet with bounded output")
    run_p.add_argument("--lang", "-l", default="python", help="Language: python, javascript, powershell, shell")
    run_p.add_argument("--cwd", type=Path, default=Path.cwd())
    run_p.add_argument("--max-lines", type=int, default=80)
    run_p.add_argument("code", help="Inline script code to execute")

    idx_p = sub.add_parser("index", help="Index repository files into SQLite FTS5")
    idx_p.add_argument("target", nargs="?", type=Path, default=Path.cwd())

    search_p = sub.add_parser("search", help="Search SQLite FTS5 index with BM25 ranking")
    search_p.add_argument("query", help="Search keywords")
    search_p.add_argument("target", nargs="?", type=Path, default=Path.cwd())
    search_p.add_argument("--limit", type=int, default=8)
    search_p.add_argument("--reindex", action="store_true")

    rec_p = sub.add_parser("record", help="Record compaction continuity event")
    rec_p.add_argument("event_type", help="Event category (edit, test, commit, note)")
    rec_p.add_argument("detail", help="Short summary of event")
    rec_p.add_argument("--target", type=Path, default=Path.cwd())
    rec_p.add_argument("--files", nargs="*", default=[])

    sum_p = sub.add_parser("summary", help="Print session continuity summary")
    sum_p.add_argument("target", nargs="?", type=Path, default=Path.cwd())
    sum_p.add_argument("--limit", type=int, default=20)

    args = parser.parse_args(argv)
    if args.cmd == "exec":
        cmd_parts = list(args.command)
        if cmd_parts and cmd_parts[0] == "--":
            cmd_parts = cmd_parts[1:]
        payload = ctx_execute(cmd_parts, cwd=args.cwd, max_lines=args.max_lines)
        sys.stdout.write(json.dumps(payload, indent=2) + "\n")
        return int(payload["exit_code"])
    if args.cmd == "run":
        payload = ctx_exec_script(args.lang, args.code, cwd=args.cwd, max_lines=args.max_lines)
        sys.stdout.write(json.dumps(payload, indent=2) + "\n")
        return int(payload["exit_code"])
    if args.cmd == "index":
        stats = index_workspace(args.target)
        sys.stdout.write(json.dumps(stats, indent=2) + "\n")
        return 0
    if args.cmd == "search":
        if args.reindex:
            index_workspace(args.target)
        hits = search_index(args.query, args.target, limit=args.limit, auto_index=not args.reindex)
        sys.stdout.write(json.dumps(hits, indent=2) + "\n")
        return 0
    if args.cmd == "record":
        record_session_event(args.target, args.event_type, args.detail, files=args.files)
        sys.stdout.write("Recorded session continuity event.\n")
        return 0
    if args.cmd == "summary":
        sys.stdout.write(build_continuity_summary(args.target, limit=args.limit) + "\n")
        return 0
    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
