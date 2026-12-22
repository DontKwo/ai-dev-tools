"""Cross-file polyglot import graph, dead-file, and duplicate brace-body analysis."""

from __future__ import annotations

import hashlib
import re
from collections import defaultdict
from pathlib import Path
from typing import Callable

from adt.linter.custom_linter import CustomLinterConfig
from adt.linter.rules_core import build_line_offsets, iter_markup_open_tags, offset_to_lineno

DOC_EXTENSIONS = {".md", ".txt", ".rst"}

BRACE_CODE_EXTENSIONS = {
    ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs",
    ".rs", ".go", ".c", ".cpp", ".cc", ".cxx", ".h", ".hpp", ".hh",
    ".m", ".mm", ".cu", ".cuh", ".java", ".kt", ".kts", ".cs",
    ".dart", ".swift", ".php", ".zig", ".scala", ".groovy",
}

ES_MULTILINE_NAMED_IMPORT_RE = re.compile(r"^\s*import\s*\{([^}]+)\}\s*from\s*[\"'][^\"']+[\"']", re.MULTILINE | re.DOTALL)
ES_DEFAULT_IMPORT_RE = re.compile(r"^\s*import\s+([A-Za-z_]\w*)\s+from\s*[\"'][^\"']+[\"']", re.MULTILINE)
ES_NS_IMPORT_RE = re.compile(r"^\s*import\s*\*\s*as\s+([A-Za-z_]\w*)\s+from\s*[\"'][^\"']+[\"']", re.MULTILINE)
JS_REL_IMPORT_RE = re.compile(r"""(?:import\s+[^;\n]*?\s+from\s+|import\s+|require\s*\(\s*)[\"'](\.[^\"']+)[\"']""")
CPP_LOCAL_INCLUDE_RE = re.compile(r'#include\s*"([^"]+)"')
CSS_IMPORT_RE = re.compile(r"""@(?:import|use)\s+[\"']([^\"']+)[\"']""")


_BRACE_DELTA_STR_RE = re.compile(r"""'(?:[^'\\]|\\.)*'|"(?:[^"\\]|\\.)*"|`(?:[^`\\]|\\.)*`""")
_FUNC_BODY_SIG_RE = re.compile(
    r"^\s*(?:export\s+)?(?:public\s+|private\s+|protected\s+|static\s+|async\s+|inline\s+)*"
    r"(?:function|fn|func|void|int|bool|float|double|String|string|auto)\s+([A-Za-z_]\w*)\s*\([^)]*\)"
)

def _strip_comments_for_usage(source: str) -> str:
    """Strip /* ... */ and // comments while preserving string/template literals and newlines."""
    out: list[str] = []
    idx = 0
    total = len(source)
    in_quote = ""
    in_block = False
    escaped = False
    while idx < total:
        ch = source[idx]
        if in_block:
            if source.startswith("*/", idx):
                in_block = False
                out.append("  ")
                idx += 2
                continue
            out.append("\n" if ch == "\n" else " ")
            idx += 1
            continue
        if in_quote:
            out.append(ch)
            if escaped:
                escaped = False
            elif ch == "\\" and in_quote != "`":
                escaped = True
            elif ch == in_quote:
                in_quote = ""
            idx += 1
            continue
        if ch in ('"', "'", "`"):
            in_quote = ch
            out.append(ch)
            idx += 1
            continue
        if source.startswith("/*", idx):
            in_block = True
            out.append("  ")
            idx += 2
            continue
        if source.startswith("//", idx):
            while idx < total and source[idx] != "\n":
                out.append(" ")
                idx += 1
            continue
        out.append(ch)
        idx += 1
    return "".join(out)


def _is_test_path(path: Path) -> bool:
    name = path.name.lower()
    if any(part in ("tests", "test", "__tests__", "spec") for part in path.parts):
        return True
    return (
        name.startswith("test_")
        or ".test." in name
        or ".spec." in name
        or name.endswith("_test.go")
        or name.endswith("_test.rs")
    )


def _brace_delta(line: str) -> int:
    clean = _BRACE_DELTA_STR_RE.sub("", line)
    return clean.count("{") - clean.count("}")



def extract_brace_function_bodies(path: Path, source: str) -> dict[str, list[tuple[str, int, bool]]]:
    """Extract non-trivial function bodies from brace-delimited languages for Rule 20."""
    if path.suffix.lower() not in BRACE_CODE_EXTENSIONS:
        return {}
    lines = source.splitlines()
    funcs: dict[str, list[tuple[str, int, bool]]] = {}
    idx = 0
    total = len(lines)
    while idx < total:
        match = _FUNC_BODY_SIG_RE.match(lines[idx])
        if match and "{" in lines[idx]:
            fname = match.group(1)
            start = idx
            depth = _brace_delta(lines[idx])
            end = idx + 1
            while end < total and depth > 0:
                depth += _brace_delta(lines[end])
                end += 1
            if end - start >= 3:
                raw_lines = lines[start:end]
                raw_body = "\n".join(raw_lines)
                norm = " ".join(_strip_comments_for_usage(raw_body).split())
                digest = hashlib.md5(norm.encode("utf-8", errors="ignore")).hexdigest()
                is_sup = any("noqa" in ln.lower() and (": 20" in ln or ":20" in ln or not re.search(r"noqa\s*:", ln, re.I)) for ln in raw_lines)
                funcs.setdefault(digest, []).append((fname, start + 1, is_sup))
            idx = end
        else:
            idx += 1
    return funcs


def detect_polyglot_unused_imports(
    files: list[Path],
    suppressed_in_file: Callable[[Path, int, int], bool],
    violations: list[tuple[Path, int, int]],
) -> None:
    """Flag unused ES named, default, and namespace imports across JS/TS files for Rule 21."""
    for fpath in files:
        if fpath.suffix.lower() not in (".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"):
            continue
        try:
            source = fpath.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue

        stripped_source = _strip_comments_for_usage(source)
        offsets = build_line_offsets(source)
        flagged_lines: set[int] = set()
        for pat, is_named in (
            (ES_MULTILINE_NAMED_IMPORT_RE, True),
            (ES_DEFAULT_IMPORT_RE, False),
            (ES_NS_IMPORT_RE, False),
        ):
            for match in pat.finditer(source):
                lineno = offset_to_lineno(offsets, match.start())
                if lineno in flagged_lines:
                    continue
                rest_cleaned = stripped_source[match.end() :]
                raw_specs = match.group(1).split(",") if is_named else [match.group(1)]
                for raw_item in raw_specs:
                    part = raw_item.strip()
                    if not part or part.startswith("type "):
                        continue
                    ident = part.split(" as ")[-1].strip()
                    if ident and not re.search(rf"\b{re.escape(ident)}\b", rest_cleaned):
                        if not suppressed_in_file(fpath, lineno, 21):
                            violations.append((fpath, lineno, 21))
                            flagged_lines.add(lineno)
                            break


def _resolve_polyglot_target(src_file: Path, spec: str, by_resolved: dict[Path, Path]) -> Path | None:
    cand_base = (src_file.parent / spec).resolve()
    candidates = [cand_base]
    for ext in (".ts", ".tsx", ".js", ".jsx", ".mjs", ".css", ".scss", ".h", ".hpp"):
        candidates.append(Path(f"{cand_base}{ext}").resolve())
        candidates.append((cand_base / f"index{ext}").resolve())
    for cand in candidates:
        if cand in by_resolved and cand != src_file:
            return by_resolved[cand]
    return None


def detect_polyglot_module_graph_issues(
    files: list[Path],
    suppressed_in_file: Callable[[Path, int, int], bool],
    violations: list[tuple[Path, int, int]],
) -> None:
    """Detect dead files (Rule 29) and circular imports (Rule 30) across JS/TS, C/C++, and CSS."""
    target_exts = {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".c", ".cpp", ".cc", ".cxx", ".h", ".hpp", ".css", ".scss"}
    graph_files = [f for f in files if f.suffix.lower() in target_exts]
    if len(graph_files) < 2:
        return

    by_resolved = {f.resolve(): f for f in graph_files}
    graph: dict[Path, set[Path]] = defaultdict(set)
    imported_targets: set[Path] = set()

    for fpath in graph_files:
        try:
            text = fpath.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        specs = JS_REL_IMPORT_RE.findall(text) + CPP_LOCAL_INCLUDE_RE.findall(text) + CSS_IMPORT_RE.findall(text)
        for spec in specs:
            target = _resolve_polyglot_target(fpath.resolve(), spec, by_resolved)
            if target is not None:
                graph[fpath].add(target)
                imported_targets.add(target)

    entry_names = {"index", "main", "app", "setup_gui_ui", "setup_gui_theme"}
    c_impl_exts = {".c", ".cpp", ".cc", ".cxx"}
    for fpath in graph_files:
        if fpath.suffix.lower() in c_impl_exts:
            continue
        if fpath.stem.lower() in entry_names or _is_test_path(fpath):
            continue
        if fpath not in imported_targets and not suppressed_in_file(fpath, 1, 29):
            violations.append((fpath, 1, 29))

    visited: set[Path] = set()
    cyclic: set[Path] = set()

    def dfs(node: Path, stack: list[Path], on_stack: set[Path]) -> None:
        visited.add(node)
        stack.append(node)
        on_stack.add(node)
        for nxt in graph.get(node, ()):
            if nxt not in visited:
                dfs(nxt, stack, on_stack)
            elif nxt in on_stack:
                cyclic.update(stack[stack.index(nxt) :])
        stack.pop()
        on_stack.discard(node)

    for start in list(graph.keys()):
        if start not in visited:
            dfs(start, [], set())

    for fpath in cyclic:
        if not suppressed_in_file(fpath, 1, 30):
            violations.append((fpath, 1, 30))
