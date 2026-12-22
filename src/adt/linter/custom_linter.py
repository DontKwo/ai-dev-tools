"""Custom YAML linter rule matcher, override filter, and auto-fix helpers."""

from __future__ import annotations

import ast
import fnmatch
import functools
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any, Callable

from adt.linter.rules_core import suppressed  # noqa: 12
from adt.paths import get_package_root
from adt.utils import get_user_home  # noqa: 12

_REPO_ROOT = get_package_root()

from adt.linter.custom_yaml import (
    _CONFIG_CACHE, CUSTOM_CONFIG_FILENAME, CUSTOM_EXAMPLE_FILENAME,
    BannedImportRule, CustomLinterConfig, FileGuardRule, RemoveRule, ReplaceRule, RuleOverride,
    _as_list, _candidate_config_paths, _consume_nested_list, _extract_pattern_str,
    _extract_quoted_prefix, _find_unquoted_colon, _get_bool, _merge_yaml_dict,
    _parse_inline_dict, _parse_item_head, _parse_yaml_scalar, _split_inline_kv_pairs,
    _split_outside_quotes, _strip_yaml_comment, _to_str_list, _unquote_scalar,
    load_custom_linter_config, parse_custom_yaml,
)

@functools.lru_cache(maxsize=256)
def compile_pattern_regex(
    pattern: str,
    case_sensitive: bool = False,
    word_boundary: bool = True,
    regex: bool = False,
) -> re.Pattern[str] | None:
    """Compile a custom rule pattern with optional case sensitivity and smart word boundaries."""
    if not pattern:
        return None
    flags = 0 if case_sensitive else re.IGNORECASE
    if regex:
        try:
            return re.compile(pattern, flags)
        except re.error:
            return None

    escaped = re.escape(pattern)
    if word_boundary:
        prefix = r"(?<![A-Za-z0-9])" if pattern[0].isalnum() else ""
        if len(pattern) == 2 and pattern[0].isalpha() and pattern[1] == ":":
            suffix = r"(?=[\\/])"
        elif pattern[-1].isalnum():
            suffix = r"(?![A-Za-z0-9])"
        else:
            suffix = ""
        expr = f"{prefix}{escaped}{suffix}"
    else:
        expr = escaped
    return re.compile(expr, flags)


@functools.lru_cache(maxsize=256)
def _glob_to_regex(clean_pat: str) -> re.Pattern[str]:
    parts: list[str] = ["^"]
    idx = 0
    total = len(clean_pat)
    while idx < total:
        if clean_pat.startswith("**/", idx):
            parts.append("(?:.+/)?")
            idx += 3
        elif clean_pat.startswith("**", idx):
            parts.append(".*")
            idx += 2
        elif clean_pat[idx] == "*":
            parts.append("[^/]*")
            idx += 1
        elif clean_pat[idx] == "?":
            parts.append("[^/]")
            idx += 1
        else:
            parts.append(re.escape(clean_pat[idx]))
            idx += 1
    parts.append("$")
    return re.compile("".join(parts))


def matches_glob(path: Path, pattern: str, root: Path | None = None) -> bool:
    """Check whether a file path matches a configured glob or path pattern."""
    clean_pat = pattern.replace("\\", "/").strip()
    if not clean_pat:
        return False

    if clean_pat.endswith("/"):
        clean_pat = f"{clean_pat}**"

    if root is not None:
        base_root = root.resolve()
    else:
        env_root = os.environ.get("AI_DEV_TOOLS_TARGET_ROOT", "").strip()
        base_root = Path(env_root).resolve() if env_root else _REPO_ROOT.resolve()
    resolved_path = path.resolve()
    try:
        rel_str = resolved_path.relative_to(base_root).as_posix()
    except ValueError:
        rel_str = resolved_path.as_posix()

    if "/" not in clean_pat:
        if fnmatch.fnmatch(path.name, clean_pat) or clean_pat in path.parts:
            return True
    if _glob_to_regex(clean_pat).match(rel_str):
        return True
    return fnmatch.fnmatch(rel_str, clean_pat) or PurePosixPath(rel_str).match(clean_pat)


def is_ignored_by_custom_config(path: Path, cfg: CustomLinterConfig, root: Path | None = None) -> bool:
    if path.name in (CUSTOM_CONFIG_FILENAME, CUSTOM_EXAMPLE_FILENAME):
        return True
    return any(matches_glob(path, pat, root=root) for pat in cfg.ignore_paths)


def get_skipped_codes_for_path(path: Path, cfg: CustomLinterConfig, root: Path | None = None) -> set[int]:
    skipped: set[int] = set()
    for override in cfg.rule_overrides:
        if matches_glob(path, override.glob, root=root):
            skipped.update(override.skip)
    return skipped


def filter_overridden_violations(
    violations: list[tuple[Path, int, int]],
    cfg: CustomLinterConfig,
    root: Path | None = None,
) -> list[tuple[Path, int, int]]:
    if not cfg.rule_overrides:
        return violations
    cache: dict[Path, set[int]] = {}
    filtered: list[tuple[Path, int, int]] = []
    for path, lineno, code in violations:
        if path not in cache:
            cache[path] = get_skipped_codes_for_path(path, cfg, root=root)
        if code not in cache[path]:
            filtered.append((path, lineno, code))
    return filtered


_POLYGLOT_IMPORT_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"""^\s*(?:import|export)\b.*?\bfrom\s+["']([^"']+)["']"""),
    re.compile(r"""^\s*import\s+["']([^"']+)["']"""),
    re.compile(r"""\brequire\s*\(\s*["']([^"']+)["']\s*\)"""),
    re.compile(r"""^\s*#include\s*[<"]([^>"]+)[>"]"""),
    re.compile(r"""^\s*(?:use|extern\s+crate)\s+([A-Za-z_][\w:]*)\s*[;{]"""),
    re.compile(r"""^\s*(?:import|using)\s+(?:static\s+)?([A-Za-z_][\w.]*)\s*;?"""),
    re.compile(r"""^\s*import\s+(?:[A-Za-z_]\w*\s+)?["']([^"']+)["']"""),
    re.compile(r"""^\s*@(?:import|use)\s+["']([^"']+)["']"""),
    re.compile(r"""^\s*(?:require|require_relative)\s+["']([^"']+)["']"""),
)


def _matches_banned_module(imported: str, banned_mods: list[str]) -> bool:
    clean_imp = imported.strip().replace("::", ".").replace("/", ".")
    for mod in banned_mods:
        clean_mod = mod.replace("::", ".").replace("/", ".")
        if imported == mod or imported.startswith(mod + ".") or imported.startswith(mod + "/"):
            return True
        if clean_imp == clean_mod or clean_imp.startswith(clean_mod + "."):
            return True
    return False


_MULTILINE_ES_IMPORT_RE = re.compile(
    r"""^\s*(?:import|export)\s+[\s\S]*?\bfrom\s+["']([^"']+)["']""",
    re.MULTILINE,
)
_GO_IMPORT_BLOCK_RE = re.compile(
    r"""^\s*import\s*\(([\s\S]*?)\)""",
    re.MULTILINE,
)
_GO_IMPORT_ITEM_RE = re.compile(r"""["']([^"']+)["']""")


def _strip_non_py_comments(source: str) -> str:
    """Strip /* ... */ and // comments while preserving string literals and line numbers."""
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
                idx += 2
                continue
            if ch == "\n":
                out.append("\n")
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
            idx += 2
            continue
        if source.startswith("//", idx):
            while idx < total and source[idx] != "\n":
                idx += 1
            continue
        out.append(ch)
        idx += 1
    return "".join(out)


def _scan_banned_imports(
    path: Path,
    source: str,
    lines: list[str],
    banned: list[BannedImportRule],
    suppressed_fn: Callable[[str, int | None], bool],
    violations: list[tuple[Path, int, int]],
) -> None:
    if not banned:
        return
    banned_mods = [rule.module.strip() for rule in banned if rule.module.strip()]
    if not banned_mods:
        return

    if path.suffix != ".py":
        stripped_src = _strip_non_py_comments(source)
        clean_lines = stripped_src.splitlines()
        flagged_lines: set[int] = set()
        for lineno, clean_line in enumerate(clean_lines, 1):
            orig_line = lines[lineno - 1] if lineno - 1 < len(lines) else clean_line
            if suppressed_fn(orig_line, 91):
                continue
            for pat in _POLYGLOT_IMPORT_PATTERNS:
                match = pat.search(clean_line)
                if match and _matches_banned_module(match.group(1), banned_mods):
                    violations.append((path, lineno, 91))
                    flagged_lines.add(lineno)
                    break
        for match in _MULTILINE_ES_IMPORT_RE.finditer(stripped_src):
            if "\n" not in match.group(0):
                continue
            if _matches_banned_module(match.group(1), banned_mods):
                lineno = stripped_src[: match.start()].count("\n") + 1
                orig_line = lines[lineno - 1] if lineno - 1 < len(lines) else ""
                if lineno not in flagged_lines and not suppressed_fn(orig_line, 91):
                    violations.append((path, lineno, 91))
                    flagged_lines.add(lineno)
        if path.suffix.lower() == ".go":
            for block_m in _GO_IMPORT_BLOCK_RE.finditer(stripped_src):
                block_start = block_m.start(1)
                block_body = block_m.group(1)
                for item_m in _GO_IMPORT_ITEM_RE.finditer(block_body):
                    if _matches_banned_module(item_m.group(1), banned_mods):
                        lineno = stripped_src[: block_start + item_m.start()].count("\n") + 1
                        orig_line = lines[lineno - 1] if lineno - 1 < len(lines) else ""
                        if lineno not in flagged_lines and not suppressed_fn(orig_line, 91):
                            violations.append((path, lineno, 91))
                            flagged_lines.add(lineno)
        return

    try:
        tree = ast.parse(source)
    except SyntaxError:
        return

    for node in ast.walk(tree):
        matched = False
        if isinstance(node, ast.Import):
            for alias in node.names:
                if _matches_banned_module(alias.name, banned_mods):
                    matched = True
                    break
        elif isinstance(node, ast.ImportFrom) and node.module:
            if _matches_banned_module(node.module, banned_mods):
                matched = True
            else:
                for alias in node.names:
                    sub_target = f"{node.module}.{alias.name}"
                    if _matches_banned_module(sub_target, banned_mods):
                        matched = True
                        break
        if matched:
            lineno = getattr(node, "lineno", 1)
            line_text = lines[lineno - 1] if 0 < lineno <= len(lines) else ""
            if not suppressed_fn(line_text, 91):
                violations.append((path, lineno, 91))


def _scan_file_guards(
    path: Path,
    source: str,
    lines: list[str],
    guards: list[FileGuardRule],
    suppressed_fn: Callable[[str, int | None], bool],
    violations: list[tuple[Path, int, int]],
    root: Path | None = None,
) -> None:
    if not guards:
        return
    for guard in guards:
        if not matches_glob(path, guard.glob, root=root):
            continue
        if lines and suppressed_fn(lines[0], 91):
            continue
        haystack = source if guard.case_sensitive else source.lower()
        for required in guard.must_contain:
            needle = required if guard.case_sensitive else required.lower()
            if needle not in haystack:
                violations.append((path, 1, 91))
                break
        for forbidden in guard.must_not_contain:
            needle = forbidden if guard.case_sensitive else forbidden.lower()
            for lineno, line in enumerate(lines, 1):
                line_hay = line if guard.case_sensitive else line.lower()
                if needle in line_hay and not suppressed_fn(line, 91):
                    violations.append((path, lineno, 91))


def scan_custom_rules_for_file(
    path: Path,
    source: str,
    lines: list[str],
    cfg: CustomLinterConfig,
    suppressed_fn: Callable[[str, int | None], bool],
    root: Path | None = None,
) -> list[tuple[Path, int, int]]:
    """Run all custom YAML rules against a single file and return Rule 91 violations."""
    violations: list[tuple[Path, int, int]] = []
    if path.name in (CUSTOM_CONFIG_FILENAME, CUSTOM_EXAMPLE_FILENAME):
        return violations

    is_test = "tests" in path.parts or path.name.startswith("test_")
    compiled_patterns: list[re.Pattern[str]] = []

    for rule in cfg.remove:
        if not rule.include_tests and is_test:
            continue
        compiled = compile_pattern_regex(rule.pattern, rule.case_sensitive, rule.word_boundary, rule.regex)
        if compiled is not None:
            compiled_patterns.append(compiled)

    for rule in cfg.replace:
        if not rule.include_tests and is_test:
            continue
        compiled = compile_pattern_regex(rule.pattern, rule.case_sensitive, rule.word_boundary, rule.regex)
        if compiled is not None:
            compiled_patterns.append(compiled)

    if compiled_patterns:
        for lineno, line in enumerate(lines, 1):
            if suppressed_fn(line, 91):
                continue
            if any(pat.search(line) for pat in compiled_patterns):
                violations.append((path, lineno, 91))

    _scan_banned_imports(path, source, lines, cfg.banned_imports, suppressed_fn, violations)
    _scan_file_guards(path, source, lines, cfg.file_guards, suppressed_fn, violations, root=root)
    return filter_overridden_violations(violations, cfg, root=root)


def apply_custom_replacements(line: str, path: Path, cfg: CustomLinterConfig) -> tuple[str, list[str]]:
    """Apply deterministic custom replace rules marked auto_fix=True to one line."""
    if suppressed(line, 91, suffix=path.suffix.lower()):
        return line, []
    changes: list[str] = []
    new_line = line
    is_test = "tests" in path.parts or path.name.startswith("test_")

    for rule in cfg.replace:
        if not rule.auto_fix:
            continue
        if not rule.include_tests and is_test:
            continue
        compiled = compile_pattern_regex(rule.pattern, rule.case_sensitive, rule.word_boundary, rule.regex)
        if compiled is None:
            continue
        if rule.regex:
            try:
                updated, count = compiled.subn(rule.replacement, new_line)
            except re.error:
                continue
        else:
            updated, count = compiled.subn(lambda _match, repl=rule.replacement: repl, new_line)
        if count > 0:
            new_line = updated
            changes.append(f"Rule 91 (replaced '{rule.pattern}' -> '{rule.replacement}')")

    return new_line, changes
