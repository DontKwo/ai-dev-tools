#!/usr/bin/env python3
"""Safe Auto-Fixer for ai-linter mechanical violations.
Strictly limited to 100% deterministic, low-risk, formulaic fixes:
- Code 15: '== None' -> 'is None' and '!= None' -> 'is not None'
- Code 2: Non-standard unicode (curly quotes -> ASCII quotes, ellipsis -> ..., nbsp -> space, BOM -> stripped)
- Code 3: Strip unicode emojis (optional via --fix-emojis)

CRITICAL SAFETY GUARANTEE:
Em dashes (Code 1) are NEVER automatically replaced.
Rule 1 mandates completely rewriting the sentence, which cannot be automated safely.
"""
import argparse
import ast
import difflib
import io
import os
import re
import shutil
import sys
import tokenize
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from scripts.custom_linter import (  # noqa: 12
    CUSTOM_CONFIG_FILENAME,
    CUSTOM_EXAMPLE_FILENAME,
    CustomLinterConfig,
    apply_custom_replacements,
    load_custom_linter_config,
)
from scripts.linter_rules_core import suppressed  # noqa: 12

# Safe Unicode translation table (Rule 2)
UNICODE_REPLACEMENTS = {
    "\u2018": "'",   # Left single curly quote
    "\u2019": "'",   # Right single curly quote
    "\u201c": '"',   # Left double curly quote
    "\u201d": '"',   # Right double curly quote
    "\u2026": "...", # Ellipsis
    "\u00a0": " ",   # Non-breaking space
    "\u200b": "",    # Zero-width space
    "\ufeff": "",    # BOM
    "\u00ad": "",    # Soft hyphen
    "\u2032": "'",   # Prime mark
    "\u2033": '"',   # Double prime mark
}

EMOJI_RE = re.compile(
    "["
    "\U0001F300-\U0001FAFF"
    "\U00002600-\U000027BF"
    "\U0001F1E6-\U0001F1FF"
    "\U00002190-\U000021FF"
    "\U00002B00-\U00002BFF"
    "]"
)

# Rule 15 patterns
EQ_NONE_RE = re.compile(r"==\s*None\b")
NE_NONE_RE = re.compile(r"!=\s*None\b")
YODA_EQ_NONE_RE = re.compile(r"\bNone\s*==\s*([A-Za-z_][A-Za-z0-9_.]*)")
YODA_NE_NONE_RE = re.compile(r"\bNone\s*!=\s*([A-Za-z_][A-Za-z0-9_.]*)")


# Rule 41 pattern (require matching close for block comments)
AI_BANNER_RE = re.compile(
    r"^(?:#+|//+|<!--|--)\s*([#=*\-]{5,})\s*(?:#+|-->)?$"
    r"|^/\*\s*([#=*\-]{5,})\s*\*/$"
    r"|^([#=]{5,})\s*$"
)
_HASH_COMMENT_SUFFIXES = {".py", ".rb", ".sh", ".bash", ".zsh", ".ps1"}
_CODE_QUOTE_SUFFIXES = {
    ".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".c", ".cpp", ".cc", ".cxx",
    ".h", ".hpp", ".hh", ".rs", ".go", ".java", ".kt", ".cs", ".swift", ".dart",
    ".php", ".rb", ".sh", ".bash", ".zsh", ".ps1", ".css", ".scss", ".less", ".sql", ".lua",
}

# Rule 80 patterns (raw JSX/HTML unicode escapes)
JSX_FILE_SUFFIXES = {".jsx", ".tsx", ".html", ".htm", ".vue", ".svelte", ".astro", ".mdx"}
JSX_UNICODE_REPLACEMENTS: tuple[tuple[str, str], ...] = (
    ("\\u00D7", "×"),
    ("\\u00d7", "×"),
    ("\\u00B0", "°"),
    ("\\u00b0", "°"),
    ("\\u00B1", "±"),
    ("\\u00b1", "±"),
    ("\\u00F7", "÷"),
    ("\\u00f7", "÷"),
    ("\\u2248", "≈"),
    ("\\u2212", "-"),
)
_COMP_OPS = {"==", "!=", "<", "<=", ">", ">=", "is", "in"}
_SAFE_YODA_FOLLOWERS = {":", ")", "]", "}", ",", ";", "and", "or", "if", "else"}


def _fix_python_none_tokens(line: str) -> tuple[str, list[str]]:
    """Replace == None / != None / safe Yoda None comparisons outside strings and comments."""
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(line).readline))
    except (tokenize.TokenError, IndentationError):
        return line, []

    code_tokens = [tok for tok in tokens if tok.type not in (tokenize.NL, tokenize.NEWLINE, tokenize.ENDMARKER, tokenize.INDENT, tokenize.DEDENT, tokenize.COMMENT)]
    replacements: list[tuple[int, int, str, str]] = []
    idx = 0
    while idx < len(code_tokens):
        if (
            idx + 1 < len(code_tokens)
            and code_tokens[idx].type == tokenize.OP
            and code_tokens[idx].string in ("==", "!=")
            and code_tokens[idx + 1].type == tokenize.NAME
            and code_tokens[idx + 1].string == "None"
        ):
            prev_chained = idx >= 2 and code_tokens[idx - 2].string in _COMP_OPS
            next_chained = idx + 2 < len(code_tokens) and code_tokens[idx + 2].string in (_COMP_OPS | {"not"})
            if not prev_chained and not next_chained:
                op_tok, none_tok = code_tokens[idx], code_tokens[idx + 1]
                if op_tok.start[0] == 1 and none_tok.end[0] == 1:
                    need_space = op_tok.start[1] > 0 and line[op_tok.start[1] - 1] not in (" ", "\t", "(", "[", "{")
                    prefix = " " if need_space else ""
                    repl_text = f"{prefix}is None" if op_tok.string == "==" else f"{prefix}is not None"
                    desc = "Rule 15 ('== None' -> 'is None')" if op_tok.string == "==" else "Rule 15 ('!= None' -> 'is not None')"
                    replacements.append((op_tok.start[1], none_tok.end[1], repl_text, desc))
            idx += 2
            continue

        if (
            idx + 2 < len(code_tokens)
            and code_tokens[idx].type == tokenize.NAME
            and code_tokens[idx].string == "None"
            and code_tokens[idx + 1].type == tokenize.OP
            and code_tokens[idx + 1].string in ("==", "!=")
            and code_tokens[idx + 2].type == tokenize.NAME
        ):
            none_tok = code_tokens[idx]
            op_tok = code_tokens[idx + 1]
            rhs_end_idx = idx + 2
            while (
                rhs_end_idx + 2 < len(code_tokens)
                and code_tokens[rhs_end_idx + 1].type == tokenize.OP
                and code_tokens[rhs_end_idx + 1].string == "."
                and code_tokens[rhs_end_idx + 2].type == tokenize.NAME
            ):
                rhs_end_idx += 2
            prev_chained = idx >= 1 and code_tokens[idx - 1].string in _COMP_OPS
            follower = code_tokens[rhs_end_idx + 1].string if rhs_end_idx + 1 < len(code_tokens) else None
            follower_ok = follower is None or follower in _SAFE_YODA_FOLLOWERS
            rhs_end_tok = code_tokens[rhs_end_idx]
            if not prev_chained and follower_ok and none_tok.start[0] == 1 and rhs_end_tok.end[0] == 1:
                rhs_expr = line[code_tokens[idx + 2].start[1] : rhs_end_tok.end[1]]
                repl_text = f"{rhs_expr} is None" if op_tok.string == "==" else f"{rhs_expr} is not None"
                desc = "Rule 15 ('None == x' -> 'x is None')" if op_tok.string == "==" else "Rule 15 ('None != x' -> 'x is not None')"
                replacements.append((none_tok.start[1], rhs_end_tok.end[1], repl_text, desc))
            idx = rhs_end_idx + 1
            continue

        idx += 1

    if not replacements:
        return line, []

    updated = line
    changes: list[str] = []
    for start_col, end_col, repl_text, desc in reversed(replacements):
        updated = updated[:start_col] + repl_text + updated[end_col:]
        changes.insert(0, desc)
    return updated, changes


def _multiline_string_lines(content: str) -> set[int]:
    """Return 1-based line numbers that fall inside multi-line Python strings or f-strings."""
    skip_lines: set[int] = set()
    fstring_start_tok = getattr(tokenize, "FSTRING_START", None)
    fstring_end_tok = getattr(tokenize, "FSTRING_END", None)
    fstring_stack: list[int] = []
    try:
        for tok in tokenize.generate_tokens(io.StringIO(content).readline):
            if tok.type == tokenize.STRING and tok.start[0] != tok.end[0]:
                skip_lines.update(range(tok.start[0], tok.end[0] + 1))
            elif fstring_start_tok is not None and tok.type == fstring_start_tok:
                fstring_stack.append(tok.start[0])
            elif fstring_end_tok is not None and tok.type == fstring_end_tok and fstring_stack:
                start_ln = fstring_stack.pop()
                if tok.end[0] > start_ln:
                    skip_lines.update(range(start_ln, tok.end[0] + 1))
    except (tokenize.TokenError, IndentationError):
        return set()
    return skip_lines


def _normalize_unicode_safe(line: str, suffix: str) -> tuple[str, list[str]]:
    changes: list[str] = []
    is_code = suffix in _CODE_QUOTE_SUFFIXES
    if not is_code:
        new_line = line
        for bad_char, good_char in UNICODE_REPLACEMENTS.items():
            if bad_char in new_line:
                new_line = new_line.replace(bad_char, good_char)
                changes.append(f"Rule 2 (normalized unicode '{bad_char}' -> '{good_char}')")
        return new_line, changes

    out: list[str] = []
    in_quote = ""
    escaped = False
    is_hash = suffix in _HASH_COMMENT_SUFFIXES
    for idx, ch in enumerate(line):
        if not in_quote:
            if (is_hash and ch == "#") or (not is_hash and line.startswith("//", idx)):
                tail = line[idx:]
                for bad_char, good_char in UNICODE_REPLACEMENTS.items():
                    if bad_char in tail:
                        tail = tail.replace(bad_char, good_char)
                        changes.append(f"Rule 2 (normalized unicode '{bad_char}' -> '{good_char}')")
                out.append(tail)
                return "".join(out), changes
            if ch in ('"', "'", "`"):
                in_quote = ch
                out.append(ch)
                continue
        else:
            if escaped:
                escaped = False
                out.append(ch)
                continue
            if ch == "\\" and in_quote != "`":
                escaped = True
                out.append(ch)
                continue
            if ch == in_quote:
                in_quote = ""
                out.append(ch)
                continue

        if ch in UNICODE_REPLACEMENTS:
            good_char = UNICODE_REPLACEMENTS[ch]
            if in_quote and good_char == in_quote and in_quote != "`":
                out.append("\\" + good_char)
            else:
                out.append(good_char)
            changes.append(f"Rule 2 (normalized unicode '{ch}' -> '{good_char}')")
        else:
            out.append(ch)
    return "".join(out), changes


def _fix_jsx_text_escapes(line: str) -> tuple[str, list[str]]:
    """Replace literal \\uXXXX escapes only in JSX/HTML text segments between >/} and <."""
    stripped = line.lstrip()
    if stripped.startswith(("//", "/*", "import ", "export ", "const ", "let ", "var ", "if ", "for ", "while ")):
        return line, []
    if "<" not in line and "}" not in line:
        return line, []

    # Replace only inside >...< or }...< segments outside quotes and {...}
    changes: list[str] = []
    out: list[str] = []
    n = len(line)
    idx = 0
    in_tag = False
    brace_depth = 0
    in_quote = ""
    escaped = False
    while idx < n:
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
        if in_tag or brace_depth > 0:
            out.append(ch)
            if ch in ('"', "'", "`"):
                in_quote = ch
            elif ch == "{":
                brace_depth += 1
            elif ch == "}" and brace_depth > 0:
                brace_depth -= 1
            elif ch == ">" and brace_depth == 0:
                in_tag = False
            idx += 1
            continue
        if ch == "<":
            in_tag = True
            out.append(ch)
            idx += 1
            continue
        if ch == "{":
            brace_depth += 1
            out.append(ch)
            idx += 1
            continue
        matched_esc = False
        for escape_seq, literal_char in JSX_UNICODE_REPLACEMENTS:
            if line.startswith(escape_seq, idx):
                out.append(literal_char)
                changes.append(f"Rule 80 (replaced raw JSX escape '{escape_seq}')")
                idx += len(escape_seq)
                matched_esc = True
                break
        if not matched_esc:
            out.append(ch)
            idx += 1
    return "".join(out), changes


def fix_line(
    line: str,
    lineno: int,
    path: Path,
    fix_emojis: bool,
    fix_banners: bool = True,
    custom_config: CustomLinterConfig | None = None,
    skip_python_ops: bool = False,
    in_block_comment: bool = False,
) -> tuple[str, list[str]]:
    changes: list[str] = []
    new_line = line
    suf = path.suffix.lower()
    eol = "\r\n" if line.endswith("\r\n") else ("\n" if line.endswith("\n") else "")

    # Check for em dash (Rule 1) - explicitly refuse automated fix
    if "\u2014" in line:
        print(f"  [!] Skipped Rule 1 (em dash) at {path.name}:{lineno} - Manual sentence rewrite required by linter rules.")  # noqa: 25
        return line, changes

    if suppressed(line, None, suffix=suf):
        return line, changes

    # 1. Rule 2: Safe Unicode normalization
    if not suppressed(line, 2, suffix=suf):
        new_line, uni_changes = _normalize_unicode_safe(new_line, suf)
        changes.extend(uni_changes)

    # 2. Rule 3: Emoji removal (only if explicitly enabled)
    if fix_emojis and not suppressed(line, 3, suffix=suf) and EMOJI_RE.search(new_line):
        new_line = EMOJI_RE.sub("", new_line)
        changes.append("Rule 3 (removed emoji)")

    # 3. Rule 15: == None and != None in Python files (token-aware)
    if suf == ".py" and not skip_python_ops and not suppressed(line, 15, suffix=suf):
        new_line, op_changes = _fix_python_none_tokens(new_line)
        changes.extend(op_changes)

    # 4. Rule 41: Heavy divider banners
    banner_suffixes = {
        ".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".c", ".cpp", ".cc", ".cxx",
        ".h", ".hpp", ".hh", ".rs", ".go", ".java", ".kt", ".cs", ".swift", ".dart",
        ".php", ".rb", ".sh", ".bash", ".zsh", ".ps1", ".css", ".scss", ".less", ".sql", ".lua",
    }
    if fix_banners and not skip_python_ops and not in_block_comment and suf in banner_suffixes and not suppressed(line, 41, suffix=suf):
        stripped_banner = new_line.strip()
        banner_match = AI_BANNER_RE.match(stripped_banner)
        if banner_match:
            is_bare_eq = banner_match.group(3) is not None and stripped_banner.startswith("=")
            if not is_bare_eq:
                indent = line[: len(line) - len(line.lstrip())]
                if suf in (".css", ".scss", ".less"):
                    banner_comment = "/* --- */"
                elif suf in (".sql", ".lua"):
                    banner_comment = "-- ---"
                elif suf in _HASH_COMMENT_SUFFIXES:
                    banner_comment = "# ---"
                else:
                    banner_comment = "// ---"
                new_line = f"{indent}{banner_comment}{eol}"
                changes.append("Rule 41 (condensed heavy divider banner)")

    # 5. Rule 80: Raw unicode escapes rendered literally in JSX/HTML markup
    if suf in JSX_FILE_SUFFIXES and not suppressed(line, 80, suffix=suf):
        new_line, jsx_changes = _fix_jsx_text_escapes(new_line)
        changes.extend(jsx_changes)

    if custom_config is not None and custom_config.replace and not suppressed(line, 91, suffix=suf):
        replaced_line, custom_changes = apply_custom_replacements(new_line, path, custom_config)
        if custom_changes:
            new_line = replaced_line
            changes.extend(custom_changes)

    return new_line, changes


def condense_docstrings(content: str) -> tuple[str, int]:
    """Condense bloated Args/Returns docstrings on simple Python functions (<= 5 body stmts)."""
    try:
        tree = ast.parse(content)
    except SyntaxError:
        return content, 0

    lines = content.splitlines(keepends=True)
    line_starts: list[int] = []
    pos = 0
    for ln in lines:
        line_starts.append(pos)
        pos += len(ln)

    def _to_offset(lineno: int, col: int) -> int:
        return line_starts[lineno - 1] + col

    edits: list[tuple[int, int, str]] = []
    doc_section_re = re.compile(r"\n\s*(?:Args|Parameters|Returns|Raises):\s*\n", re.MULTILINE)
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if len(node.body) > 5 or not node.body:
            continue
        first = node.body[0]
        if not (isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str)):
            continue
        doc_val = first.value.value
        if not doc_section_re.search(doc_val):
            continue
        start_off = _to_offset(first.lineno, first.col_offset)
        end_off = _to_offset(first.end_lineno or first.lineno, first.end_col_offset or first.col_offset)
        raw_lit = content[start_off:end_off]
        quote = '"""' if raw_lit.lstrip("rRuUfFbB").startswith('"""') else ("'''" if raw_lit.lstrip("rRuUfFbB").startswith("'''") else None)
        if quote is None:
            continue
        summary = next((ln.strip() for ln in doc_val.splitlines() if ln.strip()), "Perform calculation.")
        if summary.endswith("\\"):
            summary += " "
        if summary.endswith(quote[0]):
            summary = summary[:-1] + "\\" + quote[0]
        edits.append((start_off, end_off, f"{quote}{summary}{quote}"))

    if not edits:
        return content, 0

    updated = content
    for start_off, end_off, repl_str in sorted(edits, key=lambda item: item[0], reverse=True):
        updated = updated[:start_off] + repl_str + updated[end_off:]
    return updated, len(edits)


def rollback_backups(target: Path) -> int:
    restored_count = 0
    candidate_backups = [target] if (target.is_file() and target.name.endswith(".bak")) else list(target.rglob("*.bak"))
    for backup_file in candidate_backups:
        original_name = backup_file.name[:-4]
        original_file = backup_file.with_name(original_name)
        shutil.copy2(backup_file, original_file)
        backup_file.unlink()
        print(f"[RESTORED] Restored {original_name} from {backup_file.name}")  # noqa: 25
        restored_count += 1
    return restored_count


def fix_file(
    path: Path,
    dry_run: bool,
    fix_emojis: bool,
    fix_banners: bool = True,
    fix_docstrings: bool = False,
    show_diff: bool = False,
    create_backup: bool = False,
    custom_config: CustomLinterConfig | None = None,
) -> int:
    if path.name in (CUSTOM_CONFIG_FILENAME, CUSTOM_EXAMPLE_FILENAME):
        return 0

    try:
        content = path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return 0

    active_custom_cfg = custom_config if custom_config is not None else load_custom_linter_config(file_path=path)
    lines = content.splitlines(keepends=True)
    multiline_str_lines = _multiline_string_lines(content) if path.suffix == ".py" else set()
    modified_lines = []
    total_fixes = 0
    in_block_comment = False

    for line_index, line in enumerate(lines, 1):
        fixed, changes = fix_line(
            line,
            line_index,
            path,
            fix_emojis,
            fix_banners,
            custom_config=active_custom_cfg,
            skip_python_ops=(line_index in multiline_str_lines),
            in_block_comment=in_block_comment,
        )
        if path.suffix.lower() not in _HASH_COMMENT_SUFFIXES:
            if not in_block_comment and "/*" in line and "*/" not in line[line.find("/*") + 2 :]:
                in_block_comment = True
            elif in_block_comment and "*/" in line:
                in_block_comment = False
        if changes:
            total_fixes += len(changes)
            print(f"  {path.name}:{line_index} -> {', '.join(changes)}")  # noqa: 25
        modified_lines.append(fixed)

    updated_text = "".join(modified_lines)

    if fix_docstrings and path.suffix == ".py":
        updated_text, doc_fixes = condense_docstrings(updated_text)
        if doc_fixes > 0:
            total_fixes += doc_fixes
            print(f"  {path.name} -> Condensed {doc_fixes} bloated docstring(s) (Rule 40)")  # noqa: 25

    if total_fixes > 0 and path.suffix == ".py":
        try:
            ast.parse(updated_text)
        except SyntaxError as err:
            print(f"  [!] Aborted fix for {path}: generated invalid Python syntax ({err})", file=sys.stderr)  # noqa: 25
            return 0

    if total_fixes > 0 and show_diff:
        diff_lines = list(
            difflib.unified_diff(
                content.splitlines(keepends=True),
                updated_text.splitlines(keepends=True),
                fromfile=f"a/{path.name}",
                tofile=f"b/{path.name}",
            )
        )
        print("".join(diff_lines))

    if total_fixes > 0 and not dry_run:
        if create_backup:
            backup_path = path.with_suffix(path.suffix + ".bak")
            shutil.copy2(path, backup_path)
            print(f"  [BACKUP] Saved backup to {backup_path.name}")  # noqa: 25
        path.write_text(updated_text, encoding="utf-8")
        print(f"[OK] Applied {total_fixes} safe fixes to {path}")  # noqa: 25
    elif total_fixes > 0 and dry_run:
        print(f"[DRY-RUN] Would apply {total_fixes} safe fixes to {path}")  # noqa: 25

    return total_fixes


process_file = fix_file


def main() -> None:
    parser = argparse.ArgumentParser(description="Apply guaranteed safe fixes for ai-linter.")
    parser.add_argument("target", nargs="?", default=".", help="File or directory to fix (default: .)")
    parser.add_argument("--dry-run", action="store_true", help="Preview fixes without modifying files")
    parser.add_argument("--diff", action="store_true", help="Display unified diff of proposed changes")
    parser.add_argument("--backup", action="store_true", help="Create .bak backup before modifying any file")
    parser.add_argument("--rollback", action="store_true", help="Restore all .bak backup files in target")
    parser.add_argument("--fix-emojis", action="store_true", help="Also safely strip unicode emojis (Rule 3)")
    parser.add_argument("--no-banners", action="store_true", help="Disable heavy banner condensing (Rule 41)")
    parser.add_argument("--fix-docstrings", action="store_true", help="Condense bloated docstrings on simple helpers (Rule 40)")
    args = parser.parse_args()

    target = Path(args.target).resolve()
    if not target.exists():
        print(f"Error: Target path not found: {target}")  # noqa: 25
        sys.exit(1)

    if args.rollback:
        restored = rollback_backups(target)
        print(f"Rollback complete: {restored} backup file(s) restored.")  # noqa: 25
        return

    scan_suffixes = {
        ".py", ".md", ".txt", ".rst", ".js", ".ts", ".jsx", ".tsx", ".mjs", ".cjs",
        ".html", ".htm", ".css", ".scss", ".sass", ".less", ".pcss", ".vue", ".svelte", ".astro",
        ".c", ".cpp", ".cc", ".cxx", ".h", ".hpp", ".hh", ".rs", ".go", ".java", ".kt", ".cs",
        ".dart", ".swift", ".rb", ".php", ".lua", ".sql", ".sh", ".bash", ".zsh", ".ps1",
    }
    skip_dirs = {".git", ".venv", "venv", "node_modules", "__pycache__", "dist", "build", "target", ".mypy_cache", ".pytest_cache"}
    if target.is_file():
        files = [target]
    else:
        files = []
        for cur_root, dirs, filenames in os.walk(target):
            dirs[:] = [d for d in dirs if d not in skip_dirs]
            base = Path(cur_root)
            for fname in filenames:
                cand = base / fname
                if cand.suffix.lower() in scan_suffixes:
                    files.append(cand)

    print("=" * 60)  # noqa: 25
    print("           Developer's AI Tools Safe Auto-Fixer")  # noqa: 25
    print("=" * 60)  # noqa: 25
    if args.dry_run:
        print("MODE: DRY RUN (no files will be written)\n")  # noqa: 25

    total_changes = 0
    target_root = target if target.is_dir() else target.parent
    custom_cfg = load_custom_linter_config(target_root=target_root)
    for file_target in files:
        total_changes += fix_file(
            file_target,
            args.dry_run,
            args.fix_emojis,
            fix_banners=not args.no_banners,
            fix_docstrings=args.fix_docstrings,
            show_diff=args.diff,
            create_backup=args.backup,
            custom_config=custom_cfg,
        )

    print("\n" + "=" * 60)  # noqa: 25
    action_word = "Would fix" if args.dry_run else "Fixed"
    print(f"Complete: {action_word} {total_changes} total violations safely.")  # noqa: 25
    print("=" * 60)  # noqa: 25


if __name__ == "__main__":
    main()
