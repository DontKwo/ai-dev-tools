"""Universal multi-language static analysis rules for non-Python code, styles, and markup."""

from __future__ import annotations

import hashlib
import re
from collections import defaultdict
from pathlib import Path
from typing import Callable

from scripts.custom_linter import CustomLinterConfig

DOC_EXTENSIONS = {".md", ".txt", ".rst"}

BRACE_CODE_EXTENSIONS = {
    ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs",
    ".rs", ".go", ".c", ".cpp", ".cc", ".cxx", ".h", ".hpp", ".hh",
    ".m", ".mm", ".cu", ".cuh", ".java", ".kt", ".kts", ".cs",
    ".dart", ".swift", ".php", ".zig", ".scala", ".groovy",
}

STYLE_EXTENSIONS = {".css", ".scss", ".sass", ".less", ".pcss", ".tcss"}

POLYGLOT_CODE_EXTENSIONS = BRACE_CODE_EXTENSIONS | {
    ".fs", ".rb", ".lua", ".ex", ".exs", ".hs", ".jl", ".r",
    ".f90", ".f95", ".sql", ".sh", ".bash", ".zsh", ".fish", ".ps1", ".psm1", ".bat", ".cmd",
    ".html", ".htm", ".vue", ".svelte", ".astro", ".mdx", ".qml", ".slint", ".razor", ".cshtml",
}

EMPTY_CATCH_RE = re.compile(
    r"(?:"
    r"\bcatch\s*(?:\([^)]*\))?\s*\{\s*\}"
    r"|\bErr\s*\(\s*_\s*\)\s*=>\s*\{\s*\}"
    r"|\bif\s+err\s*!=\s*nil\s*\{\s*\}"
    r")"
)

EMPTY_FUNC_RE = re.compile(
    r"^\s*(?:export\s+)?(?:async\s+)?"
    r"(?:function\s+[A-Za-z_]\w*\s*\([^)]*\)(?:\s*:\s*[^\{]+)?\s*\{\s*\}"
    r"|fn\s+[A-Za-z_]\w*\s*(?:<[^>]*>)?\s*\([^)]*\)(?:\s*->\s*[^\{]+)?\s*\{\s*\}"
    r"|func\s+[A-Za-z_]\w*\s*\([^)]*\)[^{]*\{\s*\}"
    r"|(?:public|private|protected|static|inline|virtual|override|\s)*"
    r"(?:void|int|bool|float|double|auto|String|string)\s+[A-Za-z_]\w*\s*\([^)]*\)\s*\{\s*\}"
    r"|def\s+[A-Za-z_]\w*(?:\([^)]*\))?\s*;\s*end)\s*$"
)

TS_FUNC_SIG_RE = re.compile(
    r"^\s*(?:export\s+)?(?:async\s+)?function\s+([A-Za-z_]\w*)\s*(?:<[^>]*>)?\(([^)]*)\)\s*(?::\s*([^\{]+))?\s*\{"
)
TS_ANY_PARAM_RE = re.compile(r"\b[A-Za-z_]\w*\s*:\s*any\b")
TS_ANY_RETURN_RE = re.compile(r"\)\s*:\s*any\b")

LOOSE_NULL_RE = re.compile(r"(?<![=!])(?:==|!=)(?!=)\s*(?:null|undefined)\b")
CPP_NULL_CMP_RE = re.compile(r"(?:==|!=)\s*NULL\b")
LEGACY_FMT_RE = re.compile(r"\bsprintf\s*\(|\butil\.format\s*\(")
ABS_PATH_LIT_RE = re.compile(r"""["']([A-Za-z]:[\\/][^"'\n]+|/(?:home|Users)/[^"'\n]+)["']""")
HEX_COLOR_RE = re.compile(r"#(?:[0-9A-Fa-f]{3}|[0-9A-Fa-f]{6}|[0-9A-Fa-f]{8})\b")

OS_API_POLYGLOT_RE = re.compile(
    r"\b(?:windows\.h|CreateProcess[AW]?|RegOpenKey|RegSetValue|ShellExecute[AW]?|"
    r"xdg-open|xdg-mime|osascript|launchctl|NSWorkspace|AppKit|CoreFoundation|"
    r"reg\.exe|cmd\.exe|winreg)\b"
)
PLATFORM_GUARD_RE = re.compile(
    r"(?:process\.platform|#\[cfg\(target_os|#ifdef\s+(?:_WIN32|_WIN64|__APPLE__|__linux__)|"
    r"runtime\.GOOS|OperatingSystem\.Is|Platform\.is(?:Windows|MacOS|Linux)|uname)",
    re.IGNORECASE,
)

VAR_DECL_RE = re.compile(
    r"\b(?:let|const|var|mut|auto|int|float|double|String|string)\s+([A-Za-z_]\w*)\s*(?::[^=]+)?="
)
RETURN_EXPR_RE = re.compile(r"(?:^|[;{}])\s*return\s+([^;{}\n]+);?")
MATH_OP_RE = re.compile(r"(?<!/)/(?!/)|\*|\+|-(?!>)")

UNSAFE_EXEC_RE = re.compile(
    r"(?:\beval\s*\(|new\s+Function\s*\(|child_process\.exec\s*\(|"
    r"\.innerHTML\s*=|dangerouslySetInnerHTML|\b(?:system|popen|gets|strcpy|shell_exec)\s*\(|"
    r"Runtime\.getRuntime\(\)\.exec\s*\()"
)
UNSAFE_DESER_RE = re.compile(
    r"(?:\bObjectInputStream\b|\bBinaryFormatter\b|\bunserialize\s*\(|"
    r"\bMarshal\.load\b|\bYAML\.load\b|node-serialize)"
)
SQL_CALL_RE = re.compile(
    r"(?:\.(?:query|execute|raw|exec)|db\.Exec|sql_query)\s*\("
)
SQL_VERB_RE = re.compile(r"\b(?:SELECT|INSERT|UPDATE|DELETE)\b", re.IGNORECASE)

TAUTOLOGICAL_TEST_RE = re.compile(
    r"(?:expect\(\s*true\s*\)\.toBe\(\s*true\s*\)|"
    r"expect\(\s*1\s*\)\.toBe\(\s*1\s*\)|"
    r"\bassert!\(\s*true\s*\)|"
    r"\b(?:EXPECT|ASSERT)_TRUE\(\s*true\s*\)|"
    r"\b(?:assertTrue|Assert\.True|XCTAssertTrue)\(\s*true\s*\)|"
    r"expect\(\s*true\s*,\s*isTrue\s*\)|"
    r"\b(?:it|test)\(\s*[\"'][^\"']*[\"']\s*,\s*(?:async\s*)?\(\s*\)\s*=>\s*\{\s*\}\s*\))"
)

HALLUCINATED_POLYGLOT_RE = re.compile(
    r"(?:#include\s*<iostream\.h>|"
    r"import\s*\{[^}]*\buseFetch\b[^}]*\}\s*from\s*[\"']react[\"']|"
    r"\bfs\.readFileAsync\b)"
)

IMPORT_STMT_RE = re.compile(
    r"^(?:import\s+(?:.+?\s+from\s+)?[\"'][^\"']+[\"']|const\s+\w+\s*=\s*require\(|"
    r"#include\s*[<\"][^>\"]+[>\"]|using\s+[A-Za-z_][\w.]*\s*;|use\s+[A-Za-z_][\w:]*\s*;)"
)
TOP_EXEC_START_RE = re.compile(
    r"^(?:export\s+)?(?:async\s+)?(?:function|class|def|fn|func|struct|enum|const|let|var)\b"
)

ES_NAMED_IMPORT_RE = re.compile(r"^\s*import\s*\{([^}]+)\}\s*from\s*[\"'][^\"']+[\"']")
JS_REL_IMPORT_RE = re.compile(r"""(?:import\s+[^;]*?\s+from\s+|import\s+|require\s*\(\s*)[\"'](\.[^\"']+)[\"']""")
CPP_LOCAL_INCLUDE_RE = re.compile(r'#include\s*"([^"]+)"')
CSS_IMPORT_RE = re.compile(r"""@(?:import|use)\s+[\"']([^\"']+)[\"']""")


def _strip_line_comment(line: str, suffix: str) -> str:
    if suffix in (".sh", ".bash", ".zsh", ".fish", ".rb", ".r", ".jl"):
        return line.split("#", 1)[0]
    if suffix in (".sql", ".lua", ".hs"):
        return line.split("--", 1)[0]
    return line.split("//", 1)[0]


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
    clean = re.sub(r"""(["'])(?:\\.|(?!\1).)*\1|`(?:\\.|[^`])*`""", "", line)
    return clean.count("{") - clean.count("}")


def _scan_css_duplicate_props(path: Path, lines: list[str], suppressed_fn: Callable[[str, int | None], bool], violations: list[tuple[Path, int, int]]) -> None:
    seen_props: list[set[str]] = []
    for lineno, line in enumerate(lines, 1):
        clean = re.sub(r"/\*.*?\*/", "", line).strip()
        if "{" in clean:
            seen_props.append(set())
        if seen_props and ":" in clean and not clean.startswith(("@", "//", "/*")) and "{" not in clean:
            prop_match = re.match(r"^([a-z-]+)\s*:", clean)
            if prop_match:
                prop = prop_match.group(1)
                if prop in seen_props[-1] and not suppressed_fn(line, 43):
                    violations.append((path, lineno, 43))
                seen_props[-1].add(prop)
        if "}" in clean and seen_props:
            seen_props.pop()


def _scan_js_duplicate_keys(path: Path, lines: list[str], suppressed_fn: Callable[[str, int | None], bool], violations: list[tuple[Path, int, int]]) -> None:
    brace_keys: list[set[str]] = []
    for lineno, line in enumerate(lines, 1):
        clean = _strip_line_comment(line, path.suffix).strip()
        if "{" in clean and not re.search(r"\b(?:if|else|for|while|switch|try|catch|function|class)\b", clean):
            brace_keys.append(set())
        elif brace_keys:
            key_match = re.match(r"""^(?:["']([A-Za-z0-9_-]+)["']|([A-Za-z_]\w*))\s*:""", clean)
            if key_match:
                key = key_match.group(1) or key_match.group(2)
                if key in brace_keys[-1] and not suppressed_fn(line, 43):
                    violations.append((path, lineno, 43))
                brace_keys[-1].add(key)
        if "}" in clean and brace_keys:
            brace_keys.pop()


def _scan_multiline_math_breaks(path: Path, lines: list[str], suppressed_fn: Callable[[str, int | None], bool], violations: list[tuple[Path, int, int]]) -> None:
    total = len(lines)
    idx = 0
    while idx < total:
        line = lines[idx]
        if re.match(r"^\s*(?:const|let|var|auto|double|float|int)?\s*[A-Za-z_]\w*\s*=\s*(?:[^;{}]*[+\-*/]\s*)?$", line):
            end_idx = idx + 1
            while end_idx < total and end_idx - idx < 6 and ";" not in lines[end_idx - 1]:
                if ";" in lines[end_idx]:
                    chunk = " ".join(ln.strip() for ln in lines[idx : end_idx + 1])
                    if len(chunk) <= 140 and re.search(r"[+\-*/]", chunk) and not suppressed_fn(line, 44):
                        violations.append((path, idx + 1, 44))
                    break
                end_idx += 1
        idx += 1


def _scan_unchained_rethrows(path: Path, lines: list[str], suppressed_fn: Callable[[str, int | None], bool], violations: list[tuple[Path, int, int]]) -> None:
    in_catch_var: str | None = None
    catch_depth = 0
    for lineno, line in enumerate(lines, 1):
        clean = _strip_line_comment(line, path.suffix)
        check_part = clean
        catch_match = re.search(r"\bcatch\s*\(\s*(?:[A-Za-z_]\w*\s+)?([A-Za-z_]\w*)\s*\)", clean)
        if catch_match:
            in_catch_var = catch_match.group(1)
            check_part = clean[catch_match.end() :]
            catch_depth = _brace_delta(check_part)
        elif in_catch_var:
            catch_depth += _brace_delta(clean)
        if in_catch_var:
            if re.search(r"\bthrow\s+new\s+(?:[A-Za-z_]\w*)?(?:Error|Exception)\s*\(", check_part):
                has_cause = bool(re.search(rf"\b{re.escape(in_catch_var)}\b", check_part)) or ("cause" in check_part)
                if not has_cause and not suppressed_fn(line, 27):
                    violations.append((path, lineno, 27))
            if catch_depth <= 0:
                in_catch_var = None
                catch_depth = 0


def scan_polyglot_file(
    path: Path,
    source: str,
    lines: list[str],
    violations: list[tuple[Path, int, int]],
    suppressed_fn: Callable[[str, int | None], bool],
    vague_vars: set[str],
    allowed_short_vars: set[str],
    custom_cfg: CustomLinterConfig | None = None,
) -> None:
    """Scan non-Python code, stylesheet, and markup files for polyglot rules."""
    suffix = path.suffix.lower()
    if suffix == ".py" or suffix in DOC_EXTENSIONS:
        return

    is_test = _is_test_path(path)
    is_style = suffix in STYLE_EXTENSIONS
    is_brace = suffix in BRACE_CODE_EXTENSIONS
    has_file_platform_guard = bool(PLATFORM_GUARD_RE.search(source))
    file_platform_named = any(tok in path.name.lower() for tok in ("win", "linux", "mac", "darwin", "posix"))
    theme_exempt = any(tok in path.name.lower() for tok in ("theme", "palette", "color", "token", "style"))

    depth = 0
    try_depth = 0
    seen_non_import = False
    allowed_extra = custom_cfg.allowed_vars if custom_cfg else set()
    banned_extra = custom_cfg.banned_vars if custom_cfg else set()

    for lineno, line in enumerate(lines, 1):
        if suppressed_fn(line, None):
            continue
        clean = _strip_line_comment(line, suffix)
        stripped = clean.strip()

        if EMPTY_CATCH_RE.search(clean) and not suppressed_fn(line, 9):
            violations.append((path, lineno, 9))
        if is_brace and EMPTY_FUNC_RE.match(clean) and not suppressed_fn(line, 10):
            violations.append((path, lineno, 10))

        if suffix in (".ts", ".tsx"):
            sig_m = TS_FUNC_SIG_RE.match(clean)
            if sig_m:
                params_str, ret_str = sig_m.group(2), sig_m.group(3)
                missing_ret = ret_str is None and sig_m.group(1) != "constructor"
                untyped_param = any(
                    p.strip() and ":" not in p and not p.strip().startswith("...")
                    for p in params_str.split(",")
                )
                if (missing_ret or untyped_param or TS_ANY_PARAM_RE.search(clean) or TS_ANY_RETURN_RE.search(clean)) and not suppressed_fn(line, 11):
                    violations.append((path, lineno, 11))
            elif (TS_ANY_PARAM_RE.search(clean) or TS_ANY_RETURN_RE.search(clean)) and not suppressed_fn(line, 11):
                violations.append((path, lineno, 11))

        if is_brace and IMPORT_STMT_RE.match(stripped):
            if try_depth > 0 and not suppressed_fn(line, 22):
                violations.append((path, lineno, 22))
            elif depth > 0 and not suppressed_fn(line, 13):
                violations.append((path, lineno, 13))
            elif seen_non_import and not suppressed_fn(line, 12):
                violations.append((path, lineno, 12))
        elif is_brace and depth == 0 and TOP_EXEC_START_RE.match(stripped):
            seen_non_import = True

        if suffix in (".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".php"):
            if LOOSE_NULL_RE.search(clean) and not suppressed_fn(line, 15):
                violations.append((path, lineno, 15))
        if suffix in (".c", ".cpp", ".cc", ".cxx", ".h", ".hpp", ".hh"):
            if CPP_NULL_CMP_RE.search(clean) and not suppressed_fn(line, 15):
                violations.append((path, lineno, 15))
        if is_brace and LEGACY_FMT_RE.search(clean) and not suppressed_fn(line, 16):
            violations.append((path, lineno, 16))

        if not is_test and "example" not in path.name.lower() and ABS_PATH_LIT_RE.search(clean):
            if not suppressed_fn(line, 26):
                violations.append((path, lineno, 26))

        if (is_style or is_brace) and not theme_exempt and HEX_COLOR_RE.search(clean):
            if not suppressed_fn(line, 28):
                violations.append((path, lineno, 28))

        if not has_file_platform_guard and not file_platform_named and OS_API_POLYGLOT_RE.search(clean):
            if not suppressed_fn(line, 32):
                violations.append((path, lineno, 32))

        if is_brace:
            for var_m in VAR_DECL_RE.finditer(clean):
                var_name = var_m.group(1)
                if var_name.lower() in banned_extra:
                    if not suppressed_fn(line, 38):
                        violations.append((path, lineno, 38))
                elif var_name not in allowed_short_vars and var_name not in allowed_extra:
                    if len(var_name) == 1 or var_name.lower() in vague_vars:
                        if not suppressed_fn(line, 38):
                            violations.append((path, lineno, 38))

        ret_m = RETURN_EXPR_RE.search(clean)
        if is_brace and ret_m and not re.search(r"[\"']", ret_m.group(1)):
            if len(MATH_OP_RE.findall(ret_m.group(1))) >= 4 and not suppressed_fn(line, 39):
                violations.append((path, lineno, 39))

        if not is_test:
            if UNSAFE_EXEC_RE.search(clean) and not suppressed_fn(line, 92):
                violations.append((path, lineno, 92))
            if UNSAFE_DESER_RE.search(clean) and not suppressed_fn(line, 93):
                violations.append((path, lineno, 93))
            if SQL_CALL_RE.search(clean) and SQL_VERB_RE.search(clean) and ("${" in clean or " + " in clean or "f\"" in clean):
                if not suppressed_fn(line, 94):
                    violations.append((path, lineno, 94))
        elif TAUTOLOGICAL_TEST_RE.search(clean) and not suppressed_fn(line, 96):
            violations.append((path, lineno, 96))

        if HALLUCINATED_POLYGLOT_RE.search(clean) and not suppressed_fn(line, 100):
            violations.append((path, lineno, 100))

        if re.search(r"\btry\s*\{", clean):
            try_depth += 1
        delta = _brace_delta(clean)
        depth = max(0, depth + delta)
        if try_depth > 0 and delta < 0:
            try_depth = max(0, try_depth + delta)

    if is_style:
        _scan_css_duplicate_props(path, lines, suppressed_fn, violations)
    elif suffix in (".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"):
        _scan_js_duplicate_keys(path, lines, suppressed_fn, violations)
    if is_brace:
        _scan_multiline_math_breaks(path, lines, suppressed_fn, violations)
        _scan_unchained_rethrows(path, lines, suppressed_fn, violations)


def extract_brace_function_bodies(path: Path, source: str) -> dict[str, tuple[str, int, str]]:
    """Extract non-trivial function bodies from brace-delimited languages for Rule 20."""
    if path.suffix.lower() not in BRACE_CODE_EXTENSIONS:
        return {}
    lines = source.splitlines()
    funcs: dict[str, tuple[str, int, str]] = {}
    sig_re = re.compile(
        r"^\s*(?:export\s+)?(?:public\s+|private\s+|protected\s+|static\s+|async\s+|inline\s+)*"
        r"(?:function|fn|func|void|int|bool|float|double|String|string|auto)\s+([A-Za-z_]\w*)\s*\([^)]*\)"
    )
    idx = 0
    total = len(lines)
    while idx < total:
        match = sig_re.match(lines[idx])
        if match and "{" in lines[idx]:
            fname = match.group(1)
            start = idx
            depth = _brace_delta(lines[idx])
            end = idx + 1
            while end < total and depth > 0:
                depth += _brace_delta(lines[end])
                end += 1
            if end - start >= 3:
                body = "\n".join(lines[start:end])
                digest = hashlib.md5(body.encode("utf-8", errors="ignore")).hexdigest()
                funcs[digest] = (fname, start + 1, body)
            idx = end
        else:
            idx += 1
    return funcs


def detect_polyglot_unused_imports(
    files: list[Path],
    suppressed_in_file: Callable[[Path, int, int], bool],
    violations: list[tuple[Path, int, int]],
) -> None:
    """Flag unused ES named imports across JS/TS files for Rule 21."""
    for fpath in files:
        if fpath.suffix.lower() not in (".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"):
            continue
        try:
            lines = fpath.read_text(encoding="utf-8", errors="ignore").splitlines()
        except OSError:
            continue
        for idx, line in enumerate(lines, 1):
            match = ES_NAMED_IMPORT_RE.match(line)
            if not match:
                continue
            rest = "\n".join(lines[idx:])
            for raw_item in match.group(1).split(","):
                part = raw_item.strip()
                if not part:
                    continue
                ident = part.split(" as ")[-1].strip()
                if ident and not re.search(rf"\b{re.escape(ident)}\b", rest):
                    if not suppressed_in_file(fpath, idx, 21):
                        violations.append((fpath, idx, 21))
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
    target_exts = {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".c", ".cpp", ".h", ".hpp", ".css", ".scss"}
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
    for fpath in graph_files:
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
