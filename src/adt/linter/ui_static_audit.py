"""Supplemental cross-file UI tooltip, test assertion, and blocking slot static audits."""

import ast
import os
import re
from fnmatch import fnmatch
from pathlib import Path
from adt.linter.rules_core import build_line_offsets, iter_markup_open_tags, offset_to_lineno, suppressed
from adt.linter.ui_adapters import _deduplicate_web_wrappers, detect_adapters, get_adapter, get_all_adapters
from adt.linter.ui_adapters.base import DETECT_SKIP_DIRS, UiAdapter
from adt.linter.ui_adapters.cpp_gui import is_cpp_gui_source
from adt.linter.ui_adapters.rust_gui import is_rust_gui_source
from adt.linter.ui_combinations import verify_screen_combinations
from adt.linter.ui_config import UiConfig
from adt.linter.ui_craft_rules import scan_ui_craft_file
from adt.linter.ui_models import UiEvidence, UiManifest

TRIVIAL_ASSERT_RE = re.compile(
    r"\bassert\s+(?:True|1)\b|\bassertTrue\(\s*(?:True|true|1)\s*\)|\bexpect\(\s*true\s*\)",
    re.IGNORECASE,
)
RAW_EXCEPTION_RE = re.compile(
    r"(?:QMessageBox\.(?:critical|warning)|alert|Toast\.makeText|Snackbar\.make|AlertDialog|"
    r"UIAlertController|MessageBox\.Show|gtk_message_dialog_new|messagebox\.show\w*|wx\.MessageBox)"
    r"\([^)]*(?:str\([a-zA-Z0-9_]*(?:e|err|exc|error|exception)\)|err\.message|err\.stack|e\.toString\(\)|ex\.ToString\(\)|e\.what\(\)|traceback)"
)
BLOCKING_CALL_RE = re.compile(
    r"\b(?:time\.sleep|requests\.(?:get|post|put|delete|patch|request)|"
    r"httpx\.(?:get|post|put|delete|patch|request)|subprocess\.run|urllib\.request|"
    r"readFileSync|writeFileSync|execSync|QThread::sleep|std::this_thread::sleep_for|"
    r"std::thread::sleep|Thread\.(?:Sleep|sleep)|runBlocking|thread::sleep|Data\(contentsOf:)\b"
)
DESTRUCTIVE_NAME_RE = re.compile(r"\b(delete|remove|clear|reset|overwrite|discard)\b", re.IGNORECASE)
DESTRUCTIVE_CONFIRM_RE = re.compile(
    r"\b(?:confirm|dialog|undo|prompt|alertdialog|qmessagebox|confirmationdialog|showdialog)\b",
    re.IGNORECASE,
)
EXCLUDED_PARTS = DETECT_SKIP_DIRS | {".next", ".nuxt", ".cache", "coverage", "htmlcov", "Pods", "obj"}
LINTER_INTERNAL_FILES = {"ai_linter.py", "polyglot_rules.py", "repo_standards_rules.py", "custom_linter.py", "ui_engine.py", "ui_craft_rules.py", "ui_static_audit.py", "engine.py", "text_scanner.py", "catalog.py", "python_ast.py", "python_graph.py", "cache.py"}
CONCAT_MSG_RE = re.compile(
    r"(?:QMessageBox\.(?:information|warning|critical)|alert|Toast\.makeText|Snackbar\.make|MessageBox\.Show)"
    r"\s*\([^)]*[\"'][^\"']*[a-zA-Z]\s+[\"']\s*\+\s*[A-Za-z_]"
)
HEX_TOKEN_VAR_RE = re.compile(r"(--[a-z0-9-]+)\s*:\s*(#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6}))\b")
_TEST_START_POLY_RE = re.compile(
    r"^\s*(?:(?:it|test)\s*\(|(?:async\s+)?function\s+test\w*|func\s+test\w*|fn\s+test_\w*|TEST(?:_F)?\s*\(|@Test\b|\[Fact\])"
)
_TEST_INTERACTION_RE = re.compile(r"\b(?:real_click|realClick|click|tap|press|type|fill|perform\s*\(\s*click)\s*\(")
_TEST_ASSERT_RE = re.compile(r"\b(?:expect|assert|assertTrue|assertEqual|XCTAssert\w*|EXPECT_\w+|ASSERT_\w+|Assert\.\w+|verify)\s*\(")
_BYPASS_RE_CACHE: dict[str, re.Pattern[str]] = {}


def _normalize_hex(hex_color: str) -> str:
    raw = hex_color.lstrip("#")
    if len(raw) == 3:
        raw = "".join(ch * 2 for ch in raw)
    return raw


def _hex_luminance(hex_color: str) -> float:
    raw = _normalize_hex(hex_color)
    channels = [int(raw[idx : idx + 2], 16) / 255.0 for idx in (0, 2, 4)]
    linear = [ch / 12.92 if ch <= 0.03928 else ((ch + 0.055) / 1.055) ** 2.4 for ch in channels]
    red_term = 0.2126 * linear[0]
    green_term = 0.7152 * linear[1]
    blue_term = 0.0722 * linear[2]
    return red_term + green_term + blue_term


def _contrast_ratio(fg_hex: str, bg_hex: str) -> float:
    l1 = _hex_luminance(fg_hex)
    l2 = _hex_luminance(bg_hex)
    lighter, darker = max(l1, l2), min(l1, l2)
    return (lighter + 0.05) / (darker + 0.05)


def _is_suppressed_audit(line: str, code: int) -> bool:
    return suppressed(line, code)

def _audit_tooltip_registry(reg_path: Path, manifest: UiManifest, violations: list[tuple[Path, int, int]]) -> None:
    try:
        content = reg_path.read_text(encoding="utf-8")
    except OSError:
        return

    control_ids = {c.id for c in manifest.controls}
    for idx, line in enumerate(content.splitlines(), 1):
        m = re.search(r"[\"']([a-zA-Z0-9_.]+)[\"']\s*:\s*[\"']([^\"']+)[\"']", line)
        if m:
            entry_id, text = m.group(1), m.group(2)
            # Orphan entry
            if control_ids and entry_id not in control_ids and not entry_id.startswith("test."):
                violations.append((reg_path, idx, 52))
            # Trailing period or style violation
            if text.endswith("."):
                violations.append((reg_path, idx, 52))


def _audit_test_assertions(path: Path, source: str, violations: list[tuple[Path, int, int]]) -> None:
    if path.suffix != ".py":
        lines = source.splitlines()
        idx = 0
        total = len(lines)
        while idx < total:
            if _TEST_START_POLY_RE.match(lines[idx]):
                block_start = idx
                end_idx = min(total, idx + 40)
                block = "\n".join(lines[block_start:end_idx])
                has_inter = bool(_TEST_INTERACTION_RE.search(block))
                has_assert = bool(_TEST_ASSERT_RE.search(block)) and not bool(TRIVIAL_ASSERT_RE.search(block))
                if has_inter and not has_assert:
                    violations.append((path, block_start + 1, 49))
                idx = end_idx
            else:
                idx += 1
        return
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"):
            has_interaction = False
            has_non_trivial_assert = False

            for sub in ast.walk(node):
                if isinstance(sub, ast.Call):
                    func_name = getattr(sub.func, "id", None) or getattr(sub.func, "attr", None)
                    if func_name in ("real_click", "real_key", "real_type", "mouseClick", "keyClick"):
                        has_interaction = True
                elif isinstance(sub, ast.Assert):
                    if not (isinstance(sub.test, ast.Constant) and sub.test.value in (True, 1)):
                        has_non_trivial_assert = True

            if has_interaction and not has_non_trivial_assert:
                violations.append((path, node.lineno, 49))


def _audit_additional_static_ui(
    path: Path,
    source: str,
    lines: list[str],
    violations: list[tuple[Path, int, int]],
) -> None:
    suffix = path.suffix.lower()
    if suffix in (".css", ".scss", ".less", ".pcss"):
        if ("@keyframes" in source or re.search(r"\banimation\s*:", source)) and "prefers-reduced-motion" not in source:
            violations.append((path, 1, 75))
        offsets = build_line_offsets(source)
        for block_match in re.finditer(r"\{([^{}]+)\}", source):
            block_text = block_match.group(1)
            tokens = {name: hex_val for name, hex_val in HEX_TOKEN_VAR_RE.findall(block_text)}
            bg_hex = (
                tokens.get("--bg")
                or tokens.get("--color-bg")
                or tokens.get("--app-bg")
                or next((hex_val for name, hex_val in tokens.items() if name.endswith("-bg")), None)
            )
            surface_hex = (
                tokens.get("--surface")
                or tokens.get("--app-surface")
                or next((hex_val for name, hex_val in tokens.items() if name.endswith("-surface")), None)
            )
            fg_hex = (
                tokens.get("--text")
                or tokens.get("--color-text")
                or tokens.get("--app-text")
                or next(
                    (hex_val for name, hex_val in tokens.items() if name.endswith("-text") and "primary" not in name),
                    None,
                )
            )
            muted_hex = tokens.get("--muted") or next((hex_val for name, hex_val in tokens.items() if name.endswith("-muted")), None)
            contrast_bad = (
                (bg_hex and fg_hex and _contrast_ratio(fg_hex, bg_hex) < 4.5)
                or (surface_hex and fg_hex and _contrast_ratio(fg_hex, surface_hex) < 4.5)
                or (surface_hex and muted_hex and _contrast_ratio(muted_hex, surface_hex) < 4.5)
            )
            if not contrast_bad:
                # Check matching prefix pairs like --badge-bg + --badge-text
                for name, b_val in tokens.items():
                    if name.endswith("-bg"):
                        t_name = name[:-3] + "-text"
                        if t_name in tokens and _contrast_ratio(tokens[t_name], b_val) < 4.5:
                            contrast_bad = True
                            break
            if contrast_bad:
                violations.append((path, offset_to_lineno(offsets, block_match.start()), 57))
            prim_bg = next((hex_val for name, hex_val in tokens.items() if name.endswith("-primary")), None)
            prim_fg = next((hex_val for name, hex_val in tokens.items() if name.endswith("-primary-text")), None)
            if prim_bg and prim_fg and _contrast_ratio(prim_fg, prim_bg) < 4.5:
                violations.append((path, offset_to_lineno(offsets, block_match.start()), 57))
        for idx, line in enumerate(lines, 1):
            small_dim = re.search(r"\b(?:min-height|height|min-width|width)\s*:\s*([1-9]|1[0-9]|2[0-3])px\b", line)
            if small_dim:
                block_ctx = "\n".join(lines[max(0, idx - 4) : idx])
                if re.search(r"(?:\b(?:button|input|select)\b|\.(?:btn|tab-btn)\b)", block_ctx, re.IGNORECASE):
                    violations.append((path, idx, 56))
    elif suffix in (".html", ".htm", ".jsx", ".tsx", ".vue", ".svelte"):
        label_fors = set(re.findall(r"""\b(?:htmlFor|for)=["']([^"']+)["']""", source))
        label_spans: list[tuple[int, int]] = []
        for m_lbl in re.finditer(r"<label\b[^>]*>[\s\S]*?</label>", source, re.IGNORECASE):
            label_spans.append((m_lbl.start(), m_lbl.end()))
        for tag in iter_markup_open_tags(source):
            if tag.tag.lower() not in ("input", "select", "textarea"):
                continue
            if any(ls <= tag.start < le for ls, le in label_spans):
                continue
            if re.search(r"""\btype\s*=\s*["']hidden["']""", tag.attrs, re.IGNORECASE):
                continue
            id_m = re.search(r"""\bid=["']([^"']+)["']""", tag.attrs)
            has_for = bool(id_m and id_m.group(1) in label_fors)
            has_a11y = any(tok in tag.attrs for tok in ("aria-label=", "aria-labelledby=", "title=", "placeholder="))
            if not (has_for or has_a11y):
                violations.append((path, tag.line, 55))
        submit_fn_re = re.compile(
            r"(?:\basync\s+function\s+\w*(?:submit|save|apply)\w*\s*\(|"
            r"\b(?:const|let)\s+\w*(?:submit|save|apply)\w*\s*=\s*async\s*(?:\([^)]*\)|[A-Za-z_]\w*)\s*=>|"
            r"\basync\s+\w*(?:submit|save|apply)\w*\s*\([^)]*\)\s*\{)",
            re.IGNORECASE,
        )
        for idx, line in enumerate(lines, 1):
            if submit_fn_re.search(line):
                body = "\n".join(lines[idx - 1 : min(len(lines), idx + 15)])
                if "fetch(" in body and not any(tok in body for tok in ("disabled", "isSubmitting", "setBusy", "setLoading")):
                    violations.append((path, idx, 68))
    elif suffix in (".xml", ".kt", ".swift", ".dart"):
        for idx, line in enumerate(lines, 1):
            if suffix == ".xml" and re.search(r'android:layout_(?:width|height)="(?:[1-9]|[1-3]\d|4[0-7])dp"', line):
                ctx = "\n".join(lines[max(0, idx - 3) : idx + 1])
                if re.search(r"<(?:Image)?Button\b", ctx):
                    violations.append((path, idx, 56))
            elif suffix == ".swift" and re.search(r"\.frame\([^)]*(?:width|height):\s*(?:[1-9]|[1-3]\d|4[0-3])\b", line):
                ctx = "\n".join(lines[max(0, idx - 4) : idx + 1])
                if "Button(" in ctx:
                    violations.append((path, idx, 56))
            elif suffix == ".dart" and "SizedBox(" in line:
                ctx = "\n".join(lines[idx - 1 : min(len(lines), idx + 5)])
                if re.search(r"(?:width|height):\s*(?:[1-9]|[1-3]\d|4[0-3])\b", ctx) and ("Button(" in ctx or "InkWell(" in ctx):
                    violations.append((path, idx, 56))
            if suffix == ".kt" and re.search(r"\bIcon\s*\(", line) and "contentDescription" not in line:
                ctx = "\n".join(lines[idx - 1 : min(len(lines), idx + 4)])
                if "contentDescription" not in ctx:
                    violations.append((path, idx, 55))
            elif suffix == ".swift" and "Button(" in line:
                ctx = "\n".join(lines[idx - 1 : min(len(lines), idx + 5)])
                if "Image(systemName:" in ctx and "accessibilityLabel" not in ctx:
                    violations.append((path, idx, 55))


def _audit_blocking_slots(path: Path, source: str, violations: list[tuple[Path, int, int]]) -> None:
    if path.suffix != ".py":
        lines = source.splitlines()
        handler_re = re.compile(
            r"(?:\b(?:on[A-Z]\w*|on_\w+|handle[A-Z_]\w*|slot_\w+)\s*\([^)]*\)\s*\{|"
            r"\b(?:on[A-Z]\w*|on_\w+|handle[A-Z_]\w*|slot_\w+)\s*=\s*(?:async\s*)?(?:\([^)]*\)|[A-Za-z_]\w*)\s*=>|"
            r"@IBAction\b)"
        )
        in_handler = False
        brace_depth = 0
        for idx, line in enumerate(lines, 1):
            if handler_re.search(line):
                in_handler = True
                brace_depth = max(1, line.count("{") - line.count("}"))
            elif in_handler:
                brace_depth += line.count("{") - line.count("}")
            if in_handler:
                if BLOCKING_CALL_RE.search(line):
                    violations.append((path, idx, 62))
                if brace_depth <= 0 and "}" in line:
                    in_handler = False
        return
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return

    aliases: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for al in node.names:
                aliases[al.asname or al.name.split(".")[0]] = al.name
        elif isinstance(node, ast.ImportFrom) and node.module:
            for al in node.names:
                aliases[al.asname or al.name] = f"{node.module}.{al.name}"

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and any(
            node.name.startswith(p) for p in ("on_", "handle_", "slot_")
        ):
            for sub in ast.walk(node):
                if isinstance(sub, ast.Call):
                    resolved_txt = ""
                    if isinstance(sub.func, ast.Name):
                        resolved_txt = aliases.get(sub.func.id, sub.func.id)
                    elif isinstance(sub.func, ast.Attribute) and isinstance(sub.func.value, ast.Name):
                        base = aliases.get(sub.func.value.id, sub.func.value.id)
                        resolved_txt = f"{base}.{sub.func.attr}"
                    txt = resolved_txt or (ast.unparse(sub) if hasattr(ast, "unparse") else "")
                    if txt and BLOCKING_CALL_RE.search(txt):
                        violations.append((path, sub.lineno, 62))
