"""Prompt-history guardrail checks for startup bloat, runtime caching, UI fidelity, and CI parity (Rules 146-155)."""

from __future__ import annotations

import ast
import re
from pathlib import Path
from typing import Callable

from adt.linter.rules_core import build_line_offsets, offset_to_lineno

_SELF_EXEMPT_NAMES = {
    "ai_linter.py",
    "linter_catalog.py",
    "linter_python_ast.py",
    "linter_rules_core.py",
    "polyglot_rules.py",
    "repo_standards_rules.py",
    "ui_craft_rules.py",
    "linter_prompt_patterns.py",
    "lint_fixer.py",
    "custom_linter.py",
}

HEAVY_STARTUP_MODULES = frozenset({
    "pandas",
    "matplotlib",
    "scipy",
    "torch",
    "tensorflow",
    "cv2",
    "vtk",
    "OCP",
    "cadquery",
    "build123d",
    "rembg",
    "whisper",
    "faster_whisper",
    "pymeshfix",
    "trimesh",
    "openpyxl",
    "playwright",
    "selenium",
})

LAZY_LOADER_PREFIXES = ("_load_", "_lazy_", "_ensure_", "_get_", "_import_")
_PYTHON_ENTRYPOINT_NAMES = {"main.py", "app.py", "cli.py", "gui.py", "server.py", "run.py", "__main__.py"}
_RAW_FILE_INPUT_RE = re.compile(r"<input\b[^>]*type\s*=\s*[\"']file[\"'][^>]*>", re.IGNORECASE)
_HIDDEN_INPUT_TOKENS = ("sr-only", "visually-hidden", "hidden", "display: none", "display:none", "opacity: 0", "ui-file-input")
_STATIC_CATALOG_PARSE_RE = re.compile(r"(?:serde_json::from_str|json\.loads)\s*\(\s*([A-Z][A-Z0-9_]{3,})\b")
_ONCELOCK_RE = re.compile(r"\b(?:OnceLock|LazyLock|lazy_static|lru_cache|functools\.cache|@cache)\b")
_SQL_UNBOUNDED_LIKE_RE = re.compile(r"SELECT\b[^;\n]{0,120}\bWHERE\b[^;\n]{0,120}\bLIKE\s+(?:\?|\{\}|'%)", re.IGNORECASE)
_SQL_RANGE_RE = re.compile(r"(?:>=|COLLATE\s+NOCASE|FTS5)", re.IGNORECASE)
_SVG_BASE64_RASTER_RE = re.compile(r"<image\b[^>]*data:image/(?:png|jpeg|jpg|webp);base64,", re.IGNORECASE)
_CARGO_GUI_DEP_RE = re.compile(r"\b(?:tauri|eframe|egui|winit|iced|slint)\b")
_DARK_BLOCK_LIGHT_BG_RE = re.compile(
    r"(?:\[data-theme\s*=\s*[\"']dark[\"']\]|\.dark\b|\.markdown-body\b|\.doc-preview\b)[^{]{0,80}\{[^}]*\b(?:background-color|background)\s*:\s*(?:#fff\b|#ffffff\b|white\b)",
    re.IGNORECASE | re.DOTALL,
)
_DARK_TW_LIGHT_LEAK_RE = re.compile(r"\bbg-white\b(?![^\"'\n]{0,80}\bdark:bg-)")
_FAKE_CONNECT_FN_RE = re.compile(
    r"(?:async\s+)?function\s+((?:on|handle)(?:Connect|SignIn|Auth|Login|Sync)\w*)\s*\([^)]*\)\s*\{([^}]{1,450})\}"
    r"|\bconst\s+((?:on|handle)(?:Connect|SignIn|Auth|Login|Sync)\w*)\s*=\s*(?:async\s+)?\([^)]*\)\s*=>\s*\{([^}]{1,450})\}",
    re.DOTALL,
)
_REAL_BACKEND_CALL_RE = re.compile(r"\b(?:fetch|invoke|axios|requests\.|urllib\.|postMessage|oauth|signIn|openExternal|authenticate)\b")
_FAKE_STATUS_TEXT_RE = re.compile(r"[\"'](?:Connected|Signed in|Authenticated|Demo connected)[\"']")
_API_NOT_AVAILABLE_RE = re.compile(r"[\"']API method not available[\"']", re.IGNORECASE)
_GENERIC_DOWNLOAD_RE = re.compile(r"\bdownload\s*=\s*[\"'](?:converted|output|download)\.[a-z0-9]+[\"']", re.IGNORECASE)
_INLINE_SETUP_WALL_RE = re.compile(r"<ol\b[^>]*>(?:[\s\S]*?<li\b){6,}[\s\S]*?</ol>", re.IGNORECASE)
_SETUP_WALL_CUE_RE = re.compile(r"\b(?:setup|install|instructions|configure)\b", re.IGNORECASE)
_RUST_WIN_SUBSYS_RE = re.compile(r"windows_subsystem\s*=\s*\"windows\"")
_PYINSTALLER_CMD_RE = re.compile(r"\bpyinstaller\b[^\n]*", re.IGNORECASE)
_WIN_CREATE_NO_WINDOW_RE = re.compile(r"\b(?:CREATE_NO_WINDOW|creationflags)\b")
_LATEX_RENDERER_RE = re.compile(r"\b(?:katex|MathJax|InlineMath|BlockMath|renderMath|mathml)\b", re.IGNORECASE)
_RAW_LATEX_UI_RE = re.compile(
    r"(?:>|Text\s*\(\s*[\"']|label\s*=\s*[\"'])[^<\"\n]{0,120}\\\\(?:lambda|sigma|theta|alpha|beta|gamma|Delta|frac\{|sqrt\{|tau_)",
    re.IGNORECASE,
)
_RAW_LATEX_SINGLE_BS_RE = re.compile(
    r"(?:>|Text\s*\(\s*[\"'])[^<\"\n]{0,80}(?:\\lambda\b|\\sigma\b|\\theta\b|\\frac\{|\\sqrt\{|\\tau_0\b)"
)
_COMMENTED_ASSERT_RE = re.compile(r"^\s*(?:#\s*assert\s+|//\s*expect\s*\()")
_UNCONDITIONAL_SKIP_RE = re.compile(
    r"@(?:unittest\.skip|pytest\.mark\.skip)\s*\(\s*\)|(?:it|test)\.skip\s*\("
)
_README_DL_ASSET_RE = re.compile(r"releases/latest/download/([A-Za-z0-9._-]+)")
_CURL_CMD_RE = re.compile(r"\bcurl\s+([^\n|;&]+)")
_IFRAME_SRCDOC_RE = re.compile(r"<iframe\b[^>]*\bsrcDoc\s*=", re.IGNORECASE | re.DOTALL)
_IFRAME_SAFE_SANDBOX_RE = re.compile(r"""\bsandbox\s*=\s*(?:""|''|\{\s*["']{2}\s*\})""", re.IGNORECASE)


def _is_test_file(path: Path) -> bool:
    name_low = path.name.lower()
    return (
        name_low.startswith("test_")
        or name_low.endswith("_test.py")
        or ".test." in name_low
        or ".spec." in name_low
        or any(part in ("tests", "test", "__tests__", "templates", "fixtures", "rule_samples") for part in path.parts)
    )


def _check_python_patterns(
    path: Path,
    source: str,
    lines: list[str],
    suppressed_fn: Callable[[str, int | None], bool],
    violations: list[tuple[Path, int, int]],
) -> None:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return

    is_entry = path.name.lower() in _PYTHON_ENTRYPOINT_NAMES or any(
        tok in source for tok in ("webview.create_window(", "QApplication(", "QMainWindow")
    )
    if is_entry:
        for node in ast.iter_child_nodes(tree):
            mod_name = ""
            if isinstance(node, ast.Import):
                mod_name = next((al.name.split(".", 1)[0] for al in node.names if al.name.split(".", 1)[0] in HEAVY_STARTUP_MODULES), "")
            elif isinstance(node, ast.ImportFrom) and node.module:
                top_mod = node.module.split(".", 1)[0]
                if top_mod in HEAVY_STARTUP_MODULES:
                    mod_name = top_mod
            if mod_name:
                ln_txt = lines[node.lineno - 1] if node.lineno - 1 < len(lines) else ""
                if not suppressed_fn(ln_txt, 146):
                    violations.append((path, node.lineno, 146))

    has_cache = bool(_ONCELOCK_RE.search(source))
    is_gui_backend = any(tok in source for tok in ("webview", "PyQt6", "PySide6", "PyQt5"))
    for func_node in ast.walk(tree):
        if not isinstance(func_node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if not has_cache:
            for call_node in ast.walk(func_node):
                if isinstance(call_node, ast.Call) and isinstance(call_node.func, ast.Attribute):
                    if call_node.func.attr == "loads" and isinstance(call_node.func.value, ast.Name) and call_node.func.value.id == "json":
                        if call_node.args and isinstance(call_node.args[0], ast.Name) and call_node.args[0].id.isupper():
                            ln_txt = lines[call_node.lineno - 1] if call_node.lineno - 1 < len(lines) else ""
                            if not suppressed_fn(ln_txt, 147):
                                violations.append((path, call_node.lineno, 147))

        for loop_node in ast.walk(func_node):
            if not isinstance(loop_node, (ast.For, ast.AsyncFor, ast.While)):
                continue
            for call_node in ast.walk(loop_node):
                if isinstance(call_node, ast.Call) and isinstance(call_node.func, ast.Attribute):
                    target_name = call_node.func.value.id if isinstance(call_node.func.value, ast.Name) else ""
                    if (target_name == "sqlite3" and call_node.func.attr == "connect") or (
                        target_name == "subprocess" and call_node.func.attr in ("run", "Popen", "check_output")
                    ):
                        ln_txt = lines[call_node.lineno - 1] if call_node.lineno - 1 < len(lines) else ""
                        if not suppressed_fn(ln_txt, 147):
                            violations.append((path, call_node.lineno, 147))

        if is_gui_backend:
            for call_node in ast.walk(func_node):
                if isinstance(call_node, ast.Call) and isinstance(call_node.func, ast.Attribute):
                    target_name = call_node.func.value.id if isinstance(call_node.func.value, ast.Name) else ""
                    if target_name == "subprocess" and call_node.func.attr in ("run", "Popen", "check_output"):
                        has_flags = any(kw.arg == "creationflags" for kw in call_node.keywords)
                        has_win_guard = _WIN_CREATE_NO_WINDOW_RE.search(source) is not None
                        if not has_flags and not has_win_guard:
                            ln_txt = lines[call_node.lineno - 1] if call_node.lineno - 1 < len(lines) else ""
                            if not suppressed_fn(ln_txt, 152):
                                violations.append((path, call_node.lineno, 152))


def scan_prompt_pattern_file(
    path: Path,
    source: str,
    lines: list[str],
    suppressed_fn: Callable[[str, int | None], bool],
    violations: list[tuple[Path, int, int]],
) -> None:
    """Scan single source/markup/config file for prompt-history rules (146-155)."""
    if path.name in _SELF_EXEMPT_NAMES:
        return
    suf = path.suffix.lower()
    offsets = build_line_offsets(source)
    is_test = _is_test_file(path)

    def _emit(line_no: int, code: int) -> None:
        txt = lines[line_no - 1] if 0 < line_no <= len(lines) else ""
        if not suppressed_fn(txt, code):
            violations.append((path, line_no, code))

    if is_test:
        for idx, line in enumerate(lines, 1):
            if _COMMENTED_ASSERT_RE.match(line) or _UNCONDITIONAL_SKIP_RE.search(line):
                if "reason=" not in line and "skip-ok:" not in line:
                    _emit(idx, 155)
        return

    if "scripts" in path.parts:
        return

    if suf == ".py":
        _check_python_patterns(path, source, lines, suppressed_fn, violations)

    # 147: Repeated static catalog JSON parse in Rust handlers / unindexed prefix LIKE
    if suf in (".rs", ".py", ".ts", ".js"):
        if not _ONCELOCK_RE.search(source):
            for match in _STATIC_CATALOG_PARSE_RE.finditer(source):
                _emit(offset_to_lineno(offsets, match.start()), 147)
        for match in _SQL_UNBOUNDED_LIKE_RE.finditer(source):
            window = source[max(0, match.start() - 120) : min(len(source), match.end() + 180)]
            if not _SQL_RANGE_RE.search(window):
                _emit(offset_to_lineno(offsets, match.start()), 147)

    # 148: Base64 raster image inside SVG, or GUI Cargo binary missing LTO/strip
    if suf == ".svg":
        for match in _SVG_BASE64_RASTER_RE.finditer(source):
            _emit(offset_to_lineno(offsets, match.start()), 148)
    elif path.name == "Cargo.toml" and _CARGO_GUI_DEP_RE.search(source) and "[[bin]]" in source:
        has_release = "[profile.release]" in source
        if not has_release or ("lto" not in source and "strip" not in source):
            _emit(1, 148)

    # 149: Raw unstyled native file input
    if suf in (".html", ".htm", ".jsx", ".tsx", ".vue", ".svelte"):
        for match in _RAW_FILE_INPUT_RE.finditer(source):
            window = source[max(0, match.start() - 120) : min(len(source), match.end() + 120)]
            if not any(tok in window for tok in _HIDDEN_INPUT_TOKENS):
                _emit(offset_to_lineno(offsets, match.start()), 149)

    # 150: Dark-mode white leak or fixed bottom bar without scroll clearance
    if suf in (".css", ".scss", ".tsx", ".jsx"):
        for match in _DARK_BLOCK_LIGHT_BG_RE.finditer(source):
            _emit(offset_to_lineno(offsets, match.start()), 150)
        if suf in (".tsx", ".jsx") and ("data-theme" in source or "dark:" in source):
            for match in _DARK_TW_LIGHT_LEAK_RE.finditer(source):
                _emit(offset_to_lineno(offsets, match.start()), 150)
        if suf in (".css", ".scss") and re.search(r"position\s*:\s*fixed[^}]{0,120}bottom\s*:\s*0", source, re.DOTALL):
            if re.search(r"overflow-y\s*:\s*(?:auto|scroll)", source) and "padding-bottom" not in source:
                _emit(1, 150)

    # 151: Fake connection stubs, hardcoded generic download names, inline setup instruction walls
    if suf in (".js", ".jsx", ".ts", ".tsx", ".html", ".htm"):
        for match in _IFRAME_SRCDOC_RE.finditer(source):
            tag_end = source.find(">", match.start())
            tag_text = source[match.start() : (tag_end + 1 if tag_end != -1 else match.end() + 120)]
            if not _IFRAME_SAFE_SANDBOX_RE.search(tag_text) or "allow-scripts" in tag_text.lower():
                _emit(offset_to_lineno(offsets, match.start()), 92)
        for match in _API_NOT_AVAILABLE_RE.finditer(source):
            _emit(offset_to_lineno(offsets, match.start()), 151)
        for match in _GENERIC_DOWNLOAD_RE.finditer(source):
            _emit(offset_to_lineno(offsets, match.start()), 151)
        for match in _FAKE_CONNECT_FN_RE.finditer(source):
            body = match.group(2) or match.group(4) or ""
            if _FAKE_STATUS_TEXT_RE.search(body) and not _REAL_BACKEND_CALL_RE.search(body):
                _emit(offset_to_lineno(offsets, match.start()), 151)
        for match in _INLINE_SETUP_WALL_RE.finditer(source):
            wall_ctx = source[max(0, match.start() - 180) : match.end()]
            if _SETUP_WALL_CUE_RE.search(wall_ctx) and 'role="dialog"' not in wall_ctx and "<dialog" not in wall_ctx:
                _emit(offset_to_lineno(offsets, match.start()), 151)

    # 152: Rust desktop GUI entrypoint missing windows_subsystem
    if path.name == "main.rs" and (path.parent.parent / "Cargo.toml").is_file():
        cargo_txt = (path.parent.parent / "Cargo.toml").read_text(encoding="utf-8", errors="ignore")
        if _CARGO_GUI_DEP_RE.search(cargo_txt) and not _RUST_WIN_SUBSYS_RE.search(source):
            _emit(1, 152)

    # 154: Raw LaTeX commands rendered verbatim in UI labels/cards without KaTeX/MathJax
    if suf in (".jsx", ".tsx", ".html", ".htm", ".kt", ".dart", ".vue", ".svelte") and not _LATEX_RENDERER_RE.search(source):
        for pat in (_RAW_LATEX_UI_RE, _RAW_LATEX_SINGLE_BS_RE):
            for match in pat.finditer(source):
                _emit(offset_to_lineno(offsets, match.start()), 154)

    # 155: Semicolon-stuffed AI run-on sentences in Markdown prose (outside code fences/tables)
    if suf == ".md":
        in_fence = False
        for idx, line in enumerate(lines, 1):
            stripped = line.strip()
            if stripped.startswith("```"):
                in_fence = not in_fence
                continue
            if in_fence or stripped.startswith("|") or stripped.startswith("#"):
                continue
            cleaned_line = re.sub(r"`[^`]*`|https?://\S+|\([^)]*\)", "", stripped)
            if cleaned_line.count(";") >= 2:
                _emit(idx, 155)


def detect_ci_and_platform_drift(
    root: Path,
    single_os: str,
    no_qa: Callable[[Path, int, int], bool],
    violations: list[tuple[Path, int, int]],
) -> None:
    """Audit CI workflows, screenshot test gating, Windows packaging flags, and README links (Rules 148, 149, 152, 153)."""
    ci_path = root / ".github" / "workflows" / "ci.yml"
    if not ci_path.is_file():
        return
    ci_text = ci_path.read_text(encoding="utf-8", errors="ignore")
    ci_lines = ci_text.splitlines()
    offsets = build_line_offsets(ci_text)

    def _emit_ci(line_no: int, code: int) -> None:
        if not no_qa(ci_path, line_no, code):
            violations.append((ci_path, line_no, code))

    # 149: Repos shipping Playwright or Android UI tests should verify UI layout/screenshots in CI
    pkg_path = root / "package.json"
    fe_pkg_path = root / "frontend" / "package.json"
    has_ui_suite = (
        (pkg_path.is_file() and "playwright" in pkg_path.read_text(encoding="utf-8", errors="ignore"))
        or (fe_pkg_path.is_file() and "playwright" in fe_pkg_path.read_text(encoding="utf-8", errors="ignore"))
    )
    if has_ui_suite and not any(tok in ci_text.lower() for tok in ("playwright", "capture_screenshots", "ui audit")):
        _emit_ci(1, 149)

    # 152 & 148: PyInstaller commands must suppress console window on GUI apps and trim bloat modules
    for match in _PYINSTALLER_CMD_RE.finditer(ci_text):
        cmd_str = match.group(0)
        lineno = offset_to_lineno(offsets, match.start())
        if ("gui" in cmd_str.lower() or "app" in cmd_str.lower()) and not any(tok in cmd_str for tok in ("--windowed", "--noconsole", "-w ")):
            _emit_ci(lineno, 152)
        if "--exclude-module" not in cmd_str and "--spec" not in cmd_str:
            _emit_ci(lineno, 148)

    # 153: configure-pages missing enablement: true
    if "configure-pages" in ci_text:
        idx = ci_text.index("configure-pages")
        block = ci_text[idx : min(len(ci_text), idx + 220)]
        if "enablement: true" not in block and 'enablement: "true"' not in block:
            _emit_ci(offset_to_lineno(offsets, idx), 153)

    # 153: release job gated strictly on refs/tags/v* instead of also building on main
    if "action-gh-release" in ci_text:
        for lineno, line in enumerate(ci_lines, 1):
            indent = len(line) - len(line.lstrip())
            if indent <= 4 and line.lstrip().startswith("if:") and "refs/tags/" in line and "refs/heads/main" not in line:
                _emit_ci(lineno, 153)

    # 153: curl calls missing -f / --fail
    for match in _CURL_CMD_RE.finditer(ci_text):
        flags_part = match.group(1)
        if "--fail" not in flags_part and not re.search(r"-[A-Za-z]*f", flags_part):
            _emit_ci(offset_to_lineno(offsets, match.start()), 153)

    # 153: Single-OS repository must not ship incompatible OS/Android build jobs
    if single_os == "windows":
        for match in re.finditer(r"\b(?:macos-latest|assembleRelease|assembleDebug)\b", ci_text):
            _emit_ci(offset_to_lineno(offsets, match.start()), 153)

    # 153: README latest/download/<filename> parity against workflow
    readme_path = root / "README.md"
    if readme_path.is_file():
        readme_txt = readme_path.read_text(encoding="utf-8", errors="ignore")
        for match in _README_DL_ASSET_RE.finditer(readme_txt):
            asset_name = match.group(1)
            stem_prefix = asset_name.rsplit(".", 1)[0].split("-")[0]
            if asset_name not in ci_text and stem_prefix not in ci_text:
                if not no_qa(readme_path, offset_to_lineno(build_line_offsets(readme_txt), match.start()), 153):
                    violations.append((readme_path, offset_to_lineno(build_line_offsets(readme_txt), match.start()), 153))
