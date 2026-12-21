"""Shared suppression parsing and comment exemption helpers for ai-linter."""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
import re
from pathlib import Path

NOQA_RE = re.compile(
    r"#\s*noqa(?::([^#\r\n]*))?|"
    r"//\s*noqa(?::([^\r\n]*))?|"
    r"/\*\s*noqa(?::([^*]*))?\s*\*/|"
    r"<!--\s*noqa(?::([^>]*))?\s*-->|"
    r"--\s+noqa(?::([^\r\n]*))?",
    re.IGNORECASE,
)

_LEADING_NOQA_CODES_RE = re.compile(r"^\s*(\d+(?:\s*,\s*\d+)*)")
_MARKUP_OR_DOC_SUFFIXES = {
    ".html", ".htm", ".jsx", ".tsx", ".vue", ".svelte", ".astro", ".mdx",
    ".razor", ".cshtml", ".xml", ".xaml", ".axaml", ".svg", ".md", ".rst", ".txt",
}
_HASH_COMMENT_SUFFIXES = {
    ".py", ".pyi", ".sh", ".bash", ".zsh", ".fish", ".rb", ".r", ".jl",
    ".kv", ".ps1", ".psm1", ".yaml", ".yml", ".toml",
}
_DASH_COMMENT_SUFFIXES = {".sql", ".lua", ".hs"}
_SLASH_COMMENT_SUFFIXES = {
    ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".vue", ".svelte", ".astro", ".mdx",
    ".c", ".cpp", ".cc", ".cxx", ".h", ".hpp", ".hh", ".rs", ".go", ".java",
    ".kt", ".kts", ".cs", ".swift", ".dart", ".php", ".zig", ".scala", ".groovy",
    ".css", ".scss", ".sass", ".less", ".pcss", ".tcss", ".m", ".mm", ".cu", ".cuh",
    ".qml", ".slint", ".razor", ".cshtml",
}

_FILE_LINES_CACHE: dict[tuple[str, int, int], list[str]] = {}


def _is_dash_comment_at(line: str, idx: int, suffix: str) -> bool:
    if not line.startswith("--", idx):
        return False
    if suffix and suffix not in _DASH_COMMENT_SUFFIXES:
        return False
    prev_ok = idx == 0 or line[idx - 1].isspace()
    after_idx = idx + 2
    next_ok = after_idx < len(line) and line[after_idx].isspace()
    return prev_ok and next_ok


def _is_rust_char_literal(line: str, idx: int) -> bool:
    n = len(line)
    if idx + 2 < n and line[idx + 1] != "\\" and line[idx + 2] == "'":
        return True
    if idx + 3 < n and line[idx + 1] == "\\" and line[idx + 3] == "'":
        return True
    return False


def _extract_comment_tail(line: str, suffix: str = "") -> str:
    """Return substring starting at the first unquoted comment marker, or empty string."""
    suf = suffix.lower()
    skip_single_quote = suf in _MARKUP_OR_DOC_SUFFIXES
    is_rust = suf == ".rs"
    allow_hash = (not suf) or (suf in _HASH_COMMENT_SUFFIXES)
    allow_slash = (not suf) or (suf in _SLASH_COMMENT_SUFFIXES)
    allow_html = (not suf) or (suf in _MARKUP_OR_DOC_SUFFIXES)

    in_quote = ""
    escaped = False
    n = len(line)
    idx = 0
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
        if ch in ('"', "`") or (ch == "'" and not skip_single_quote and (not is_rust or _is_rust_char_literal(line, idx))):
            in_quote = ch
            idx += 1
            continue
        if allow_hash and ch == "#":
            return line[idx:]
        if allow_slash and (line.startswith("//", idx) or line.startswith("/*", idx)):
            return line[idx:]
        if allow_html and line.startswith("<!--", idx):
            return line[idx:]
        if _is_dash_comment_at(line, idx, suf):
            return line[idx:]
        idx += 1
    return ""


def noqa_codes(line: str, suffix: str = "") -> set[int] | str | None:
    """Parse inline noqa directives outside string literals and return 'ALL', specific codes, or None."""
    comment_tail = _extract_comment_tail(line, suffix=suffix)
    if not comment_tail:
        return None
    match = NOQA_RE.search(comment_tail)
    if not match:
        return None
    codes_str = next((grp for grp in match.groups() if grp is not None), None)
    if codes_str is None:
        trailing = comment_tail[match.end() :].strip()
        if not trailing or trailing.startswith((":", "#", "*/", "-->", "--")):
            return "ALL"
        return set()
    lead_match = _LEADING_NOQA_CODES_RE.match(codes_str)
    if not lead_match:
        return set()
    return {int(code_num) for code_num in re.findall(r"\d+", lead_match.group(1))}


def suppressed(line: str, code: int | None, suffix: str = "") -> bool:
    """Return True if a line suppresses all rules or the given rule code."""
    codes = noqa_codes(line, suffix=suffix)
    if codes is None:
        return False
    return codes == "ALL" or (code is not None and code in codes)


def _read_cached_lines(fpath: Path) -> list[str]:
    try:
        st = fpath.stat()
    except OSError:
        return []
    key = (str(fpath), st.st_mtime_ns, st.st_size)
    cached = _FILE_LINES_CACHE.get(key)
    if cached is not None:
        return cached
    try:
        lines = fpath.read_text(encoding="utf-8", errors="ignore").splitlines()
    except OSError:
        return []
    if len(_FILE_LINES_CACHE) >= 2048:
        _FILE_LINES_CACHE.clear()
    _FILE_LINES_CACHE[key] = lines
    return lines


def check_noqa_in_file(fpath: Path, lineno: int, code: int) -> bool:
    """Check whether line 1 or the target line in a file suppresses the given code."""
    lines = _read_cached_lines(fpath)
    if not lines:
        return False
    suf = fpath.suffix.lower()
    if suppressed(lines[0], code, suffix=suf):
        return True
    if 0 < lineno <= len(lines):
        return suppressed(lines[lineno - 1], code, suffix=suf)
    return False


@dataclass(frozen=True)
class MarkupOpenTag:
    """Parsed HTML/JSX/Vue/Svelte opening tag."""

    tag: str
    attrs: str
    raw: str
    start: int
    end: int
    line: int


def build_line_offsets(source: str) -> list[int]:
    """Return sorted 0-based character offsets for the start of each line."""
    offsets = [0]
    idx = source.find("\n")
    while idx != -1:
        offsets.append(idx + 1)
        idx = source.find("\n", idx + 1)
    return offsets


def offset_to_lineno(offsets: list[int], pos: int) -> int:
    """Convert a 0-based character offset to a 1-based line number in O(log L)."""
    return bisect_right(offsets, pos)


def _find_nested_tag_offset(source: str, start: int, end: int) -> int:
    in_quote = ""
    escaped = False
    pos = start
    while pos < end:
        ch = source[pos]
        if in_quote:
            if escaped:
                escaped = False
            elif ch == "\\" and in_quote != "`":
                escaped = True
            elif ch == in_quote:
                in_quote = ""
            pos += 1
            continue
        if ch in ('"', "'", "`"):
            in_quote = ch
            pos += 1
            continue
        if ch == "<" and pos + 1 < end and source[pos + 1].isalpha():
            return pos
        pos += 1
    return -1


def iter_markup_open_tags(source: str) -> list[MarkupOpenTag]:
    """Scan HTML/JSX/Vue/Svelte opening tags in linear time without ReDoS or arrow truncation."""
    tags: list[MarkupOpenTag] = []
    offsets = build_line_offsets(source)
    n = len(source)
    idx = 0
    while idx < n:
        if source.startswith("<!--", idx):
            end_c = source.find("-->", idx + 4)
            idx = n if end_c == -1 else end_c + 3
            continue
        if source.startswith("{/*", idx):
            end_c = source.find("*/}", idx + 3)
            idx = n if end_c == -1 else end_c + 3
            continue
        if source[idx] != "<":
            next_lt = source.find("<", idx + 1)
            idx = n if next_lt == -1 else next_lt
            continue
        if idx + 1 >= n or not (source[idx + 1].isalpha()):
            idx += 1
            continue
        name_end = idx + 2
        while name_end < n and (source[name_end].isalnum() or source[name_end] in ("_", "-", ".")):
            name_end += 1
        if name_end >= n or not (source[name_end].isspace() or source[name_end] in (">", "/")):
            idx = name_end
            continue
        tag_name = source[idx + 1 : name_end]
        scan = name_end
        brace_depth = 0
        in_quote = ""
        escaped = False
        aborted = False
        closed_at = -1
        while scan < n:
            ch = source[scan]
            if in_quote:
                if escaped:
                    escaped = False
                elif ch == "\\" and in_quote != "`":
                    escaped = True
                elif ch == in_quote:
                    in_quote = ""
                scan += 1
                continue
            if ch in ('"', "'", "`"):
                in_quote = ch
                scan += 1
                continue
            if ch == "{":
                brace_depth += 1
                scan += 1
                continue
            if ch == "}":
                if brace_depth > 0:
                    brace_depth -= 1
                scan += 1
                continue
            if brace_depth == 0:
                if ch == ">":
                    closed_at = scan
                    break
                if ch == "<" and scan + 1 < n and (source[scan + 1].isalpha() or source[scan + 1] in ("/", "!")):
                    aborted = True
                    break
            scan += 1
        if closed_at != -1:
            attrs = source[name_end:closed_at]
            raw = source[idx : closed_at + 1]
            tags.append(
                MarkupOpenTag(
                    tag=tag_name,
                    attrs=attrs,
                    raw=raw,
                    start=idx,
                    end=closed_at + 1,
                    line=offset_to_lineno(offsets, idx),
                )
            )
            nested_pos = _find_nested_tag_offset(source, name_end, closed_at)
            idx = nested_pos if nested_pos != -1 else closed_at + 1
        elif aborted:
            idx = scan
        else:
            break
    return tags
