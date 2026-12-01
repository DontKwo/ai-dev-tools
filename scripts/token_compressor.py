"""Token compressor for agent terminal commands.
Compresses command outputs by 60% to 90% to prevent context bloat.
"""

from __future__ import annotations

import argparse
from collections import Counter
import ctypes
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

    failure_markers = ("FAILED", "FAIL:", "FAIL ", "ERROR:", "Traceback", "AssertionError", "test result: FAILED")
    has_failures = any(any(marker in line for marker in failure_markers) for line in lines)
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
    for line in lines:
        if any(marker in line for marker in ("FAIL:", "FAIL ", "ERROR:", "Traceback", "FAILED", "AssertionError", "E   ")):
            capturing = True
        if capturing:
            failure_lines.append(line)
        if line.startswith("Ran ") or line.startswith("FAILED (") or line.startswith("==="):
            if capturing and line not in failure_lines:
                failure_lines.append(line)
            capturing = False
    return "\n".join(failure_lines[:120]) if failure_lines else cleaned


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
    for line in cleaned.splitlines():
        if line.startswith(("diff --git", "@@", "+", "-")):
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
    """Check whether stdin has piped or redirected input without blocking."""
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
        read_ready, _, _ = select.select([sys.stdin], [], [], 0)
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
        if line.startswith("commit "):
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


def compress_command_output(command: str, raw_output: str) -> tuple[str, float]:
    """Compress terminal output based on command type and return savings ratio."""
    cmd_lower = command.lower()
    original_len = len(raw_output)
    if original_len == 0:
        return "", 0.0

    cleaned = strip_ansi(raw_output)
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
        seen_lines: set[str] = set()
        deduped: list[str] = []
        for line in cleaned.splitlines():
            stripped = line.strip()
            if stripped and stripped not in seen_lines:
                deduped.append(line)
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


def run_and_compress(cmd: list[str], cwd: Path | None = None, timeout_sec: int = 120) -> tuple[int, str, float]:
    """Execute a terminal command directly without a shell and compress its output."""
    if not cmd:
        return 1, "No command provided.", 0.0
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
    combined = proc.stdout + (("\n" + proc.stderr) if proc.stderr else "")
    compressed, savings = compress_command_output(" ".join(cmd), combined)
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

    parts = [part for part in args.command_parts if part != "--"]

    if args.file:
        if not args.file.is_file():
            sys.stderr.write(f"File not found: {args.file}\n")
            return 1
        content = args.file.read_text(encoding="utf-8", errors="replace")
        if args.caveman:
            sys.stdout.write(compress_caveman(content) + "\n")
            return 0
        cmd_name = " ".join(parts) if parts else args.file.name
        result, savings = compress_command_output(cmd_name, content)
        header = f"[RTK-Filter: {savings * 100:.1f}% token savings]\n"
        sys.stdout.write(header + result + "\n")
        return 0

    if args.filter or (parts and parts[0] == "-"):
        cmd_name = " ".join(p for p in parts if p != "-")
        input_text = sys.stdin.read()
        if args.caveman:
            sys.stdout.write(compress_caveman(input_text) + "\n")
            return 0
        result, savings = compress_command_output(cmd_name, input_text)
        header = f"[RTK-Filter: {savings * 100:.1f}% token savings]\n"
        sys.stdout.write(header + result + "\n")
        return 0

    if parts:
        code, result, savings = run_and_compress(parts, cwd=args.cwd)
        header = f"[RTK-Filter: {savings * 100:.1f}% token savings | exit={code}]\n"
        sys.stdout.write(header + result + "\n")
        return code

    if stdin_has_data():
        input_text = sys.stdin.read()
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
