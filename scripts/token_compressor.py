"""Token compressor for agent terminal commands.
Compresses command outputs by 60% to 90% to prevent context bloat.
"""

from __future__ import annotations

import argparse
from collections import Counter
import ctypes
import json
import os
from pathlib import Path
import re
import select
import stat
import subprocess
import sys

if sys.platform == "win32":
    import msvcrt
else:
    msvcrt = None

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception as reconf_err:
        _ = reconf_err

ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def strip_ansi(raw_text: str) -> str:
    """Remove terminal ANSI color and control sequences from command text."""
    return ANSI_ESCAPE_RE.sub("", raw_text)


def compress_git_status(raw: str) -> str:
    """Compress verbose or short git status output into a concise summary."""
    cleaned = strip_ansi(raw)
    lines = [line.rstrip() for line in cleaned.splitlines() if line.strip()]
    staged: list[str] = []
    modified: list[str] = []
    untracked: list[str] = []
    branch = "unknown"
    section = ""

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("## "):
            branch = stripped[3:].split("...", 1)[0].strip()
            continue
        if stripped.startswith("# On branch") or stripped.startswith("On branch"):
            branch = stripped.split()[-1]
            continue
        if stripped.startswith("Changes to be committed:"):
            section = "staged"
            continue
        if stripped.startswith("Changes not staged"):
            section = "modified"
            continue
        if stripped.startswith("Untracked files:"):
            section = "untracked"
            continue
        if stripped.startswith("(") or stripped.startswith("no changes added"):
            continue

        short_match = re.match(r"^([ MADRCU?!]{2})\s+(.+)$", line)
        if short_match:
            code, rel_path = short_match.groups()
            if code == "??":
                untracked.append(rel_path)
            elif code[0] != " ":
                staged.append(rel_path)
            else:
                modified.append(rel_path)
            continue

        for prefix in ("modified:", "new file:", "deleted:", "renamed:"):
            if stripped.startswith(prefix):
                target = stripped.split(prefix, 1)[1].strip()
                if section == "staged":
                    staged.append(target)
                else:
                    modified.append(target)
                break
        else:
            if section == "untracked" and " " not in stripped:
                untracked.append(stripped)

    summary = [f"Branch: {branch}"]
    for label, entries in (("Staged", staged), ("Modified", modified), ("Untracked", untracked)):
        if entries:
            summary.append(f"{label} ({len(entries)}): " + ", ".join(entries[:10]))
            if len(entries) > 10:
                summary.append(f"  ... and {len(entries) - 10} more {label.lower()}")
    if not staged and not modified and not untracked:
        summary.append("Working tree clean.")
    return "\n".join(summary)


def compress_test_output(raw: str) -> str:
    """Condense test runner logs, keeping failures while trimming passing noise."""
    cleaned = strip_ansi(raw)
    lines = cleaned.splitlines()
    if not lines:
        return ""

    failure_markers = (
        "FAILED", "FAIL:", "FAIL ", "--- FAIL:", "ERROR:", "Traceback",
        "AssertionError", "SyntaxError:", "ImportError:", "ModuleNotFoundError:",
        "test result: FAILED", "panicked at", "=== FAILURES ===",
    )
    has_failures = any(
        any(marker in line for marker in failure_markers) or re.search(r"\b[1-9]\d*\s+failed\b", line)
        for line in lines
    )
    if not has_failures:
        pass_patterns = (
            r"Ran \d+ tests? in",
            r"\d+ passed",
            r"Test Files\s+\d+ passed",
            r"Tests\s+\d+ passed",
            r"test result:\s+ok\.",
            r"BUILD SUCCESSFUL",
            r"Tests run:\s+\d+,\s+Passed:",
        )
        summary_lines = [line.strip() for line in lines if any(re.search(pat, line) for pat in pass_patterns)]
        if summary_lines:
            return "[PASS] " + " | ".join(summary_lines[-2:])
        return "[PASS] All tests passed."

    failure_lines: list[str] = []
    capturing = False
    start_markers = (
        "FAIL:", "FAIL ", "--- FAIL:", "ERROR:", "Traceback", "FAILED",
        "AssertionError", "SyntaxError:", "ImportError:", "ModuleNotFoundError:",
        "E   ", "=== FAILURES ===", "panicked at",
    )
    for line in lines:
        if any(marker in line for marker in start_markers) or re.search(r"\b[1-9]\d*\s+failed\b", line):
            capturing = True
        if capturing:
            failure_lines.append(line)
        if line.startswith(("Ran ", "FAILED (", "=== short test summary")) or (
            line.startswith("===") and "failed" in line.lower() and "FAILURES" not in line
        ):
            if capturing and line not in failure_lines:
                failure_lines.append(line)
            if line.startswith(("Ran ", "FAILED (")) or ("failed" in line.lower() and "in " in line.lower()):
                capturing = False
    if not failure_lines:
        return cleaned
    if len(failure_lines) > 120:
        omitted = len(failure_lines) - 120
        return "\n".join(failure_lines[:120] + [f"... [{omitted} failure lines truncated]"])
    return "\n".join(failure_lines)


def compress_compiler_warnings(raw: str) -> str:
    """Deduplicate repeated compiler or static-check warnings with occurrence counts."""
    cleaned = strip_ansi(raw)
    warning_counts: Counter[str] = Counter()
    important_lines: list[str] = []
    for line in cleaned.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if re.search(r"\bwarning(\[[^\]]+\])?:", stripped, re.IGNORECASE):
            normalized = re.sub(r"^\S+?:\d+(?::\d+)?:", "<loc>:", stripped)
            warning_counts[normalized] += 1
        else:
            important_lines.append(line)
    for warning_text, count in warning_counts.most_common(25):
        suffix = f" (x{count})" if count > 1 else ""
        important_lines.append(f"{warning_text}{suffix}")
    return "\n".join(important_lines)


def _compress_git_diff(raw: str) -> str:
    """Compress raw git diff output by removing context filler and blank churn."""
    cleaned = strip_ansi(raw)
    kept: list[str] = []
    meta_prefixes = ("diff --git", "@@", "+", "-", "Binary files ", "rename from ", "rename to ", "new file mode ", "deleted file mode ")
    for line in cleaned.splitlines():
        if line.startswith(meta_prefixes):
            if line.startswith(("+++", "---")):
                continue
            if line in ("+", "-"):
                continue
            kept.append(line)
    if len(kept) > 200:
        omitted = len(kept) - 200
        kept = kept[:200] + [f"... [{omitted} diff lines truncated]"]
    return "\n".join(kept)


def stdin_has_data() -> bool:
    """Check whether stdin has piped or redirected input without blocking forever."""
    try:
        if sys.platform == "win32" and msvcrt is not None:
            handle = msvcrt.get_osfhandle(sys.stdin.fileno())
            avail = ctypes.c_ulong()
            res = ctypes.windll.kernel32.PeekNamedPipe(
                ctypes.c_void_p(handle), None, 0, None, ctypes.byref(avail), None
            )
            if res:
                return avail.value > 0
            st = os.fstat(sys.stdin.fileno())
            return stat.S_ISREG(st.st_mode) and st.st_size > 0
        read_ready, _, _ = select.select([sys.stdin], [], [], 0.01)
        return bool(read_ready)
    except Exception:
        return False


def compress_git_log(raw: str) -> str:
    """Condense git log output into single-line commit summaries."""
    cleaned = strip_ansi(raw)
    commits: list[str] = []
    current_hash = ""
    current_author = ""
    current_date = ""
    current_msg: list[str] = []

    def flush_commit() -> None:
        if current_hash:
            msg_str = " ".join(current_msg).strip() or "No commit message"
            info = f"({current_author}, {current_date})" if current_author else ""
            commits.append(f"{current_hash[:8]} {info}: {msg_str}".strip())

    for line in cleaned.splitlines():
        if re.match(r"^commit\s+[0-9a-fA-F]{6,}\b", line):
            flush_commit()
            current_hash = line.split()[1]
            current_author = ""
            current_date = ""
            current_msg = []
        elif line.startswith("Author:"):
            current_author = line.split(":", 1)[1].strip().split("<")[0].strip()
        elif line.startswith("Date:"):
            current_date = line.split(":", 1)[1].strip()
        elif line.strip() and not line.startswith("Merge:"):
            current_msg.append(line.strip())
    flush_commit()
    return "\n".join(commits[:50]) if commits else cleaned.strip()


def compress_caveman(raw: str) -> str:
    """Compress verbose conversational text into terse, token-efficient sentences."""
    cleaned = strip_ansi(raw)
    filler_patterns = [
        r"(?i)^(?:sure thing|certainly|of course|hope this helps|let me know if you have questions|as requested|in this step)[\s!,.]*",  # noqa: 4, 37
        r"(?i)(?:please note that|it is worth noting that|keep in mind that)\s*",  # noqa: 4
        r"(?i)\b(?:feel free to reach out|let me know if anything else)\b.*$",  # noqa: 37
    ]
    lines: list[str] = []
    for line in cleaned.splitlines():
        modified = line.strip()
        prev = ""
        while prev != modified:
            prev = modified
            for pat in filler_patterns:
                modified = re.sub(pat, "", modified).strip()
        if modified:
            lines.append(modified)
    return "\n".join(lines)


def compress_json_output(raw: str, preview_rows: int = 4) -> str | None:
    """Fold large uniform JSON arrays into a compact schema header and head/tail rows."""
    stripped = raw.strip()
    if not stripped or stripped[0] not in "[{":
        return None
    try:
        parsed = json.loads(stripped)
    except (json.JSONDecodeError, ValueError):
        return None

    def _fold_value(value: object) -> object:
        if isinstance(value, list) and len(value) > preview_rows * 2 + 2 and all(isinstance(item, dict) for item in value):
            keys: list[str] = list(dict.fromkeys(field_name for item in value[:10] for field_name in item.keys()))
            return {
                "_folded_array_len": len(value),
                "_schema_keys": keys,
                "_head": value[:preview_rows],
                "_tail": value[-2:],
            }
        if isinstance(value, dict):
            return {entry_key: _fold_value(entry_val) for entry_key, entry_val in value.items()}
        return value

    folded = _fold_value(parsed)
    if folded == parsed:
        return None
    return json.dumps(folded, indent=2, ensure_ascii=False)


def compress_command_output(command: str, raw_output: str, caveman: bool = False) -> tuple[str, float]:
    """Compress terminal output based on command type and return savings ratio."""
    cmd_lower = command.lower()
    original_len = len(raw_output)
    if original_len == 0:
        return "", 0.0
    if "\x00" in raw_output[:4096]:
        msg = f"[Binary output omitted: {original_len} bytes]"
        return msg, max(0.0, 1.0 - (len(msg) / max(1, original_len)))

    max_raw = 2_000_000
    if original_len > max_raw:
        half_raw = max_raw // 2
        bounded_raw = raw_output[:half_raw] + "\n... [oversized middle output omitted] ...\n" + raw_output[-half_raw:]
    else:
        bounded_raw = raw_output
    cleaned = strip_ansi(bounded_raw)
    if caveman:
        cleaned = compress_caveman(cleaned)
    if "git status" in cmd_lower:
        compressed = compress_git_status(cleaned)
    elif "git diff" in cmd_lower:
        compressed = _compress_git_diff(cleaned)
    elif "git log" in cmd_lower:
        compressed = compress_git_log(cleaned)
    elif any(runner in cmd_lower for runner in ("pytest", "unittest", "cargo test", "npm test", "vitest", "jest", "gradlew", "pester")):
        compressed = compress_test_output(cleaned)
    elif any(builder in cmd_lower for builder in ("cargo build", "cargo check", "tsc", "mypy", "ruff", "gcc", "clang")):
        compressed = compress_compiler_warnings(cleaned)
    else:
        folded_json = compress_json_output(cleaned)
        if folded_json is not None:
            compressed = folded_json
        else:
            seen_lines: set[str] = set()
            deduped: list[str] = []
            prev_stripped = None
            for line in cleaned.splitlines():
                stripped = line.strip()
                if not stripped or stripped == prev_stripped:
                    continue
                prev_stripped = stripped
                if len(stripped) >= 24 and stripped in seen_lines:
                    continue
                deduped.append(line)
                if len(stripped) >= 24:
                    seen_lines.add(stripped)
            compressed = "\n".join(deduped)

    final_lines = compressed.splitlines()
    if len(final_lines) > 300:
        head_lines = final_lines[:150]
        tail_lines = final_lines[-150:]
        omitted = len(final_lines) - 300
        compressed = "\n".join(head_lines + [f"... [{omitted} lines truncated for context efficiency]"] + tail_lines)

    new_len = len(compressed)
    savings = max(0.0, 1.0 - (new_len / max(1, original_len)))
    return compressed, savings


def run_and_compress(
    cmd: list[str],
    cwd: Path | None = None,
    timeout_sec: int = 120,
    caveman: bool = False,
) -> tuple[int, str, float]:
    """Execute a terminal command directly without a shell and compress its output."""
    if not cmd:
        return 1, "No command provided.", 0.0
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(cwd) if cwd else None,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_sec,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return 124, f"Command timed out after {timeout_sec}s: {' '.join(cmd)}", 0.0
    except OSError as err:
        return 1, f"Command execution failed: {err}", 0.0
    combined = proc.stdout + (("\n" + proc.stderr) if proc.stderr else "")
    compressed, savings = compress_command_output(" ".join(cmd), combined, caveman=caveman)
    if proc.returncode != 0 and compressed.startswith("[PASS]"):
        tail_lines = [ln for ln in strip_ansi(combined).splitlines() if ln.strip()][-15:]
        compressed = f"[FAIL exit={proc.returncode}] Command exited non-zero.\n" + "\n".join(tail_lines)
    return proc.returncode, compressed, savings


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint supporting command execution and output compression."""
    parser = argparse.ArgumentParser(description="Compress command output for token efficiency.")
    parser.add_argument("--run", action="store_true", help="Execute command tokens and compress its output")
    parser.add_argument("--filter", "-f", action="store_true", help="Filter standard input stream")
    parser.add_argument("--caveman", action="store_true", help="Compress text with Caveman brevity rules")
    parser.add_argument("--file", type=Path, default=None, help="File to read and compress")
    parser.add_argument("--cwd", type=Path, default=None, help="Working directory when executing with --run")
    parser.add_argument("command_parts", nargs=argparse.REMAINDER, help="Command to execute or filter label")
    args = parser.parse_args(argv)

    parts = list(args.command_parts)
    if parts and parts[0] == "--":
        parts = parts[1:]

    if args.file:
        if not args.file.is_file():
            sys.stderr.write(f"File not found: {args.file}\n")
            return 1
        with open(args.file, "rb") as fh:
            prefix = fh.read(4096)
        if b"\x00" in prefix:
            size = args.file.stat().st_size
            sys.stdout.write(f"[RTK-Filter: 99.0% token savings]\n[Binary file omitted: {args.file.name} ({size} bytes)]\n")
            return 0
        content = args.file.read_text(encoding="utf-8", errors="replace")
        if args.caveman and not parts:
            sys.stdout.write(compress_caveman(content) + "\n")
            return 0
        cmd_name = " ".join(parts) if parts else args.file.name
        result, savings = compress_command_output(cmd_name, content, caveman=args.caveman)
        header = f"[RTK-Filter: {savings * 100:.1f}% token savings]\n"
        sys.stdout.write(header + result + "\n")
        return 0

    if args.filter or (parts and parts[0] == "-"):
        cmd_name = " ".join(p for p in parts if p != "-")
        input_text = sys.stdin.read()
        if args.caveman and not cmd_name:
            sys.stdout.write(compress_caveman(input_text) + "\n")
            return 0
        result, savings = compress_command_output(cmd_name, input_text, caveman=args.caveman)
        header = f"[RTK-Filter: {savings * 100:.1f}% token savings]\n"
        sys.stdout.write(header + result + "\n")
        return 0

    if parts:
        code, result, savings = run_and_compress(parts, cwd=args.cwd, caveman=args.caveman)
        header = f"[RTK-Filter: {savings * 100:.1f}% token savings | exit={code}]\n"
        sys.stdout.write(header + result + "\n")
        return code

    if stdin_has_data():
        input_text = sys.stdin.read()
        if input_text.strip():
            if args.caveman:
                sys.stdout.write(compress_caveman(input_text) + "\n")
                return 0
            result, savings = compress_command_output("", input_text)
            header = f"[RTK-Filter: {savings * 100:.1f}% token savings]\n"
            sys.stdout.write(header + result + "\n")
            return 0

    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
