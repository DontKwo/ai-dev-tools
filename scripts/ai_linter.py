"""Universal multi-language and multi-framework AI code, UI, and documentation linter.
Includes git diff-scoped linting, incremental caching, parallel processing, and 300+ AI guards.
"""

import ast
from multiprocessing import Pool
import os
from pathlib import Path
import re
import sys

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from scripts.custom_linter import (  # noqa: 12
    CustomLinterConfig,
    filter_overridden_violations,
    load_custom_linter_config,
    scan_custom_rules_for_file,
)
from scripts.linter_cache import (  # noqa: 12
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
from scripts.linter_catalog import (  # noqa: 12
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
from scripts.linter_python_ast import (  # noqa: 12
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
from scripts.linter_rules_core import (  # noqa: 12
    NOQA_RE,
    check_noqa_in_file,
    iter_markup_open_tags,
    noqa_codes,
    suppressed,
)
from scripts.polyglot_rules import (  # noqa: 12
    DOC_EXTENSIONS,
    detect_polyglot_module_graph_issues,
    detect_polyglot_unused_imports,
    extract_brace_function_bodies,
    scan_polyglot_file,
)
from scripts.linter_prompt_patterns import detect_ci_and_platform_drift, scan_prompt_pattern_file  # noqa: 12
from scripts.repo_standards_rules import detect_repo_standard_issues  # noqa: 12
from scripts.tools_config import load_tools_config  # noqa: 12
from scripts.ui_adapters import get_all_adapters  # noqa: 12
from scripts.ui_config import load_ui_config  # noqa: 12
from scripts.ui_craft_rules import scan_ui_craft_file  # noqa: 12
from scripts.ui_engine import _adapters_for_file, _resolve_adapters, build_manifest, evaluate_evidence_rules, evaluate_static_rules  # noqa: 12
from scripts.ui_evidence import load_ui_evidence  # noqa: 12

CACHE_PATH = _DEFAULT_CACHE_PATH
_ALL_ADAPTERS = tuple(get_all_adapters())
_SELF_HOST_PATTERN_FILES = {
    "ai_linter.py",
    "linter_catalog.py",
    "polyglot_rules.py",
    "linter_rules_core.py",
    "ui_craft_rules.py",
    "linter_prompt_patterns.py",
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


def resolve_cache_path(root: Path | None = None) -> Path:
    return _resolve_cache_path_impl(root, cache_override=CACHE_PATH)


def load_cache(cache_path: Path | None = None, linter_hash: str | None = None) -> dict:
    return _load_cache_impl(cache_path or CACHE_PATH, linter_hash=linter_hash)


def save_cache(cache: dict, cache_path: Path | None = None, linter_hash: str | None = None) -> None:
    _save_cache_impl(cache, cache_path or CACHE_PATH, linter_hash=linter_hash)


def print_linter_usage() -> None:
    print("Usage: ailint / ai-linter [target] [options...]\n")
    print("155-rule universal multi-language and multi-framework AI linter.\n")
    print("Options:")
    print("  --level LEVEL        Verification level: standard, strict (default), full")
    print("  --diff               Lint only modified and untracked git files (default in git repos)")
    print("  --staged             Lint only git staged files")
    print("  --full, --all        Lint all scannable files in target directory")
    print("  --skip CODES         Comma-separated rule codes to skip (e.g. 38,40)")
    print("  --only CODES         Comma-separated rule codes to enforce only")
    print("  --noqa               Audit and print existing noqa suppressions")
    print("  --no-cache           Bypass incremental caching")
    print("  --no-parallel        Disable parallel worker pool")
    print("  --no-ruff            Disable external ruff linter integration")
    print("  --report PATH        Custom output path for lint report text file")
    print("  --ui-evidence PATH   Custom path to ui_evidence.json")
    print("  -h, --help           Show this help message and exit")


def parse_cli_args(raw_args: list[str]) -> tuple[str, str, set[int], set[int], dict]:
    if any(arg in ("-h", "--help", "help") for arg in raw_args):
        print_linter_usage()
        sys.exit(0)

    target = "."
    cli_level: str | None = None
    cli_skip: set[int] | None = None
    cli_only: set[int] | None = None
    cli_evidence: Path | None = None

    flags = {
        "noqa": False,
        "diff": False,
        "staged": False,
        "full": False,
        "no_cache": False,
        "no_parallel": False,
        "no_ruff": False,
        "report": None,
        "ui_evidence": None,
    }

    i = 0
    target_set = False
    while i < len(raw_args):
        arg = raw_args[i]
        if arg == "--level" and i + 1 < len(raw_args):
            cli_level = raw_args[i + 1].lower()
            i += 2
        elif arg.startswith("--level="):
            cli_level = arg.split("=", 1)[1].lower()
            i += 1
        elif arg == "--skip" and i + 1 < len(raw_args):
            cli_skip = {int(code_str.strip()) for code_str in raw_args[i + 1].split(",") if code_str.strip().isdigit()}
            i += 2
        elif arg.startswith("--skip="):
            cli_skip = {int(code_str.strip()) for code_str in arg.split("=", 1)[1].split(",") if code_str.strip().isdigit()}
            i += 1
        elif arg == "--only" and i + 1 < len(raw_args):
            cli_only = {int(code_str.strip()) for code_str in raw_args[i + 1].split(",") if code_str.strip().isdigit()}
            i += 2
        elif arg.startswith("--only="):
            cli_only = {int(code_str.strip()) for code_str in arg.split("=", 1)[1].split(",") if code_str.strip().isdigit()}
            i += 1
        elif arg == "--noqa":
            flags["noqa"] = True
            i += 1
        elif arg == "--diff":
            flags["diff"] = True
            i += 1
        elif arg == "--staged":
            flags["staged"] = True
            i += 1
        elif arg in ("--full", "--all"):
            flags["full"] = True
            i += 1
        elif arg == "--report" and i + 1 < len(raw_args):
            flags["report"] = Path(raw_args[i + 1])
            i += 2
        elif arg.startswith("--report="):
            flags["report"] = Path(arg.split("=", 1)[1])
            i += 1
        elif arg == "--no-cache":
            flags["no_cache"] = True
            i += 1
        elif arg == "--no-parallel":
            flags["no_parallel"] = True
            i += 1
        elif arg == "--no-ruff":
            flags["no_ruff"] = True
            i += 1
        elif arg == "--ui-evidence" and i + 1 < len(raw_args):
            cli_evidence = Path(raw_args[i + 1])
            i += 2
        elif arg.startswith("--ui-evidence="):
            cli_evidence = Path(arg.split("=", 1)[1])
            i += 1
        elif not arg.startswith("--"):
            if not target_set:
                target = arg
                target_set = True
            i += 1
        else:
            i += 1

    target_path = Path(target)
    cfg_lookup = target_path.parent if target_path.is_file() else target_path
    cfg = load_tools_config(cfg_lookup)
    level = cli_level if cli_level is not None else (cfg.linter_level or "strict")
    skip_codes: set[int] = cli_skip if cli_skip is not None else set(cfg.linter_skip)
    only_codes: set[int] = cli_only if cli_only is not None else set(cfg.linter_only)
    if cli_evidence is not None:
        flags["ui_evidence"] = cli_evidence
    elif cfg.linter_ui_evidence:
        flags["ui_evidence"] = Path(cfg.linter_ui_evidence)

    return target, level, skip_codes, only_codes, flags


def main() -> int:
    raw_args = sys.argv[1:]
    target, level, skip_codes, only_codes, flags = parse_cli_args(raw_args)

    p = Path(target).resolve()
    root = p if p.is_dir() else p.parent
    report_file = calc_report_path(root, flags["report"])

    if flags["noqa"]:
        report = audit_suppressions(target)
        print(report)  # noqa: 25
        report_file.write_text(report, encoding="utf-8")
        return 0

    had_target_env = "AI_DEV_TOOLS_TARGET_ROOT" in os.environ
    prev_target_env = os.environ.get("AI_DEV_TOOLS_TARGET_ROOT")
    os.environ["AI_DEV_TOOLS_TARGET_ROOT"] = str(root)
    try:
        custom_cfg = load_custom_linter_config(target_root=root)

        active_codes = set(LEVEL_RULES.get(level, LEVEL_RULES["strict"]))
        if only_codes:
            active_codes = set(only_codes)
        if skip_codes:
            active_codes = active_codes - skip_codes

        in_git_repo = False
        if p.is_file():
            files = [p] if p.suffix in SUPPORTED_EXTENSIONS else []
        elif flags["full"]:
            files = collect_files(target)
        elif flags["diff"] or flags["staged"]:
            files = collect_git_diff_files(target, staged_only=flags["staged"])
            print(f"Git diff scoped: Scanning {len(files)} changed file(s).")  # noqa: 25
        else:
            in_git_repo = is_git_repository(root)
            if in_git_repo:
                files = collect_git_diff_files(target, staged_only=False)
                if files:
                    print(f"Git diff scoped: Scanning {len(files)} changed file(s).")  # noqa: 25
                else:
                    print("No uncommitted changes detected. Git diff clean (0 changed files). Pass --full for a whole-repo audit.")  # noqa: 25
            else:
                files = collect_files(target)

        resolved_report = report_file.resolve()
        files = [f for f in files if f.resolve() != resolved_report]

        if not files:
            if report_file.is_file():
                try:
                    report_file.unlink()
                except OSError:
                    return 0
            old_report = Path(__file__).parent / "lint_report.txt"
            if old_report.is_file():
                try:
                    old_report.unlink()
                except OSError:
                    return 0
            print("None. Lint clean.")  # noqa: 25
            return 0

        cache_path = resolve_cache_path(root)
        linter_hash = "" if flags["no_cache"] else get_linter_hash(target_root=root)
        cache = {} if flags["no_cache"] else load_cache(cache_path=cache_path, linter_hash=linter_hash)
        files_to_scan = []
        violations = []
        all_files_funcs = {}

        for f in files:
            f_resolved = f.resolve()
            f_str = str(f_resolved)
            f_hash = get_file_hash(f)
            f_cfg_hash = get_custom_cfg_hash(f)
            cached_entry = cache.get(f_str)
            if (
                cached_entry
                and cached_entry.get("hash") == f_hash
                and cached_entry.get("cfg_hash", "") == f_cfg_hash
            ):
                for v in cached_entry.get("violations", []):
                    violations.append((Path(v[0]), v[1], v[2]))
                if "funcs" in cached_entry and cached_entry["funcs"]:
                    all_files_funcs[f_resolved] = cached_entry["funcs"]
            else:
                files_to_scan.append((f, f_hash, f_cfg_hash))

        if files_to_scan:
            paths_to_scan_str = [str(f[0].resolve()) for f in files_to_scan]

            safe_workers = min(os.cpu_count() or 1, 4)
            pool_threshold = 250 if os.name == "nt" else 15
            if len(paths_to_scan_str) > pool_threshold and not flags["no_parallel"] and safe_workers > 1:
                with Pool(processes=safe_workers) as pool:
                    scan_results = pool.map(scan_single_file, paths_to_scan_str)
            else:
                scan_results = [scan_single_file(p_str) for p_str in paths_to_scan_str]

            hash_lookup = {str(f[0].resolve()): (f[1], f[2]) for f in files_to_scan}

            for path_str, file_violations, funcs in scan_results:
                fpath = Path(path_str)
                for v in file_violations:
                    violations.append((Path(v[0]), v[1], v[2]))
                if funcs:
                    all_files_funcs[fpath] = funcs

                f_h, cfg_h = hash_lookup.get(path_str, ("", ""))
                cache[path_str] = {
                    "hash": f_h,
                    "cfg_hash": cfg_h,
                    "violations": file_violations,
                    "funcs": funcs,
                }

            if not flags["no_cache"]:
                if flags["full"]:
                    live_keys = {str(f.resolve()) for f in files}
                    cache = {k: v for k, v in cache.items() if k == "_linter_hash" or k in live_keys}
                save_cache(cache, cache_path=cache_path, linter_hash=linter_hash)

        if 20 in active_codes:
            detect_duplicate_code(all_files_funcs, violations)
        if 21 in active_codes:
            detect_unused_code(files, violations)
            detect_polyglot_unused_imports(files, _check_noqa_in_file, violations)
        if p.is_dir() and not (flags["diff"] or flags["staged"]) and flags["full"] and any(rule_code in active_codes for rule_code in (29, 30)):
            detect_module_graph_issues(files, root, violations)
            detect_polyglot_module_graph_issues(files, _check_noqa_in_file, violations)
        if 40 in active_codes and not flags["no_ruff"]:
            is_scoped = bool(flags["diff"] or flags["staged"] or in_git_repo or p.is_file())
            ruff_targets = files if is_scoped else None
            ruff_violations = run_standard_linter(root, py_files=ruff_targets)
            violations.extend(ruff_violations)

        ui_active_codes = {c for c in active_codes if c in range(46, 91) or c in range(116, 146)}
        if ui_active_codes:
            ui_cfg = load_ui_config(root)
            if not ui_cfg.frameworks:
                tools_cfg = load_tools_config(root)
                if tools_cfg.ui_frameworks:
                    ui_cfg.frameworks = list(tools_cfg.ui_frameworks)
            ui_adapters = _resolve_adapters(root, ui_cfg)
            ui_manifest = build_manifest(root, ui_cfg, files=files, adapters=ui_adapters)
            if ui_manifest.controls or ui_manifest.screens:
                ui_static = evaluate_static_rules(
                    root, ui_manifest, ui_cfg, files=files, adapters=ui_adapters, skip_adapter_sites=True,
                )
                for sv in ui_static:
                    if sv[2] in active_codes:
                        violations.append(sv)
                ev_path = flags["ui_evidence"] if flags.get("ui_evidence") else (root / ui_cfg.evidence_path)
                ev_obj = load_ui_evidence(ev_path, ui_manifest)
                ui_ev = evaluate_evidence_rules(root, ui_manifest, ev_obj, ui_cfg)
                for ev in ui_ev:
                    if ev[2] in active_codes:
                        violations.append(ev)
            if 87 in active_codes or 88 in active_codes:
                for ad in _ALL_ADAPTERS:
                    if 87 in active_codes and hasattr(ad, "stale_bundle_sites"):
                        for sv in getattr(ad, "stale_bundle_sites")(root):
                            if not _check_noqa_in_file(sv.file, sv.line, sv.code):
                                violations.append((sv.file, sv.line, sv.code))
                    if 88 in active_codes and hasattr(ad, "desktop_lifecycle_sites"):
                        for sv in getattr(ad, "desktop_lifecycle_sites")(root):
                            if not _check_noqa_in_file(sv.file, sv.line, sv.code):
                                violations.append((sv.file, sv.line, sv.code))
        if 89 in active_codes:
            detect_repo_hygiene_issues(root, violations)
        std_codes = active_codes & set(range(101, 113))
        should_check_standards = (
            p.is_dir()
            and (root / ".git").exists()
            and (
                flags["full"]
                or any(f.name in {"README.md", "LICENSE", "SECURITY.md", "ci.yml"} for f in files)
                or bool(only_codes & set(range(101, 113)))
            )
        )
        if std_codes and should_check_standards:
            detect_repo_standard_issues(root, files, std_codes, _check_noqa_in_file, violations)

        ci_drift_codes = active_codes & {148, 149, 152, 153}
        if ci_drift_codes and p.is_dir() and (
            flags["full"]
            or any(f.name in {"ci.yml", "README.md", "Cargo.toml", "package.json"} for f in files)
            or bool(only_codes & ci_drift_codes)
        ):
            repo_cfg = load_tools_config(root)
            detect_ci_and_platform_drift(root, getattr(repo_cfg, "single_os", ""), _check_noqa_in_file, violations)

        violations = filter_overridden_violations(violations, custom_cfg, root=root)
        violations = [v for v in violations if v[2] in active_codes]
        deduped_violations: list[tuple[Path, int, int]] = []
        seen_v: set[tuple[str, int, int]] = set()
        for v_path, v_line, v_code in violations:
            v_key = (str(Path(v_path).resolve()), v_line, v_code)
            if v_key not in seen_v:
                seen_v.add(v_key)
                deduped_violations.append((v_path, v_line, v_code))
        violations = deduped_violations

        if not violations:
            if report_file.is_file():
                try:
                    report_file.unlink()
                except OSError:
                    return 0
            old_report = Path(__file__).parent / "lint_report.txt"
            if old_report.is_file():
                try:
                    old_report.unlink()
                except OSError:
                    return 0
            print("None. Lint clean.")  # noqa: 25
            return 0
        else:
            codes_present = sorted({v[2] for v in violations})
            out_lines = ["LEGEND"]
            for code in codes_present:
                out_lines.append(f"{code} = {LEGEND[code]}")
            out_lines.append("")
            out_lines.append("VIOLATIONS")
            for path, lineno, code in sorted(violations, key=lambda v: (str(v[0]), v[1])):
                out_lines.append(f"{path}:{lineno} | code={code}")

            report_file.write_text("\n".join(out_lines), encoding="utf-8")
            print(f"Report written to {report_file}")  # noqa: 25
            return 1
    finally:
        if not had_target_env:
            os.environ.pop("AI_DEV_TOOLS_TARGET_ROOT", None)
        elif prev_target_env is not None:
            os.environ["AI_DEV_TOOLS_TARGET_ROOT"] = prev_target_env


if __name__ == "__main__":
    sys.exit(main())
