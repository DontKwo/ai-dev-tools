"""Single-file line, Markdown, comment-block, and adapter dispatch scanner."""

import ast
from multiprocessing import Pool
import os
from pathlib import Path
import re
import sys

from adt.linter.custom_linter import (  # noqa: 12
    CustomLinterConfig,
    filter_overridden_violations,
    load_custom_linter_config,
    scan_custom_rules_for_file,
)
from adt.linter.cache import (  # noqa: 12
    audit_suppressions,
    calc_report_path,
    collect_files,
    collect_git_diff_files,
    detect_repo_hygiene_issues,
    get_custom_cfg_hash,
    get_file_hash,
    get_linter_hash,
    is_git_repository,
    is_scannable_file,
    load_cache as _load_cache_impl,
    resolve_cache_path as _resolve_cache_path_impl,
    run_standard_linter,
    save_cache as _save_cache_impl,
)
from adt.linter.catalog import (  # noqa: 12
    _AI_PHRASES_RE,
    _COMPAT_RE,
    _CONVERSATIONAL_RE,
    _DEFAULT_CACHE_PATH,
    _REASONING_RE,
    _TYPO_RE,
    _VAGUE_ATTR_RE,
    AI_BANNER_RE,
    AI_METADATA_RE,
    AI_PHRASES,
    AI_PLACEHOLDER_RE,
    AI_STUB_RE,
    ALLOWED_SHORT_VARS,
    BOLD_LEAD_BULLET_RE,
    BUTTON_MISSING_TYPE_RE,
    CALC_NAME_KEYWORDS,
    COMPAT_PHRASES,
    CONVERSATIONAL_AI_PHRASES,
    CSS_COLOR_VALUE_RE,
    DEBUG_PATTERNS,
    DIALOG_BASE_NAMES,
    EMOJI_RE,
    EXCLUDED_DIRS,
    FORCED_TRIAD_RE,
    HALLUCINATED_IMPORTS,
    HARDCODED_PATH_RE,
    HEADING_RE,
    HEX_COLOR_RE,
    IMG_MISSING_ALT_RE,
    LEGEND,
    LEVEL_RULES,
    LONG_OK_RE,
    NEGATIVE_PARALLELISM_RE,
    OS_SPECIFIC_RE,
    PLATFORM_NAME_KEYWORDS,
    REASONING_COMMENT_PHRASES,
    REPORT_PATH,
    SECRET_PATTERNS,
    SPINBOX_EXEMPT_FILES,
    SPINBOX_MAX_DECIMALS,
    STAGED_OPENER_RE,
    SUPPORTED_EXTENSIONS,
    TODO_RE,
    TOOLTIP_TARGET_CLASSES,
    TYPO_PATTERNS,
    UNICODE_BAD,
    VAGUE_ATTRIBUTION,
    VAGUE_VAR_NAMES,
    _compile_phrase_union,
    _is_comment_or_doc_line,
)
from adt.linter.python_ast import (  # noqa: 12
    _assign_target_name,
    _base_name,
    _call_target_name,
    _check_ast_assert,
    _check_ast_assign,
    _check_ast_binop,
    _check_ast_call,
    _check_ast_class_def,
    _check_ast_compare,
    _check_ast_comprehension,
    _check_ast_constant,
    _check_ast_dict,
    _check_ast_except_handler,
    _check_ast_function_def,
    _check_ast_import_from,
    _check_ast_name,
    _check_ast_return,
    _check_ast_try,
    _check_noqa_in_file,
    _check_python_test_assertions,
    _function_is_platform_scoped,
    _has_abstractmethod_decorator,
    _has_noqa,
    _is_docstring_or_dunder,
    _is_docstring_stmt,
    _is_dynamic_sql_expr,
    _is_import_preamble,
    _is_mutable_default_node,
    _is_platform_if_guard,
    _is_string_literal,
    _is_stub_stmt,
    _is_type_checking_test,
    _module_dotted_path,
    _resolve_call_name,
    _resolve_relative_import_base,
    _type_checking_guarded_ids,
    _walk_without_nested_defs,
    detect_duplicate_code,
    detect_module_graph_issues,
    detect_unused_code,
    extract_function_bodies,
    scan_dialog_label_selectability,
    scan_missing_tooltips,
    scan_os_specific_code,
    scan_python_ast,
    scan_silent_fallback_passthrough,
)
from adt.linter.rules_core import (  # noqa: 12
    NOQA_RE,
    check_noqa_in_file,
    iter_markup_open_tags,
    noqa_codes,
    suppressed,
)
from adt.linter.polyglot_rules import (  # noqa: 12
    DOC_EXTENSIONS,
    detect_polyglot_module_graph_issues,
    detect_polyglot_unused_imports,
    extract_brace_function_bodies,
    scan_polyglot_file,
)
from adt.linter.prompt_patterns import detect_ci_and_platform_drift, scan_prompt_pattern_file  # noqa: 12
from adt.linter.repo_standards_rules import detect_repo_standard_issues  # noqa: 12
from adt.tools_config import load_tools_config  # noqa: 12
from adt.linter.ui_adapters import get_all_adapters  # noqa: 12
from adt.linter.ui_config import load_ui_config  # noqa: 12
from adt.linter.ui_craft_rules import scan_ui_craft_file  # noqa: 12
from adt.linter.ui_engine import _adapters_for_file, _resolve_adapters, build_manifest, evaluate_evidence_rules, evaluate_static_rules  # noqa: 12
from adt.linter.ui_evidence import load_ui_evidence  # noqa: 12

CACHE_PATH = _DEFAULT_CACHE_PATH
_ALL_ADAPTERS = tuple(get_all_adapters())
_SELF_HOST_PATTERN_FILES = {
    "ai_linter.py",
    "linter_catalog.py",
    "polyglot_rules.py",
    "linter_rules_core.py",
    "ui_craft_rules.py",
    "linter_prompt_patterns.py",
    "engine.py",
    "text_scanner.py",
    "catalog.py",
    "rules_core.py",
    "prompt_patterns.py",
}
_ADAPTER_SKIP_FILES = {
    "ai_linter.py",
    "linter_catalog.py",
    "linter_python_ast.py",
    "linter_cache.py",
    "polyglot_rules.py",
    "repo_standards_rules.py",
    "ui_craft_rules.py",
    "linter_prompt_patterns.py",
    "engine.py",
    "text_scanner.py",
    "catalog.py",
    "python_ast.py",
    "python_graph.py",
    "cache.py",
    "repo_standards_rules.py",
    "prompt_patterns.py",
}
_SITE_METHODS = (
    "tooltip_literal_sites",
    "color_literal_sites",
    "wheel_hazards",
    "selectable_text_hazards",
    "precision_hazards",
    "missing_tooltip_sites",
    "layout_hazards",
    "design_token_sites",
    "keyboard_operability_sites",
    "raw_unicode_escape_sites",
    "unguarded_mutation_sites",
    "unbounded_collection_sites",
    "unreset_control_sites",
    "micro_typography_sites",
    "svg_chart_sites",
    "ambiguous_unit_sites",
)




def scan_text_line(path: Path, lineno: int, line: str, violations: list[tuple[Path, int, int]]) -> None:
    suf = path.suffix.lower()
    if suppressed(line, None, suffix=suf):
        return

    if path.name in _SELF_HOST_PATTERN_FILES and lineno <= 600:
        return

    if path.name == "spell_checker.py" and lineno <= 80:
        return

    if "tests" in path.parts or path.name.startswith("test_"):
        return

    scan_line = re.sub(r"`[^`]*`", "", line) if suf == ".md" else line

    for ch, code in UNICODE_BAD.items():
        if ch in scan_line and not suppressed(line, code, suffix=suf):
            violations.append((path, lineno, code))
    if EMOJI_RE.search(scan_line) and not suppressed(line, 3, suffix=suf):
        violations.append((path, lineno, 3))
    is_prose = _is_comment_or_doc_line(suf, line)
    if is_prose:
        if _AI_PHRASES_RE.search(scan_line) and not suppressed(line, 4, suffix=suf):
            violations.append((path, lineno, 4))
        if NEGATIVE_PARALLELISM_RE.search(scan_line) and not suppressed(line, 5, suffix=suf):
            violations.append((path, lineno, 5))
        if _VAGUE_ATTR_RE.search(scan_line) and not suppressed(line, 6, suffix=suf):
            violations.append((path, lineno, 6))
        if _REASONING_RE.search(scan_line) and not suppressed(line, 7, suffix=suf):
            violations.append((path, lineno, 7))
        if _COMPAT_RE.search(scan_line) and not suppressed(line, 8, suffix=suf):
            violations.append((path, lineno, 8))
        if _CONVERSATIONAL_RE.search(scan_line) and not suppressed(line, 37, suffix=suf):
            violations.append((path, lineno, 37))
        if (STAGED_OPENER_RE.search(scan_line) or FORCED_TRIAD_RE.search(scan_line)) and not suppressed(line, 113, suffix=suf):
            violations.append((path, lineno, 113))
    if AI_METADATA_RE.search(scan_line) and not suppressed(line, 36, suffix=suf):
        violations.append((path, lineno, 36))
    if TODO_RE.search(line) and not suppressed(line, 24, suffix=suf):
        violations.append((path, lineno, 24))
    if _TYPO_RE.search(scan_line) and not suppressed(line, 39, suffix=suf):
        violations.append((path, lineno, 39))

    if suf not in (".md", ".txt", ".rst"):
        if AI_BANNER_RE.search(line) and not suppressed(line, 41, suffix=suf):
            violations.append((path, lineno, 41))

    if suf not in (".py", ".md", ".txt", ".rst") and not is_prose:
        for pattern in DEBUG_PATTERNS:
            if pattern.search(line) and not suppressed(line, 25, suffix=suf):
                violations.append((path, lineno, 25))
                break

    if suf not in (".md", ".txt", ".rst") and "example" not in path.name.lower():
        for pattern in SECRET_PATTERNS:
            if pattern.search(line) and not suppressed(line, 95, suffix=suf):
                violations.append((path, lineno, 95))
                break

    if "example" not in path.name.lower() and suf not in (".md", ".txt", ".rst"):
        if AI_PLACEHOLDER_RE.search(line) and not suppressed(line, 97, suffix=suf):
            violations.append((path, lineno, 97))

    if suf not in (".md", ".txt", ".rst") and "tests" not in path.parts and not path.name.startswith("test_"):
        if AI_STUB_RE.search(line) and not suppressed(line, 99, suffix=suf):
            violations.append((path, lineno, 99))


def scan_markdown_headings(path: Path, lines: list[str], violations: list[tuple[Path, int, int]]) -> None:
    suf = path.suffix.lower()
    first_line = lines[0] if lines else ""
    skip_19 = suppressed(first_line, 19, suffix=suf)
    skip_113 = suppressed(first_line, 113, suffix=suf)
    bold_or_title_count = 0
    bold_bullet_run = 0
    prev_level = 0
    in_code_block = False

    for i, line in enumerate(lines, 1):
        stripped = line.strip()
        if stripped.startswith("```"):
            in_code_block = not in_code_block
            bold_bullet_run = 0
            continue
        if in_code_block:
            continue

        if not skip_113 and BOLD_LEAD_BULLET_RE.match(line):
            bold_bullet_run += 1
            if bold_bullet_run == 5 and not suppressed(line, 113, suffix=suf):
                violations.append((path, i, 113))
        else:
            bold_bullet_run = 0

        m = HEADING_RE.match(stripped)
        if m and not skip_19:
            text = m.group(1)
            level = len(line) - len(line.lstrip("#"))
            if prev_level > 0 and level > prev_level + 1:
                if not suppressed(line, 19, suffix=suf):
                    violations.append((path, i, 19))
            prev_level = level

            words = text.replace("*", "").split()
            if "**" in text or ("#" in text):
                bold_or_title_count += 1
            elif len(words) >= 4 and sum(1 for w in words if w[:1].isupper()) / len(words) > 0.8:
                bold_or_title_count += 1

    if bold_or_title_count >= 5 and not skip_19:
        violations.append((path, 0, 19))


def scan_web_a11y_multiline(path: Path, source: str, lines: list[str], violations: list[tuple[Path, int, int]]) -> None:
    suf = path.suffix.lower()
    if suf not in (".jsx", ".tsx", ".html", ".htm", ".vue", ".svelte", ".astro", ".razor", ".cshtml"):
        return
    already_98 = {ln for _, ln, code in violations if code == 98}
    for tag in iter_markup_open_tags(source):
        tag_low = tag.tag.lower()
        if tag_low == "img":
            if not re.search(r"\balt\s*=", tag.attrs, re.IGNORECASE):
                line_txt = lines[tag.line - 1] if tag.line - 1 < len(lines) else ""
                if tag.line not in already_98 and not suppressed(line_txt, 98, suffix=suf):
                    violations.append((path, tag.line, 98))
                    already_98.add(tag.line)
        elif tag_low == "button":
            if not re.search(r"\btype\s*=", tag.attrs, re.IGNORECASE):
                line_txt = lines[tag.line - 1] if tag.line - 1 < len(lines) else ""
                if tag.line not in already_98 and not suppressed(line_txt, 98, suffix=suf):
                    violations.append((path, tag.line, 98))
                    already_98.add(tag.line)


def scan_comment_blocks(path: Path, lines: list[str], violations: list[tuple[Path, int, int]]) -> None:
    i = 0
    n = len(lines)
    suffix = path.suffix.lower()
    if suffix in (".py", ".pyi", ".sh", ".bash", ".zsh", ".fish", ".rb", ".r", ".jl", ".kv", ".ps1", ".psm1", ".yaml", ".yml", ".toml"):
        line_prefixes: tuple[str, ...] = ("#",)
    elif suffix in (".sql", ".lua", ".hs"):
        line_prefixes = ("--",)
    elif suffix in (".html", ".htm", ".xml", ".xaml", ".axaml", ".svg"):
        line_prefixes = ()
    else:
        line_prefixes = ("//",)

    while i < n:
        line = lines[i]
        stripped = line.strip()
        prev_has_long_ok = i > 0 and LONG_OK_RE.search(lines[i - 1]) is not None
        if stripped.startswith("/*") or stripped.startswith("<!--"):
            is_doc_block = stripped.startswith("/**") or stripped.startswith("/*!")
            end_tok = "*/" if stripped.startswith("/*") else "-->"
            block_start = i
            skip = prev_has_long_ok or LONG_OK_RE.search(line) is not None
            j = i
            while j < n:
                if LONG_OK_RE.search(lines[j]):
                    skip = True
                if end_tok in lines[j] and (j > i or lines[j].find(end_tok) > lines[j].find(stripped[:2])):
                    j += 1
                    break
                j += 1
            block_len = j - block_start
            if is_doc_block:
                if block_len > 6 and not suppressed(lines[block_start], 18):
                    violations.append((path, block_start + 1, 18))
            elif block_len > 2 and not skip and not suppressed(lines[block_start], 17):
                violations.append((path, block_start + 1, 17))
            i = j
            continue

        is_comment = bool(line_prefixes) and any(stripped.startswith(p) for p in line_prefixes) and not stripped.startswith("#!")
        if is_comment:
            block_start = i
            skip = prev_has_long_ok or LONG_OK_RE.search(line) is not None
            j = i
            while j < n and any(lines[j].strip().startswith(p) for p in line_prefixes):
                if LONG_OK_RE.search(lines[j]):
                    skip = True
                j += 1
            block_len = j - block_start
            if block_len > 2 and not skip and not suppressed(lines[block_start], 17):
                violations.append((path, block_start + 1, 17))
            i = j
        else:
            i += 1


def scan_single_file(path_str: str) -> tuple[str, list[tuple[str, int, int]], dict[str, tuple[str, int, str]]]:
    path = Path(path_str)
    violations: list[tuple[Path, int, int]] = []
    funcs: dict = {}

    try:
        source = path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return path_str, [], funcs

    lines = source.splitlines()
    custom_cfg = load_custom_linter_config(file_path=path)

    for i, line in enumerate(lines, 1):
        scan_text_line(path, i, line, violations)

    scan_silent_fallback_passthrough(path, lines, violations)
    violations.extend(scan_custom_rules_for_file(path, source, lines, custom_cfg, suppressed))

    if path.suffix == ".py":
        try:
            parsed_tree: ast.AST | None = ast.parse(source)
        except SyntaxError:
            parsed_tree = None
        scan_comment_blocks(path, lines, violations)
        scan_python_ast(path, source, lines, violations, custom_cfg=custom_cfg, tree=parsed_tree)
        scan_os_specific_code(path, source, lines, violations, tree=parsed_tree)
        scan_dialog_label_selectability(path, source, lines, violations, tree=parsed_tree)
        scan_missing_tooltips(path, source, lines, violations, tree=parsed_tree)
        funcs = extract_function_bodies(source, tree=parsed_tree)
    elif path.suffix in DOC_EXTENSIONS:
        scan_markdown_headings(path, lines, violations)
        scan_prompt_pattern_file(path, source, lines, lambda ln, cd: suppressed(ln, cd, suffix=path.suffix.lower()), violations)
    else:
        scan_comment_blocks(path, lines, violations)
        scan_web_a11y_multiline(path, source, lines, violations)
        scan_polyglot_file(
            path,
            source,
            lines,
            violations,
            suppressed,
            VAGUE_VAR_NAMES,
            ALLOWED_SHORT_VARS,
            custom_cfg=custom_cfg,
        )
        scan_ui_craft_file(path, source, lines, violations, lambda ln, cd: suppressed(ln, cd, suffix=path.suffix.lower()))
        funcs = extract_brace_function_bodies(path, source)

    if path.suffix not in DOC_EXTENSIONS:
        scan_prompt_pattern_file(path, source, lines, lambda ln, cd: suppressed(ln, cd, suffix=path.suffix.lower()), violations)

    seen_sites: set[tuple[str, int, int]] = set()
    matching_adapters = (
        []
        if ("ui_adapters" in path.parts or path.name in _ADAPTER_SKIP_FILES)
        else _adapters_for_file(path, source, _ALL_ADAPTERS)
    )
    for ad in matching_adapters:
        for method_name in _SITE_METHODS:
            fn = getattr(ad, method_name, None)
            if fn is None:
                continue
            for site in fn(path, source):
                key = (str(site.file), site.line, site.code)
                if key in seen_sites:
                    continue
                seen_sites.add(key)
                line_text = lines[site.line - 1] if site.line - 1 < len(lines) else ""
                if not suppressed(line_text, site.code, suffix=path.suffix.lower()):
                    violations.append((site.file, site.line, site.code))

    serializable_violations = [(str(v[0]), v[1], v[2]) for v in violations]
    return path_str, serializable_violations, funcs


def scan_file(path: Path, violations: list[tuple[Path, int, int]]) -> None:
    _, file_violations, _ = scan_single_file(str(path))
    for v in file_violations:
        violations.append((Path(v[0]), v[1], v[2]))

