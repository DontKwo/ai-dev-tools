"""Incremental lint cache, file discovery, suppression audit, and repo checks."""

from collections import defaultdict
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from scripts.custom_linter import (
    CUSTOM_CONFIG_FILENAME,
    CUSTOM_EXAMPLE_FILENAME,
    is_ignored_by_custom_config,
    load_custom_linter_config,
)
from scripts.linter_catalog import (
    EXCLUDED_DIRS,
    SUPPORTED_EXTENSIONS,
    TODO_RE,
    _DEFAULT_CACHE_PATH,
)
from scripts.linter_python_ast import _check_noqa_in_file
from scripts.linter_rules_core import NOQA_RE
from scripts.paths import is_repo_checkout
from scripts.utils import detect_android_release_issues

_REPO_ROOT = Path(__file__).resolve().parent.parent


def resolve_cache_path(root: Path | None = None, cache_override: Path | None = None) -> Path:
    if cache_override is not None and cache_override != _DEFAULT_CACHE_PATH:
        return cache_override
    base = (root or _REPO_ROOT).resolve()
    repo_key = hashlib.sha256(str(base).encode("utf-8")).hexdigest()[:16]
    return Path(tempfile.gettempdir()) / "ai-dev-tools-cache" / f"lint_{repo_key}.json"


def get_linter_hash(target_root: Path | None = None) -> str:
    hasher = hashlib.md5()
    parent_dir = Path(__file__).resolve().parent
    adapter_dir = parent_dir / "ui_adapters"
    source_files = [
        parent_dir / "ai_linter.py",
        parent_dir / "linter_catalog.py",
        parent_dir / "linter_python_ast.py",
        parent_dir / "linter_cache.py",
        parent_dir / "linter_rules_core.py",
        parent_dir / "polyglot_rules.py",
        parent_dir / "custom_linter.py",
        parent_dir / "repo_standards_rules.py",
        parent_dir / "tools_config.py",
        parent_dir / "paths.py",
        parent_dir / "ui_engine.py",
        parent_dir / "ui_config.py",
        parent_dir / "ui_evidence.py",
        parent_dir / "ui_models.py",
        parent_dir / "ui_layout.py",
        parent_dir / "ui_combinations.py",
        parent_dir / "utils.py",
    ]
    if adapter_dir.is_dir():
        source_files.extend(sorted(adapter_dir.glob("*.py")))
    source_files.extend(load_custom_linter_config(target_root=target_root).loaded_files)
    hasher.update(os.environ.get("AI_DEV_TOOLS_CUSTOM_CONFIG", "").encode("utf-8", errors="ignore"))
    for source_file in source_files:
        try:
            hasher.update(str(source_file).encode("utf-8", errors="ignore"))
            hasher.update(b"\x00")
            hasher.update(source_file.read_bytes())
        except OSError:
            continue
    return hasher.hexdigest()


def get_custom_cfg_hash(path: Path) -> str:
    cfg = load_custom_linter_config(file_path=path)
    if not cfg.loaded_files:
        return ""
    hasher = hashlib.md5()
    for cfg_file in cfg.loaded_files:
        try:
            st = cfg_file.stat()
            hasher.update(f"{cfg_file}:{st.st_mtime_ns}:{st.st_size}".encode("utf-8", errors="ignore"))
        except OSError:
            continue
    return hasher.hexdigest()


def load_cache(cache_path: Path | None = None, linter_hash: str | None = None) -> dict:
    target_path = cache_path or _DEFAULT_CACHE_PATH
    expected_hash = linter_hash or get_linter_hash()
    if target_path.exists():
        try:
            cached = json.loads(target_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
        if not isinstance(cached, dict) or cached.get("_linter_hash") != expected_hash:
            return {}
        return cached
    return {}


def save_cache(cache: dict, cache_path: Path | None = None, linter_hash: str | None = None) -> None:
    target_path = cache_path or _DEFAULT_CACHE_PATH
    active_hash = linter_hash or get_linter_hash()
    try:
        target_path.parent.mkdir(parents=True, exist_ok=True)
        merged: dict = {}
        if target_path.exists():
            try:
                existing = json.loads(target_path.read_text(encoding="utf-8"))
                if isinstance(existing, dict) and existing.get("_linter_hash") == active_hash:
                    merged.update(existing)
            except (OSError, json.JSONDecodeError) as merge_err:
                merged = {}
                _ = merge_err
        merged.update(cache)
        merged["_linter_hash"] = active_hash
        content_json = json.dumps(merged, indent=2)
        fd, tmp_name = tempfile.mkstemp(prefix=".lint_cache_", suffix=".tmp", dir=str(target_path.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as tmp_f:
                tmp_f.write(content_json)
            os.replace(tmp_name, target_path)
        except Exception:
            try:
                os.unlink(tmp_name)
            except OSError as unlink_err:
                _ = unlink_err
            raise
    except OSError:
        return


def get_file_hash(path: Path) -> str:
    try:
        return hashlib.md5(path.read_bytes()).hexdigest()
    except Exception:
        return ""


def is_scannable_file(fpath: Path) -> bool:
    if fpath.name.startswith("lint_report") and fpath.suffix == ".txt":
        return False
    if fpath.name in ("INSTRUCTIONS_TEMPLATE.md", "ENGINEERING_RULES.md", CUSTOM_CONFIG_FILENAME, CUSTOM_EXAMPLE_FILENAME):
        return False
    mirror_roots = {".agent", ".agents", ".claude", ".cline", ".codex", ".cursor", ".windsurf"}
    if "skills" in fpath.parts and not mirror_roots.isdisjoint(fpath.parts):
        return False
    if not (fpath.suffix in SUPPORTED_EXTENSIONS and EXCLUDED_DIRS.isdisjoint(fpath.parts)):
        return False
    return not is_ignored_by_custom_config(fpath, load_custom_linter_config(file_path=fpath))


def collect_git_diff_files(target: str, staged_only: bool = False) -> list[Path]:
    try:
        p = Path(target).resolve()
        cwd = str(p if p.is_dir() else p.parent)

        cmd = ["git", "diff", "--name-only", "--cached"] if staged_only else ["git", "diff", "--name-only", "HEAD"]
        proc_res = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, check=False)
        changed_paths = {line.strip().strip('"') for line in proc_res.stdout.splitlines() if line.strip()}

        if not staged_only:
            status_res = subprocess.run(["git", "status", "--porcelain", "-uall"], cwd=cwd, capture_output=True, text=True, check=False)
            for raw_line in status_res.stdout.splitlines():
                if len(raw_line) > 3:
                    path_part = raw_line[3:].strip()
                    if " -> " in path_part:
                        path_part = path_part.split(" -> ", 1)[1].strip()
                    path_part = path_part.strip('"')
                    if path_part:
                        changed_paths.add(path_part)

        git_root_res = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=cwd, capture_output=True, text=True, check=False)
        git_root = Path(git_root_res.stdout.strip()).resolve() if git_root_res.returncode == 0 else p
        scope_dir = p if p.is_dir() and p != git_root else None

        files: list[Path] = []
        seen_paths: set[Path] = set()
        for rel in changed_paths:
            fpath = (git_root / rel).resolve()
            if scope_dir is not None:
                try:
                    fpath.relative_to(scope_dir)
                except ValueError:
                    continue
            if fpath.is_file() and is_scannable_file(fpath) and fpath not in seen_paths:
                files.append(fpath)
                seen_paths.add(fpath)
            elif fpath.is_dir():
                for child in collect_files(str(fpath)):
                    if child not in seen_paths:
                        files.append(child)
                        seen_paths.add(child)
        return files
    except Exception:
        return []


def detect_repo_hygiene_issues(root: Path, violations: list[tuple[Path, int, int]]) -> None:
    wf_dir = root / ".github" / "workflows"
    if wf_dir.is_dir():
        for wf_file in wf_dir.glob("*.yml"):
            try:
                content = wf_file.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            if "release" in wf_file.name.lower() or "softprops/action-gh-release" in content or "gh release" in content:
                has_tags = "tags:" in content
                has_branch_or_pr = ("branches:" in content) or ("pull_request:" in content)
                if has_tags and not has_branch_or_pr and not _check_noqa_in_file(wf_file, 1, 89):
                    violations.append((wf_file, 1, 89))
                latest_match = re.search(r"tag_name:.*['\"]latest['\"]", content)
                if latest_match:
                    lineno = content[:latest_match.start()].count("\n") + 1
                    if not _check_noqa_in_file(wf_file, lineno, 89):
                        violations.append((wf_file, lineno, 89))
    if (root / "src-tauri" / "Cargo.toml").is_file():
        exempt_py = {"setup.py", "conftest.py", "manage.py"}
        for py_file in root.glob("*.py"):
            if py_file.name not in exempt_py and not _check_noqa_in_file(py_file, 1, 89):
                violations.append((py_file, 1, 89))
    for android_file, lineno, _ in detect_android_release_issues(root):
        if not _check_noqa_in_file(android_file, lineno, 89):
            violations.append((android_file, lineno, 89))


def collect_files(target: str) -> list[Path]:
    p = Path(target)
    if p.is_file():
        return [p] if is_scannable_file(p) else []
    if not p.is_dir():
        return []
    mirror_roots = {".agent", ".agents", ".claude", ".cline", ".codex", ".cursor", ".windsurf"}
    collected: list[Path] = []
    for cur_root, dirs, filenames in os.walk(p):
        cur_parts = Path(cur_root).parts
        in_mirror = not mirror_roots.isdisjoint(cur_parts)
        dirs[:] = [
            d for d in dirs
            if d not in EXCLUDED_DIRS and not (in_mirror and d == "skills")
        ]
        for fname in filenames:
            fpath = Path(cur_root) / fname
            if is_scannable_file(fpath):
                collected.append(fpath)
    return collected


def audit_suppressions(target: str) -> str:
    files = collect_files(target)
    findings = defaultdict(list)
    suppression_markers = [
        ("noqa", NOQA_RE),
        ("type: ignore", re.compile(r"(?:#|//)\s*(?:type:\s*ignore|@ts-ignore|@ts-expect-error)", re.IGNORECASE)),
        ("pragma: no cover", re.compile(r"#\s*pragma:\s*no\s*cover", re.IGNORECASE)),
        ("lint: disable", re.compile(r"(?:#\s*pylint:\s*disable|(?://|/\*)\s*eslint-disable|#\[allow\(|//\s*NOLINT)", re.IGNORECASE)),
        ("nosec", re.compile(r"#\s*nosec\b", re.IGNORECASE)),
        ("TODO/FIXME/HACK/XXX", TODO_RE),  # noqa: 91
    ]

    for f in files:
        try:
            lines = f.read_text(encoding="utf-8").splitlines()
        except (UnicodeDecodeError, OSError):
            continue
        for i, line in enumerate(lines, 1):
            for label, pattern in suppression_markers:
                if pattern.search(line):
                    findings[label].append((f, i, line.strip()))

    out_lines = ["SUPPRESSION AUDIT"]
    total = 0
    for label, _ in suppression_markers:
        entries = findings.get(label, [])
        if not entries:
            continue
        total += len(entries)
        out_lines.append("")
        out_lines.append(f"{label} ({len(entries)})")
        for fpath, lineno, text in entries:
            out_lines.append(f"  {fpath}:{lineno} | {text}")
    if total == 0:
        out_lines.append("")
        out_lines.append("None found.")
    return "\n".join(out_lines)


def run_standard_linter(target_dir: Path, py_files: list[Path] | None = None) -> list[tuple[Path, int, int]]:
    targets = [str(f) for f in py_files if f.suffix == ".py"] if py_files is not None else [str(target_dir)]
    if not targets:
        return []
    exclude_arg = ",".join(sorted(EXCLUDED_DIRS))
    ruff_flags = [
        "check",
        "--output-format", "concise",
        "--select", "E9,F821,F822,F823,E722",
        "--extend-exclude", exclude_arg,
        "--no-fix",
    ]
    executable = shutil.which("ruff") or shutil.which("ruff.exe")
    cmd: list[str] = []
    if executable:
        cmd = [executable] + ruff_flags + targets
    elif shutil.which("uv"):
        cmd = ["uv", "tool", "run", "ruff"] + ruff_flags + targets

    if not cmd:
        return []

    try:
        proc_res = subprocess.run(cmd, capture_output=True, text=True, check=False)
        ruff_violations: list[tuple[Path, int, int]] = []
        for line in proc_res.stdout.splitlines():
            m = re.match(r"^(.*?):(\d+):\d+:\s*(.+)$", line.strip())
            if m:
                filepath = Path(m.group(1)).resolve()
                lineno = int(m.group(2))
                if not _check_noqa_in_file(filepath, lineno, 40):
                    ruff_violations.append((filepath, lineno, 40))
        return ruff_violations
    except Exception:
        return []


def is_git_repository(cwd: Path) -> bool:
    try:
        proc_res = subprocess.run(
            ["git", "rev-parse", "--is-inside-work-tree"],
            cwd=str(cwd),
            capture_output=True,
            text=True,
            check=False,
        )
        return proc_res.returncode == 0
    except Exception:
        return False


def calc_report_path(root: Path, custom_path: Path | None = None) -> Path:
    if custom_path is not None:
        return custom_path
    safe_name = re.sub(r"[^a-zA-Z0-9_-]", "_", root.name) or "project"
    scripts_dir = Path(__file__).resolve().parent
    if is_repo_checkout() and os.access(scripts_dir, os.W_OK):
        return scripts_dir / f"lint_report_{safe_name}.txt"
    report_dir = Path(tempfile.gettempdir()) / "ai-dev-tools-reports"
    report_dir.mkdir(parents=True, exist_ok=True)
    return report_dir / f"lint_report_{safe_name}.txt"
