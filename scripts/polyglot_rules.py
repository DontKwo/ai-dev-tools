"""Universal multi-language static analysis rules for non-Python code, styles, and markup."""

from __future__ import annotations

import hashlib
import re
from collections import defaultdict
from pathlib import Path
from typing import Callable

from scripts.custom_linter import CustomLinterConfig
from scripts.linter_rules_core import build_line_offsets, iter_markup_open_tags, offset_to_lineno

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
MULTILINE_EMPTY_CATCH_RE = re.compile(
    r"(?:\bcatch\s*(?:\([^)]*\))?\s*\{\s*\}|\bErr\s*\(\s*_\s*\)\s*=>\s*\{\s*\}|\bif\s+err\s*!=\s*nil\s*\{\s*\})"
)

EMPTY_FUNC_RE = re.compile(
    r"^\s*(?:export\s+)?(?:async\s+)?"
    r"(?:function\s+[A-Za-z_]\w*\s*(?:<[^>\n]*>)?\s*\([^)]*\)(?:\s*:\s*[^\{]+)?\s*\{\s*\}"
    r"|fn\s+[A-Za-z_]\w*\s*(?:<[^>]*>)?\s*\([^)]*\)(?:\s*->\s*[^\{]+)?\s*\{\s*\}"
    r"|func\s+[A-Za-z_]\w*\s*\([^)]*\)[^{]*\{\s*\}"
    r"|(?:(?:public|private|protected|static|inline|virtual|override)\s+)*"
    r"(?:void|int|bool|float|double|auto|String|string)\s+[A-Za-z_]\w*\s*\([^)]*\)\s*\{\s*\}"
    r"|def\s+[A-Za-z_]\w*(?:\([^)]*\))?\s*;\s*end)\s*$"
)
MULTILINE_EMPTY_FUNC_RE = re.compile(
    r"^[ \t]*(?:export\s+)?(?:async\s+)?"
    r"(?:function\s+[A-Za-z_]\w*\s*(?:<[^>\n]*>)?\s*\([^)]*\)(?:\s*:\s*[^\{]+)?\s*\{\s*\}"
    r"|fn\s+[A-Za-z_]\w*\s*(?:<[^>]*>)?\s*\([^)]*\)(?:\s*->\s*[^\{]+)?\s*\{\s*\}"
    r"|func\s+[A-Za-z_]\w*\s*\([^)]*\)[^{]*\{\s*\}"
    r"|(?:const|let)\s+[A-Za-z_]\w*\s*=\s*(?:async\s*)?\([^)]*\)\s*(?::\s*[^=]+)?=>\s*\{\s*\})",
    re.MULTILINE,
)

TS_FUNC_SIG_RE = re.compile(
    r"^\s*(?:export\s+)?(?:async\s+)?function\s+([A-Za-z_]\w*)\b"
)
TS_ARROW_SIG_RE = re.compile(
    r"^\s*(?:export\s+)?(?:const|let)\s+([A-Za-z_]\w*)\s*=\s*(?:async\s+)?\("
)
TS_METHOD_SIG_RE = re.compile(
    r"^\s*(?:(?:public|private|protected|static|readonly|async)\s+)*([A-Za-z_]\w*)\s*(?:<|\()"
)
TS_NON_METHOD_KEYWORDS = {"if", "for", "while", "switch", "catch", "constructor", "function", "return", "else", "new", "typeof", "await"}
TS_ANY_PARAM_RE = re.compile(r"\b[A-Za-z_]\w*\s*:\s*any\b")
TS_ANY_RETURN_RE = re.compile(r"\)\s*:\s*any\b")

LOOSE_NULL_RE = re.compile(
    r"(?<![=!])(?:==|!=)(?!=)\s*(?:null|undefined)\b|\b(?:null|undefined)\s*(?<![=!])(?:==|!=)(?!=)"
)
CPP_NULL_CMP_RE = re.compile(r"(?:==|!=)\s*NULL\b|\bNULL\s*(?:==|!=)")
LEGACY_FMT_RE = re.compile(r"\bsprintf\s*\(|\butil\.format\s*\(")
ABS_PATH_LIT_RE = re.compile(r"""["'][^"'\n]*(?:[A-Za-z]:(?:\\|/(?!/))[^"'\n]+|/(?:home|Users)/[^"'\n]+)["']""")
HEX_COLOR_RE = re.compile(
    r"#(?:[0-9A-Fa-f]{3}|[0-9A-Fa-f]{6}|[0-9A-Fa-f]{8})\b|\b(?:rgba?|hsla?|oklch)\s*\([^)]+\)"
)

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
    r"\b(?:let\s+mut|let|const|var|mut|auto|int|float|double|String|string)\s+([A-Za-z_]\w*)\s*(?::[^=]+)?="
    r"|\b([A-Za-z_]\w*)\s*:="
)
RETURN_EXPR_RE = re.compile(r"(?:^|[;{}])\s*return\s+([^;{}\n]+);?")
MATH_OP_RE = re.compile(r"(?<!/)/(?!/)|\*|\+|-(?!>)")

UNSAFE_EXEC_RE = re.compile(
    r"(?:\beval\s*\(|new\s+Function\s*\(|child_process\.exec\s*\(|"
    r"\.innerHTML\s*=|dangerouslySetInnerHTML|\b(?:system|popen|gets|strcpy|shell_exec)\s*\(|"
    r"Runtime\.getRuntime\(\)\.exec\s*\()"
)
SHELL_UNSAFE_EVAL_RE = re.compile(r"(?:^|[;&|]\s*)eval\s+(?:[\"'][^\"']*\$|\$[A-Za-z_{])")
UNSAFE_DESER_RE = re.compile(
    r"(?:\bObjectInputStream\b|\bBinaryFormatter\b|\bunserialize\s*\(|"
    r"\bMarshal\.load\b|\bYAML\.load\b|node-serialize)"
)
SQL_CALL_RE = re.compile(r"(?:\.(?:query|execute|executeQuery|rawQuery|raw|exec)|db\.Exec|sql_query|sqlx?::query)\s*\(")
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
    r"^(?:import\s+(?:.+?\s+from\s+)?[\"'][^\"']+[\"']|(?:const|let|var)\s+(?:\w+|\{[^}]+\})\s*=\s*require\(|"
    r"#include\s*[<\"][^>\"]+[>\"]|using\s+[A-Za-z_][\w.]*\s*;|use\s+[A-Za-z_][\w:]*\s*;)"
)
TOP_EXEC_START_RE = re.compile(
    r"^(?:export\s+)?(?:async\s+)?(?:function|class|def|fn|func|struct|enum|const|let|var)\b"
)

ES_MULTILINE_NAMED_IMPORT_RE = re.compile(r"^\s*import\s*\{([^}]+)\}\s*from\s*[\"'][^\"']+[\"']", re.MULTILINE | re.DOTALL)
ES_DEFAULT_IMPORT_RE = re.compile(r"^\s*import\s+([A-Za-z_]\w*)\s+from\s*[\"'][^\"']+[\"']", re.MULTILINE)
ES_NS_IMPORT_RE = re.compile(r"^\s*import\s*\*\s*as\s+([A-Za-z_]\w*)\s+from\s*[\"'][^\"']+[\"']", re.MULTILINE)
JS_REL_IMPORT_RE = re.compile(r"""(?:import\s+[^;\n]*?\s+from\s+|import\s+|require\s*\(\s*)[\"'](\.[^\"']+)[\"']""")
CPP_LOCAL_INCLUDE_RE = re.compile(r'#include\s*"([^"]+)"')
CSS_IMPORT_RE = re.compile(r"""@(?:import|use)\s+[\"']([^\"']+)[\"']""")

JSX_MAP_RETURN_RE = re.compile(
    r"\.map\s*\(\s*(?:\([^)]*\)|[A-Za-z_]\w*)\s*=>\s*(?:\(\s*)?<([A-Za-z][A-Za-z0-9._]*)\b",
    re.MULTILINE,
)
FETCH_CALL_RE = re.compile(
    r"(?:\bfetch\s*\(|\baxios\.(?:get|post|put|delete|patch)\s*\(|"
    r"\b(?:http|dio)\.(?:get|post|put|delete|patch)\s*\(|"
    r"\bURLSession\.shared\.(?:data|dataTask)\s*\(|"
    r"\.(?:GetAsync|PostAsync|SendAsync)\s*\()"
)

_CHILD_PROC_DESTRUCT_RE = re.compile(
    r"""(?:const|let|var)\s*\{([^}]*)\}\s*=\s*require\s*\(\s*["']child_process["']\s*\)|"""
    r"""import\s*\{([^}]*)\}\s*from\s*["']child_process["']"""
)
_SQL_VAR_ASSIGN_RE = re.compile(r"""^\s*(?:const|let|var)\s+([A-Za-z_]\w*)\s*=\s*(.+)""")
_BRACE_DELTA_STR_RE = re.compile(r"""'(?:[^'\\]|\\.)*'|"(?:[^"\\]|\\.)*"|`(?:[^`\\]|\\.)*`""")
_CSS_PROP_RE = re.compile(r"^([a-z-]+)\s*:\s*[^;{]+;(?:\s*$|/\*)")
_CSS_PSEUDO_LINE_RE = re.compile(r",\s*$")
_JS_OBJ_KEY_RE = re.compile(r"""^(?:["']([A-Za-z0-9_-]+)["']|([A-Za-z_]\w*))\s*:""")
_JS_CTRL_RE = re.compile(r"\b(?:if|else|for|while|switch|try|catch|function|class)\b")
_CATCH_HDR_RE = re.compile(r"\bcatch\s*\(\s*(?:[A-Za-z_]\w*\s+)?([A-Za-z_]\w*)\s*\)")
_THROW_ERR_RE = re.compile(r"\bthrow\s+(?:new\s+)?(?:[A-Za-z_]\w*)?(?:Error|Exception)\s*\(")
_TEST_START_RE = re.compile(
    r"^\s*(?:(?:it|test)\s*\(|func\s+Test\w+\s*\(|#\[test\]\s*(?:fn\s+\w+)?|fn\s+test_\w+\s*\()"
)
_TEST_VERIFY_RE = re.compile(
    r"(?:\bexpect\s*\(|\bassert\s*\(|\b(?:debug_)?assert(?:_eq|_ne|_matches)?!\s*\(|"
    r"\bassert(?:True|Equal|Equals|False|Throws|Raises|That)\b|"
    r"\b(?:assert|require)\.\w+\s*\(|\bAssert\.|\bEXPECT_\w+|\bASSERT_\w+|\bt\.(?:Error|Fatal|Fail)\w*\s*\()"
)
_MULTILINE_TS_FN_RE = re.compile(
    r"^[ \t]*(?:export\s+)?(?:async\s+)?function\s+([A-Za-z_]\w*)\b",
    re.MULTILINE,
)
_RUST_MOD_RE = re.compile(r"^\s*(?:pub\s+)?mod\s+[A-Za-z_]\w*\s*\{")
_RUST_LIFETIME_CHAR_RE = re.compile(r"'(?:\\.|[^'\\])'")
_FUNC_BODY_SIG_RE = re.compile(
    r"^\s*(?:export\s+)?(?:public\s+|private\s+|protected\s+|static\s+|async\s+|inline\s+)*"
    r"(?:function|fn|func|void|int|bool|float|double|String|string|auto)\s+([A-Za-z_]\w*)\s*\([^)]*\)"
)


def _strip_line_comment(line: str, suffix: str) -> str:
    suf = suffix.lower()
    in_quote = ""
    escaped = False
    n = len(line)
    idx = 0
    is_rust = suf == ".rs"
    is_hash = suf in (".sh", ".bash", ".zsh", ".fish", ".rb", ".r", ".jl", ".kv", ".ps1", ".psm1")
    is_dash = suf in (".sql", ".lua", ".hs")
    while idx < n:
        ch = line[idx]
        if in_quote:
            if escaped:
                escaped = False
            elif ch == "\\" and in_quote != "`":
                escaped = True
            elif ch == in_quote:
                in_quote = ""
            idx += 1
            continue
        if ch in ('"', "`") or (ch == "'" and (not is_rust or bool(_RUST_LIFETIME_CHAR_RE.match(line, idx)))):
            in_quote = ch
            idx += 1
            continue
        if is_hash and ch == "#":
            return line[:idx]
        if is_dash and line.startswith("--", idx):
            return line[:idx]
        if not is_hash and not is_dash and line.startswith("//", idx):
            return line[:idx]
        idx += 1
    return line


def _mask_string_literals(line: str, suffix: str = "") -> str:
    """Replace string/template/regex literal bodies with empty quotes for code-pattern scanning."""
    out: list[str] = []
    in_quote = ""
    escaped = False
    n = len(line)
    idx = 0
    is_rust = suffix.lower() == ".rs"
    while idx < n:
        ch = line[idx]
        if in_quote:
            if escaped:
                escaped = False
            elif ch == "\\" and in_quote != "`":
                escaped = True
            elif ch == in_quote:
                out.append(in_quote)
                in_quote = ""
            idx += 1
            continue
        if ch in ('"', "`") or (ch == "'" and (not is_rust or bool(_RUST_LIFETIME_CHAR_RE.match(line, idx)))):
            in_quote = ch
            out.append(ch)
            idx += 1
            continue
        out.append(ch)
        idx += 1
    return "".join(out)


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


def _split_top_level_params(params_str: str) -> list[str]:
    """Split TypeScript parameter lists only on commas outside nested brackets/quotes."""
    params: list[str] = []
    current: list[str] = []
    angle = 0
    paren = 0
    brace = 0
    bracket = 0
    in_quote = ""
    escaped = False

    for char in params_str:
        if in_quote:
            current.append(char)
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == in_quote:
                in_quote = ""
            continue
        if char in ('"', "'", "`"):
            in_quote = char
            current.append(char)
        elif char == "<":
            angle += 1
            current.append(char)
        elif char == ">" and angle > 0:
            angle -= 1
            current.append(char)
        elif char == "(":
            paren += 1
            current.append(char)
        elif char == ")" and paren > 0:
            paren -= 1
            current.append(char)
        elif char == "{":
            brace += 1
            current.append(char)
        elif char == "}" and brace > 0:
            brace -= 1
            current.append(char)
        elif char == "[":
            bracket += 1
            current.append(char)
        elif char == "]" and bracket > 0:
            bracket -= 1
            current.append(char)
        elif char == "," and angle == 0 and paren == 0 and brace == 0 and bracket == 0:
            item = "".join(current).strip()
            if item:
                params.append(item)
            current = []
        else:
            current.append(char)

    tail = "".join(current).strip()
    if tail:
        params.append(tail)
    return params


def _extract_ts_param_name(param: str) -> str:
    head = param.split(":", 1)[0].split("=", 1)[0].strip()
    head = head.lstrip(".").rstrip("?").strip()
    if re.fullmatch(r"[A-Za-z_]\w*", head):
        return head
    return ""


def _skip_balanced(text: str, idx: int, open_ch: str, close_ch: str) -> int:
    depth = 0
    in_quote = ""
    escaped = False
    n = len(text)
    while idx < n:
        ch = text[idx]
        if in_quote:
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
        elif ch == open_ch:
            depth += 1
        elif ch == close_ch and not (close_ch == ">" and idx > 0 and text[idx - 1] == "="):
            depth -= 1
            if depth == 0:
                return idx + 1
        idx += 1
    return -1


def _parse_ts_sig_after_name(text: str, pos: int) -> tuple[str, str | None, str] | None:
    n = len(text)
    while pos < n and text[pos].isspace():
        pos += 1
    if pos < n and text[pos] == "<":
        end_gen = _skip_balanced(text, pos, "<", ">")
        if end_gen == -1:
            return None
        pos = end_gen
        while pos < n and text[pos].isspace():
            pos += 1
    if pos >= n or text[pos] != "(":
        return None
    end_paren = _skip_balanced(text, pos, "(", ")")
    if end_paren == -1:
        return None
    params_str = text[pos + 1 : end_paren - 1]
    rest = text[end_paren:]
    m_ret = re.match(r"^\s*(?::\s*(.+?))?\s*(?:\{|=>)", rest, re.DOTALL)
    if not m_ret:
        return None
    ret_str = m_ret.group(1)
    return params_str, ret_str, text[: end_paren + m_ret.end()]


def _scan_ts_signature(
    path: Path,
    lineno: int,
    line: str,
    clean: str,
    suppressed_fn: Callable[[str, int | None], bool],
    vague_vars: set[str],
    allowed_short_vars: set[str],
    allowed_extra: set[str],
    banned_extra: set[str],
    violations: list[tuple[Path, int, int]],
) -> None:
    fname = ""
    parsed: tuple[str, str | None, str] | None = None
    sig_m = TS_FUNC_SIG_RE.match(clean)
    if sig_m:
        fname = sig_m.group(1)
        parsed = _parse_ts_sig_after_name(clean, sig_m.end())
    else:
        arrow_m = TS_ARROW_SIG_RE.match(clean)
        if arrow_m:
            fname = arrow_m.group(1)
            parsed = _parse_ts_sig_after_name(clean, arrow_m.end() - 1)
        else:
            method_m = TS_METHOD_SIG_RE.match(clean)
            if method_m and method_m.group(1) not in TS_NON_METHOD_KEYWORDS:
                fname = method_m.group(1)
                parsed = _parse_ts_sig_after_name(clean, method_m.start(1) + len(fname))

    if parsed is not None:
        params_str, ret_str, sig_slice = parsed
        missing_ret = (ret_str is None or not ret_str.strip()) and fname != "constructor"
        top_params = _split_top_level_params(params_str)
        untyped_param = any(":" not in param and not param.strip().startswith("...") for param in top_params)
        has_any = bool(TS_ANY_PARAM_RE.search(sig_slice) or TS_ANY_RETURN_RE.search(sig_slice))
        if (missing_ret or untyped_param or has_any) and not suppressed_fn(line, 11):
            violations.append((path, lineno, 11))
        for param in top_params:
            pname = _extract_ts_param_name(param)
            if not pname:
                continue
            if pname.lower() in banned_extra or (
                pname not in allowed_short_vars
                and pname not in allowed_extra
                and (len(pname) == 1 or pname.lower() in vague_vars)
            ):
                if not suppressed_fn(line, 38):
                    violations.append((path, lineno, 38))
    elif (TS_ANY_PARAM_RE.search(clean) or TS_ANY_RETURN_RE.search(clean)) and not suppressed_fn(line, 11):
        violations.append((path, lineno, 11))


def _scan_multiline_empty_blocks(
    path: Path,
    source: str,
    lines: list[str],
    suppressed_fn: Callable[[str, int | None], bool],
    violations: list[tuple[Path, int, int]],
) -> None:
    offsets = build_line_offsets(source)
    already_catch = {ln for _, ln, code in violations if code == 9}
    already_func = {ln for _, ln, code in violations if code == 10}
    for match in MULTILINE_EMPTY_CATCH_RE.finditer(source):
        if "\n" not in match.group(0):
            continue
        lineno = offset_to_lineno(offsets, match.start())
        line_text = lines[lineno - 1] if lineno <= len(lines) else ""
        if lineno not in already_catch and not suppressed_fn(line_text, 9):
            violations.append((path, lineno, 9))
    for match in MULTILINE_EMPTY_FUNC_RE.finditer(source):
        if "\n" not in match.group(0):
            continue
        lineno = offset_to_lineno(offsets, match.start())
        line_text = lines[lineno - 1] if lineno <= len(lines) else ""
        if lineno not in already_func and not suppressed_fn(line_text, 10):
            violations.append((path, lineno, 10))


def _scan_css_duplicate_props(
    path: Path,
    lines: list[str],
    suppressed_fn: Callable[[str, int | None], bool],
    violations: list[tuple[Path, int, int]],
) -> None:
    seen_props: list[set[str]] = []
    in_block_comment = False
    for lineno, line in enumerate(lines, 1):
        clean_blk, in_block_comment = _strip_block_comment_state(line, in_block_comment)
        clean = clean_blk.strip()
        if not clean:
            continue
        for ch in clean:
            if ch == "{":
                seen_props.append(set())
            elif ch == "}" and seen_props:
                seen_props.pop()
        if seen_props and ":" in clean and not clean.startswith(("@", "//", "/*", "--")) and "{" not in clean and not _CSS_PSEUDO_LINE_RE.search(clean):
            prop_match = _CSS_PROP_RE.match(clean)
            if prop_match:
                prop = prop_match.group(1)
                if prop in seen_props[-1] and not suppressed_fn(line, 43):
                    violations.append((path, lineno, 43))
                seen_props[-1].add(prop)


def _scan_js_duplicate_keys(
    path: Path,
    lines: list[str],
    suppressed_fn: Callable[[str, int | None], bool],
    violations: list[tuple[Path, int, int]],
) -> None:
    brace_stack: list[tuple[bool, set[str]]] = []
    in_block_comment = False
    for lineno, line in enumerate(lines, 1):
        clean_blk, in_block_comment = _strip_block_comment_state(line, in_block_comment)
        clean = _strip_line_comment(clean_blk, path.suffix).strip()
        if not clean:
            continue
        masked = _mask_string_literals(clean, path.suffix)
        has_open = "{" in masked
        has_close = "}" in masked
        if not has_open and brace_stack and brace_stack[-1][0]:
            key_match = _JS_OBJ_KEY_RE.match(clean)
            if key_match:
                key = key_match.group(1) or key_match.group(2)
                if key in brace_stack[-1][1] and not suppressed_fn(line, 43):
                    violations.append((path, lineno, 43))
                brace_stack[-1][1].add(key)
        if has_open or has_close:
            is_ctrl = bool(_JS_CTRL_RE.search(masked))
            for ch in masked:
                if ch == "}":
                    if brace_stack:
                        brace_stack.pop()
                elif ch == "{":
                    brace_stack.append((not is_ctrl, set()))
                    is_ctrl = False


def _scan_multiline_math_breaks(
    path: Path,
    lines: list[str],
    suppressed_fn: Callable[[str, int | None], bool],
    violations: list[tuple[Path, int, int]],
) -> None:
    total = len(lines)
    idx = 0
    while idx < total:
        line = lines[idx]
        masked_line = _mask_string_literals(_strip_line_comment(line, path.suffix), path.suffix)
        if re.match(r"^\s*(?:const|let|var|auto|double|float|int)?\s*[A-Za-z_]\w*\s*=\s*[^;{}]*$", masked_line):
            end_idx = idx + 1
            while end_idx < total and end_idx - idx < 6 and ";" not in lines[end_idx - 1]:
                if ";" in lines[end_idx]:
                    chunk = " ".join(ln.strip() for ln in lines[idx : end_idx + 1])
                    masked_chunk = _mask_string_literals(_strip_line_comment(chunk, path.suffix), path.suffix)
                    masked_chunk = masked_chunk.replace("->", " ").replace("++", " ").replace("--", " ")
                    rhs = masked_chunk.split("=", 1)[1] if "=" in masked_chunk else ""
                    if len(chunk) <= 140 and MATH_OP_RE.search(rhs) and not suppressed_fn(line, 44):
                        violations.append((path, idx + 1, 44))
                    break
                end_idx += 1
        idx += 1


def _scan_unchained_rethrows(
    path: Path,
    lines: list[str],
    suppressed_fn: Callable[[str, int | None], bool],
    violations: list[tuple[Path, int, int]],
) -> None:
    in_catch_var: str | None = None
    catch_depth = 0
    for lineno, line in enumerate(lines, 1):
        clean = _strip_line_comment(line, path.suffix)
        check_part = clean
        catch_match = _CATCH_HDR_RE.search(clean)
        if catch_match:
            in_catch_var = catch_match.group(1)
            check_part = clean[catch_match.end() :]
            catch_depth = _brace_delta(check_part)
        elif in_catch_var:
            catch_depth += _brace_delta(clean)
        if in_catch_var:
            if _THROW_ERR_RE.search(check_part):
                has_cause = bool(re.search(rf"\b{re.escape(in_catch_var)}\b", check_part)) or ("cause" in check_part)
                if not has_cause and not suppressed_fn(line, 27):
                    violations.append((path, lineno, 27))
            if catch_depth <= 0:
                in_catch_var = None
                catch_depth = 0


def _scan_jsx_map_keys(
    path: Path,
    source: str,
    lines: list[str],
    suppressed_fn: Callable[[str, int | None], bool],
    violations: list[tuple[Path, int, int]],
) -> None:
    suf = path.suffix.lower()
    if suf not in (".jsx", ".tsx"):
        return
    clean_src = _strip_comments_for_usage(source)
    open_tags = iter_markup_open_tags(clean_src)
    tags_by_start = {t.start: t for t in open_tags}
    already_98: set[int] = set()
    for match in JSX_MAP_RETURN_RE.finditer(clean_src):
        tag_start = match.start(1) - 1
        tag = tags_by_start.get(tag_start)
        if tag is None:
            continue
        lineno = tag.line
        line_text = lines[lineno - 1] if lineno - 1 < len(lines) else ""
        if lineno not in already_98 and not suppressed_fn(line_text, 98):
            if not re.search(r"\bkey\s*=", tag.attrs):
                violations.append((path, lineno, 98))
                already_98.add(lineno)


def _scan_polyglot_test_quality(
    path: Path,
    lines: list[str],
    suppressed_fn: Callable[[str, int | None], bool],
    violations: list[tuple[Path, int, int]],
) -> None:
    total = len(lines)
    idx = 0
    while idx < total:
        line = lines[idx]
        if _TEST_START_RE.match(line):
            start_idx = idx
            depth = _brace_delta(line)
            end_idx = idx + 1
            while end_idx < total and (depth > 0 or (end_idx == idx + 1 and "{" not in line)):
                depth += _brace_delta(lines[end_idx])
                end_idx += 1
            block = "\n".join(lines[start_idx:end_idx])
            if end_idx - start_idx >= 3 and not _TEST_VERIFY_RE.search(block) and not suppressed_fn(line, 114):
                violations.append((path, start_idx + 1, 114))
            idx = max(idx + 1, end_idx)
        else:
            idx += 1


def _scan_frontend_fetch_guards(
    path: Path,
    lines: list[str],
    suppressed_fn: Callable[[str, int | None], bool],
    violations: list[tuple[Path, int, int]],
) -> None:
    target_exts = (
        ".js", ".jsx", ".ts", ".tsx", ".vue", ".svelte", ".html", ".htm",
        ".dart", ".swift", ".cs", ".java", ".kt",
    )
    if path.suffix.lower() not in target_exts:
        return
    guard_tokens = (
        "try {", "try{", "try\n", ".catch(", "catch (", "catch(", "catchError(",
        ".onError(", ".ok", "response.ok", "res.ok", "EnsureSuccessStatusCode", "statusCode",
    )
    total = len(lines)
    for lineno, line in enumerate(lines, 1):
        clean = _strip_line_comment(line, path.suffix)
        if not FETCH_CALL_RE.search(clean) or suppressed_fn(line, 115):
            continue
        # Scan balanced enclosing window (up to 30 lines before and 30 lines after call)
        win_start = max(0, lineno - 15)
        win_end = min(total, lineno + 25)
        window = "\n".join(lines[win_start:win_end])
        has_guard = any(tok in window for tok in guard_tokens)
        if not has_guard:
            violations.append((path, lineno, 115))


def _scan_multiline_ts_signatures(
    path: Path,
    source: str,
    lines: list[str],
    suppressed_fn: Callable[[str, int | None], bool],
    vague_vars: set[str],
    allowed_short_vars: set[str],
    allowed_extra: set[str],
    banned_extra: set[str],
    violations: list[tuple[Path, int, int]],
) -> None:
    clean_src = _strip_comments_for_usage(source)
    offsets = build_line_offsets(clean_src)
    already_11 = {ln for _, ln, code in violations if code == 11}
    already_38 = {ln for _, ln, code in violations if code == 38}
    for match in _MULTILINE_TS_FN_RE.finditer(clean_src):
        parsed = _parse_ts_sig_after_name(clean_src, match.end())
        if parsed is None:
            continue
        params_str, ret_str, sig_slice = parsed
        if "\n" not in sig_slice:
            continue
        lineno = offset_to_lineno(offsets, match.start())
        line_text = lines[lineno - 1] if lineno <= len(lines) else ""
        fname = match.group(1)
        missing_ret = (ret_str is None or not ret_str.strip()) and fname != "constructor"
        top_params = _split_top_level_params(params_str)
        untyped_param = any(":" not in param and not param.strip().startswith("...") for param in top_params)
        has_any = bool(TS_ANY_PARAM_RE.search(sig_slice) or TS_ANY_RETURN_RE.search(sig_slice))
        if (missing_ret or untyped_param or has_any) and lineno not in already_11 and not suppressed_fn(line_text, 11):
            violations.append((path, lineno, 11))
            already_11.add(lineno)
        for param in top_params:
            pname = _extract_ts_param_name(param)
            if not pname:
                continue
            if pname.lower() in banned_extra or (
                pname not in allowed_short_vars
                and pname not in allowed_extra
                and (len(pname) == 1 or pname.lower() in vague_vars)
            ):
                if lineno not in already_38 and not suppressed_fn(line_text, 38):
                    violations.append((path, lineno, 38))
                    already_38.add(lineno)


def _strip_block_comment_state(line: str, in_block_comment: bool) -> tuple[str, bool]:
    """Strip /* ... */ regions across lines while tracking multi-line comment state."""
    out: list[str] = []
    idx = 0
    n = len(line)
    in_quote = ""
    escaped = False
    while idx < n:
        if in_block_comment:
            end_pos = line.find("*/", idx)
            if end_pos == -1:
                return "".join(out), True
            in_block_comment = False
            idx = end_pos + 2
            continue
        ch = line[idx]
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
        if line.startswith("/*", idx):
            in_block_comment = True
            idx += 2
            continue
        out.append(ch)
        idx += 1
    return "".join(out), in_block_comment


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
    try_brace_stack: list[int] = []
    rust_mod_stack: list[int] = []
    seen_non_import = False
    in_block_comment = False
    allowed_extra = custom_cfg.allowed_vars if custom_cfg else set()
    banned_extra = custom_cfg.banned_vars if custom_cfg else set()
    child_proc_exec_names: set[str] = set()
    tainted_sql_vars: set[str] = set()

    for lineno, line in enumerate(lines, 1):
        clean_block, in_block_comment = _strip_block_comment_state(line, in_block_comment)
        if suppressed_fn(line, None):
            continue
        clean = _strip_line_comment(clean_block, suffix)
        stripped = clean.strip()
        if not stripped:
            continue
        code_only = _mask_string_literals(clean, suffix)

        for cp_m in _CHILD_PROC_DESTRUCT_RE.finditer(clean):
            spec_str = cp_m.group(1) or cp_m.group(2) or ""
            for item in spec_str.split(","):
                part = item.strip()
                if not part:
                    continue
                if ":" in part:
                    orig, alias = (s.strip() for s in part.split(":", 1))
                elif " as " in part:
                    orig, alias = (s.strip() for s in part.split(" as ", 1))
                else:
                    orig = alias = part
                if orig in ("exec", "execSync"):
                    child_proc_exec_names.add(alias)

        sql_var_m = _SQL_VAR_ASSIGN_RE.match(clean)
        if sql_var_m:
            rhs_sql = sql_var_m.group(2)
            if SQL_VERB_RE.search(rhs_sql) and ("${" in rhs_sql or "+" in rhs_sql or "fmt.Sprintf" in rhs_sql or "format!(" in rhs_sql):
                tainted_sql_vars.add(sql_var_m.group(1))

        if EMPTY_CATCH_RE.search(code_only) and not suppressed_fn(line, 9):
            violations.append((path, lineno, 9))
        if is_brace and EMPTY_FUNC_RE.match(code_only) and not suppressed_fn(line, 10):
            violations.append((path, lineno, 10))

        if suffix in (".ts", ".tsx"):
            _scan_ts_signature(
                path,
                lineno,
                line,
                clean,
                suppressed_fn,
                vague_vars,
                allowed_short_vars,
                allowed_extra,
                banned_extra,
                violations,
            )

        if is_brace and IMPORT_STMT_RE.match(stripped):
            if try_brace_stack and not suppressed_fn(line, 22):
                violations.append((path, lineno, 22))
            elif depth > 0 and not (suffix == ".rs" and rust_mod_stack) and not suppressed_fn(line, 13):
                violations.append((path, lineno, 13))
            elif seen_non_import and not suppressed_fn(line, 12):
                violations.append((path, lineno, 12))
        elif is_brace and depth == 0 and TOP_EXEC_START_RE.match(stripped):
            seen_non_import = True

        if suffix in (".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".php"):
            if LOOSE_NULL_RE.search(code_only) and not suppressed_fn(line, 15):
                violations.append((path, lineno, 15))
        if suffix in (".c", ".cpp", ".cc", ".cxx", ".h", ".hpp", ".hh"):
            if CPP_NULL_CMP_RE.search(code_only) and not suppressed_fn(line, 15):
                violations.append((path, lineno, 15))
        if is_brace and LEGACY_FMT_RE.search(code_only) and not suppressed_fn(line, 16):  # noqa: 8
            violations.append((path, lineno, 16))

        if not is_test and "example" not in path.name.lower() and ABS_PATH_LIT_RE.search(clean):
            if not suppressed_fn(line, 26):
                violations.append((path, lineno, 26))

        if not theme_exempt:
            if is_style:
                if ":" in clean and not stripped.startswith("--") and not _CSS_PSEUDO_LINE_RE.search(stripped) and HEX_COLOR_RE.search(clean):
                    if not suppressed_fn(line, 28):
                        violations.append((path, lineno, 28))
            elif is_brace and HEX_COLOR_RE.search(code_only):
                if not suppressed_fn(line, 28):
                    violations.append((path, lineno, 28))

        if not has_file_platform_guard and not file_platform_named and OS_API_POLYGLOT_RE.search(code_only):
            if not suppressed_fn(line, 32):
                violations.append((path, lineno, 32))

        if is_brace:
            for var_m in VAR_DECL_RE.finditer(code_only):
                var_name = var_m.group(1) or var_m.group(2)
                if not var_name:
                    continue
                if var_name.lower() in banned_extra:
                    if not suppressed_fn(line, 38):
                        violations.append((path, lineno, 38))
                elif var_name not in allowed_short_vars and var_name not in allowed_extra:
                    if len(var_name) == 1 or var_name.lower() in vague_vars:
                        if not suppressed_fn(line, 38):
                            violations.append((path, lineno, 38))

        ret_m = RETURN_EXPR_RE.search(code_only)
        if is_brace and ret_m:
            ret_expr = ret_m.group(1).replace("->", " ").replace("++", " ").replace("--", " ")
            if not re.search(r"[\"']", ret_expr) and not re.search(r"/[^/\n]+/[gimsuy]*", ret_expr):
                if len(MATH_OP_RE.findall(ret_expr)) >= 4 and not suppressed_fn(line, 39):
                    violations.append((path, lineno, 39))

        if not is_test:
            has_destructured_exec = bool(
                child_proc_exec_names and any(re.search(rf"\b{re.escape(nm)}\s*\(", code_only) for nm in child_proc_exec_names)
            )
            if (UNSAFE_EXEC_RE.search(code_only) or has_destructured_exec) and not suppressed_fn(line, 92):
                violations.append((path, lineno, 92))
            if suffix in (".sh", ".bash", ".zsh") and SHELL_UNSAFE_EVAL_RE.search(clean) and not suppressed_fn(line, 92):
                violations.append((path, lineno, 92))
            if UNSAFE_DESER_RE.search(code_only) and not suppressed_fn(line, 93):
                violations.append((path, lineno, 93))
            sql_m = SQL_CALL_RE.search(clean)
            if sql_m:
                after_call = clean[sql_m.end() :]
                is_inline_sqli = SQL_VERB_RE.search(clean) and (
                    "${" in clean
                    or re.search(r"""["'`]\s*\+|\+\s*["'`]""", clean)
                    or 'f"' in clean
                    or "fmt.Sprintf" in clean
                    or "format!(" in clean
                )
                is_var_sqli = bool(tainted_sql_vars and re.match(r"\s*([A-Za-z_]\w*)\b", after_call) and re.match(r"\s*([A-Za-z_]\w*)\b", after_call).group(1) in tainted_sql_vars)
                if (is_inline_sqli or is_var_sqli) and not suppressed_fn(line, 94):
                    violations.append((path, lineno, 94))
        elif TAUTOLOGICAL_TEST_RE.search(clean) and not suppressed_fn(line, 96):
            violations.append((path, lineno, 96))

        if HALLUCINATED_POLYGLOT_RE.search(clean) and not suppressed_fn(line, 100):
            violations.append((path, lineno, 100))

        entered_try = bool(re.search(r"\btry\s*\{", code_only))
        entered_rust_mod = suffix == ".rs" and bool(_RUST_MOD_RE.match(code_only))
        entry_depth = depth
        delta = _brace_delta(clean)
        depth = max(0, depth + delta)
        if entered_try and depth > entry_depth:
            try_brace_stack.append(entry_depth)
        if entered_rust_mod and depth > entry_depth:
            rust_mod_stack.append(entry_depth)
        while try_brace_stack and depth <= try_brace_stack[-1]:
            try_brace_stack.pop()
        while rust_mod_stack and depth <= rust_mod_stack[-1]:
            rust_mod_stack.pop()

    if is_brace:
        _scan_multiline_empty_blocks(path, source, lines, suppressed_fn, violations)
        _scan_multiline_math_breaks(path, lines, suppressed_fn, violations)
        _scan_unchained_rethrows(path, lines, suppressed_fn, violations)
        _scan_jsx_map_keys(path, source, lines, suppressed_fn, violations)
        if suffix in (".ts", ".tsx"):
            _scan_multiline_ts_signatures(
                path, source, lines, suppressed_fn, vague_vars,
                allowed_short_vars, allowed_extra, banned_extra, violations,
            )
    if is_test:
        _scan_polyglot_test_quality(path, lines, suppressed_fn, violations)
    else:
        _scan_frontend_fetch_guards(path, lines, suppressed_fn, violations)
    if is_style:
        _scan_css_duplicate_props(path, lines, suppressed_fn, violations)
    elif suffix in (".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"):
        _scan_js_duplicate_keys(path, lines, suppressed_fn, violations)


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
