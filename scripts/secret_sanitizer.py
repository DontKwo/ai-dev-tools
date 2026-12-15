#!/usr/bin/env python3
"""Pre-prompt secret and credential scanner and masker."""
import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

IGNORED_DIRS = {
    ".git", ".venv", "venv", "__pycache__", "node_modules", "dist",
    "build", ".ai_checkpoints", ".cache",
}
MAX_SECRET_SCAN_BYTES = 10 * 1024 * 1024

SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("OpenAI API Key", re.compile(r"\bsk-(?:proj-|live-)?[a-zA-Z0-9_-]{20,}\b")),
    ("Anthropic API Key", re.compile(r"\bsk-ant-[a-zA-Z0-9\-_]{20,}\b")),
    ("GitHub Personal Access Token", re.compile(r"\bghp_[a-zA-Z0-9]{36}\b")),
    ("GitHub OAuth / App Token", re.compile(r"\bgh[ousr]_[a-zA-Z0-9]{36}\b")),
    ("AWS Access Key ID", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("Google API Key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("Slack Token", re.compile(r"\bxox[baprs]-[0-9a-zA-Z\-]{10,}\b")),
    ("Private Key Header", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("Database URL with Password", re.compile(r"(?:postgres(?:ql)?|mysql|mariadb|mongodb(?:\+srv)?|redis|rediss|amqp|amqps|mssql|cockroachdb)://[^:\s/]*:[^\s@/]+@[^/\s'\"),]+(?:/[^\s'\"),]*)?")),
    ("Generic Bearer Token", re.compile(r"\bBearer\s+[a-zA-Z0-9\-_\.]{24,}\b", re.IGNORECASE)),
]


def _is_binary_or_oversized(path: Path) -> bool:
    try:
        if path.is_symlink() or not path.is_file():
            return True
        if path.stat().st_size > MAX_SECRET_SCAN_BYTES:
            return True
        with open(path, "rb") as fh:
            return b"\x00" in fh.read(1024)
    except OSError:
        return True


def mask_secrets(text: str) -> str:
    masked = text
    for name, pattern in SECRET_PATTERNS:
        def repl(match: re.Match[str], sec_name: str = name) -> str:
            matched_val = match.group(0)
            if len(matched_val) <= 8:
                return "[REDACTED]"
            return matched_val[:4] + "..." + matched_val[-4:] + f"[{sec_name}]"
        masked = pattern.sub(repl, masked)
    return masked


def scan_file(path: Path) -> list[tuple[int, str, str]]:
    findings: list[tuple[int, str, str]] = []
    if _is_binary_or_oversized(path):
        return findings
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return findings

    for i, line in enumerate(lines, 1):
        if "# noqa" in line or "# pragma: allowlist" in line:
            continue
        for name, pattern in SECRET_PATTERNS:
            if pattern.search(line):
                findings.append((i, name, line.strip()))
    return findings


def scan_directory(target: Path, excludes: set[str] | None = None) -> dict[Path, list[tuple[int, str, str]]]:
    all_findings: dict[Path, list[tuple[int, str, str]]] = {}
    excluded_names = IGNORED_DIRS | (excludes or set())

    if target.is_file():
        if not _is_binary_or_oversized(target):
            hits = scan_file(target)
            if hits:
                all_findings[target] = hits
        return all_findings

    if not target.is_dir():
        return all_findings

    for cur_root, dirs, filenames in os.walk(target, followlinks=False):
        cur_path = Path(cur_root)
        dirs[:] = sorted(d for d in dirs if d not in excluded_names and not (cur_path / d).is_symlink())
        for fname in sorted(filenames):
            if fname.startswith(".lint_cache") or fname in excluded_names:
                continue
            cand = cur_path / fname
            hits = scan_file(cand)
            if hits:
                all_findings[cand] = hits
    return all_findings


def get_git_files(staged_only: bool = False) -> list[Path]:
    cmd = ["git", "diff", "--name-only", "--cached"] if staged_only else ["git", "diff", "--name-only"]
    try:
        root_res = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True, check=True, timeout=5)
        git_root = Path(root_res.stdout.strip()).resolve()
        res = subprocess.run(cmd, cwd=str(git_root), capture_output=True, text=True, check=True, timeout=10)
        files = [(git_root / line.strip()) for line in res.stdout.splitlines() if line.strip()]
        return [f.resolve() for f in files if f.is_file() and not f.is_symlink()]
    except (OSError, subprocess.SubprocessError):
        return []


def _report_findings(findings: dict[Path, list[tuple[int, str, str]]], base_path: Path) -> None:
    total_leaks = sum(len(hits) for hits in findings.values())
    sys.stdout.write("=" * 68 + "\n")
    sys.stdout.write(f"  [!] SECURITY WARNING: {total_leaks} sensitive credential(s) detected!\n")
    sys.stdout.write("=" * 68 + "\n")
    for path, hits in findings.items():
        try:
            rel = str(path.relative_to(base_path))
        except ValueError:
            rel = str(path)
        sys.stdout.write(f"\n{rel}:\n")
        for lineno, name, snippet in hits:
            masked_snippet = mask_secrets(snippet)
            preview = masked_snippet[:60] + "..." if len(masked_snippet) > 63 else masked_snippet
            sys.stdout.write(f"  Line {lineno:<4} [{name}]: {preview}\n")
    sys.stdout.write("=" * 68 + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="Scan and mask credentials before AI prompt transmission.")
    parser.add_argument("target", nargs="?", default=None, help="Target file or directory")
    parser.add_argument("--mask", action="store_true", help="Print file content with secrets masked")
    parser.add_argument("--stdin", action="store_true", help="Read text from standard input and mask it")
    parser.add_argument("--staged", action="store_true", help="Scan only git staged files")
    parser.add_argument("--diff", action="store_true", help="Scan modified git files")
    parser.add_argument("--exclude", action="append", default=[], help="Directory or pattern to exclude")
    parser.add_argument("--include-tests", action="store_true", help="Include test folders during git scan")
    args = parser.parse_args()

    excludes = {item.strip() for item in args.exclude if item and item.strip()}

    if args.stdin:
        input_text = sys.stdin.read()
        sys.stdout.write(mask_secrets(input_text))
        sys.exit(0)

    if args.staged or args.diff:
        git_files = get_git_files(staged_only=args.staged)
        findings: dict[Path, list[tuple[int, str, str]]] = {}
        git_excludes = set(excludes)
        if not args.include_tests:
            git_excludes.update({"tests", "test"})
        for file_path in git_files:
            if file_path.is_file() and not file_path.name.startswith(".lint_cache"):
                if any(part in IGNORED_DIRS or part in git_excludes for part in file_path.parts):
                    continue
                hits = scan_file(file_path)
                if hits:
                    findings[file_path] = hits
        total_leaks = sum(len(hits) for hits in findings.values())
        if not total_leaks:
            sys.stdout.write("[OK] Clean. No exposed credentials detected in git diff.\n")
            sys.exit(0)
        _report_findings(findings, Path.cwd())
        sys.exit(1)

    raw_target = args.target or "."
    target_path = Path(raw_target).resolve()
    if not target_path.exists():
        sys.stderr.write(f"Error: Target path does not exist: {target_path}\n")
        sys.exit(1)

    if args.mask:
        if not target_path.is_file() or _is_binary_or_oversized(target_path):
            sys.stderr.write(f"Error: --mask requires a readable text file: {target_path}\n")
            sys.exit(1)
        content = target_path.read_text(encoding="utf-8", errors="replace")
        sys.stdout.write(mask_secrets(content))
        sys.exit(0)

    findings = scan_directory(target_path, excludes=excludes)
    total_leaks = sum(len(hits) for hits in findings.values())

    if not total_leaks:
        sys.stdout.write("[OK] Clean. No exposed credentials detected.\n")
        sys.exit(0)

    _report_findings(findings, target_path)
    sys.exit(1)


if __name__ == "__main__":
    main()
