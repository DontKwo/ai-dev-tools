#!/usr/bin/env python3
"""Validates documentation links, local file paths, anchors, and release download URLs."""

from __future__ import annotations

import argparse
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from adt.report_format import format_keyed_findings

LINK_PATTERN = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")
INLINE_CODE_RE = re.compile(r"`[^`]*`")
HEADING_PATTERN = re.compile(r"^#{1,6}\s+(.+)$", re.MULTILINE)
RELEASE_LINK_PATTERN = re.compile(
    r"https?://github\.com/[^/]+/[^/]+/releases/(?:download/[^/]+|latest/download)/([^/#?]+)"
)
MAX_MARKDOWN_BYTES = 5 * 1024 * 1024

EXCLUDED_DIR_NAMES = {
    "node_modules", ".git", "dist", "build", ".venv", "venv",
    ".gemini", ".agent", ".agents", ".claude", ".cline", ".codex", ".cursor", ".windsurf",
    "__pycache__", "repo_blueprint",
}


def slugify_heading(heading_text: str) -> str:
    cleaned = re.sub(r"[^\w\s-]", "", heading_text.lower())
    return re.sub(r"[-\s]+", "-", cleaned).strip("-")


def extract_markdown_anchors(file_path: Path) -> set[str]:
    try:
        if file_path.stat().st_size > MAX_MARKDOWN_BYTES:
            return set()
        content = file_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return set()
    return {slugify_heading(match.group(1)) for match in HEADING_PATTERN.finditer(content)}


def find_workflow_artifact_names(repo_root: Path) -> set[str]:
    workflow_dir = repo_root / ".github" / "workflows"
    if not workflow_dir.is_dir():
        return set()
    artifacts: set[str] = set()
    for wf in workflow_dir.glob("*.yml"):
        try:
            text = wf.read_text(encoding="utf-8", errors="replace")
            for token in re.findall(r"[\w.-]+\.(?:apk|aab|zip|exe|tar\.gz|dmg)", text):
                artifacts.add(token)
        except OSError:
            continue
    return artifacts


def _check_external_url(url: str, timeout: float = 5.0) -> str | None:
    req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "ai-dev-tools-link-checker/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status >= 400:
                return f"HTTP {resp.status}"
            return None
    except urllib.error.HTTPError as err:
        if err.code == 405:
            try:
                get_req = urllib.request.Request(url, method="GET", headers={"User-Agent": "ai-dev-tools-link-checker/1.0"})
                with urllib.request.urlopen(get_req, timeout=timeout) as resp:
                    if resp.status >= 400:
                        return f"HTTP {resp.status}"
                    return None
            except (urllib.error.URLError, TimeoutError, OSError) as get_err:
                return str(get_err)
        return f"HTTP {err.code}"
    except (urllib.error.URLError, TimeoutError, OSError) as err:
        return str(err)


def validate_markdown_file(
    file_path: Path,
    repo_root: Path,
    check_external: bool = False,
    workflow_artifacts: set[str] | None = None,
) -> list[str]:
    errors: list[str] = []
    try:
        if file_path.stat().st_size > MAX_MARKDOWN_BYTES:
            return [f"Skipped oversized markdown file: {file_path}"]
        content = file_path.read_text(encoding="utf-8", errors="replace")
    except OSError as err:
        return [f"Could not read {file_path}: {err}"]

    artifacts = workflow_artifacts if workflow_artifacts is not None else find_workflow_artifact_names(repo_root)
    in_code_block = False

    for line_idx, line in enumerate(content.splitlines(), 1):
        if line.strip().startswith("```"):
            in_code_block = not in_code_block
            continue
        if in_code_block:
            continue

        stripped_line = INLINE_CODE_RE.sub("", line)
        for match in LINK_PATTERN.finditer(stripped_line):
            link_target = match.group(2).strip()
            if not link_target or link_target.startswith(("mailto:", "tel:", "data:", "javascript:")):
                continue

            release_match = RELEASE_LINK_PATTERN.search(link_target)
            if release_match:
                artifact_name = release_match.group(1)
                if artifacts and artifact_name not in artifacts:
                    errors.append(
                        f"{file_path}:{line_idx}: Release download '{artifact_name}' has no matching build workflow artifact"
                    )
                continue

            if link_target.startswith(("http://", "https://")):
                if check_external:
                    ext_err = _check_external_url(link_target)
                    if ext_err:
                        errors.append(f"{file_path}:{line_idx}: External link failed ({ext_err}): {link_target}")
                continue

            if link_target.startswith("file://"):
                continue

            target_no_query = link_target.split("?", 1)[0]
            target_path_part = urllib.parse.unquote(target_no_query.split("#")[0])
            anchor_part = link_target.split("#", 1)[1] if "#" in link_target else ""

            if target_path_part:
                resolved_target = (file_path.parent / target_path_part).resolve()
                if not resolved_target.exists():
                    errors.append(f"{file_path}:{line_idx}: Broken local link '{target_path_part}' (file not found)")
                    continue
                target_file = resolved_target
            else:
                target_file = file_path

            if anchor_part and target_file.is_file() and target_file.suffix.lower() == ".md":
                valid_anchors = extract_markdown_anchors(target_file)
                slug = slugify_heading(anchor_part)
                if valid_anchors and slug not in valid_anchors:
                    errors.append(f"{file_path}:{line_idx}: Missing anchor '#{anchor_part}' in {target_file.name}")

    return errors


def _collect_markdown_files(target_dir: Path) -> list[Path]:
    if target_dir.is_file():
        return [target_dir] if not target_dir.is_symlink() else []
    if not target_dir.is_dir():
        return []
    collected: list[Path] = []
    for cur_root, dirs, filenames in os.walk(target_dir, followlinks=False):
        cur_path = Path(cur_root)
        dirs[:] = sorted(
            d
            for d in dirs
            if d not in EXCLUDED_DIR_NAMES and not d.startswith(".") and not (cur_path / d).is_symlink()
        )
        for fname in sorted(filenames):
            if not fname.lower().endswith(".md"):
                continue
            cand = cur_path / fname
            if not cand.is_symlink() and cand.is_file():
                collected.append(cand)
    return collected


def run_link_check(target_dir: Path, check_external: bool = False, verbose: bool = False) -> int:
    if not target_dir.exists():
        sys.stderr.write(f"Error: Target path does not exist: {target_dir}\n")
        return 1

    repo_root = target_dir if target_dir.is_dir() else target_dir.parent
    while repo_root.parent != repo_root and not (repo_root / ".git").exists():
        repo_root = repo_root.parent

    workflow_artifacts = find_workflow_artifact_names(repo_root)
    md_files = _collect_markdown_files(target_dir)
    total_errors: list[str] = []
    scanned_count = 0

    for md_file in md_files:
        scanned_count += 1
        errs = validate_markdown_file(md_file, repo_root, check_external, workflow_artifacts=workflow_artifacts)
        if errs:
            total_errors.extend(errs)
        elif verbose:
            try:
                rel = md_file.relative_to(target_dir)
            except ValueError:
                rel = md_file
            sys.stdout.write(f"[OK] {rel}\n")

    if total_errors:
        rows: list[tuple[Path, int, str, str]] = []
        for err in total_errors:
            head, _, detail = err.partition(": ")
            path_part, _, ln_part = head.rpartition(":")
            ln = int(ln_part) if ln_part.isdigit() else 0
            rows.append((Path(path_part) if path_part else target_dir, ln, "", detail or err))
        sys.stderr.write(
            format_keyed_findings(
                rows,
                root=target_dir if target_dir.is_dir() else target_dir.parent,
                header=f"Link Checker: {len(total_errors)} issue(s)",
                item_label="ERRORS",
            )
            + "\n"
        )
        return 1

    sys.stdout.write(f"[OK] Link Checker: Scanned {scanned_count} markdown files. All links valid.\n")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Audit markdown links and release download targets.")
    parser.add_argument("path", nargs="?", default=".", help="Directory or markdown file to check (default: .)")
    parser.add_argument("--check-external", action="store_true", help="Validate external HTTP/HTTPS URLs")
    parser.add_argument("--verbose", "-v", action="store_true", help="Print verbose scan progress")

    args = parser.parse_args()
    target_path = Path(args.path).resolve()
    exit_code = run_link_check(target_path, check_external=args.check_external, verbose=args.verbose)
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
