"""UI verification engine coordinating static inspection and evidence auditing."""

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
from adt.linter.ui_static_audit import _audit_additional_static_ui, _audit_blocking_slots, _audit_test_assertions, _audit_tooltip_registry, _contrast_ratio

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


def _iter_valid_ui_files(root: Path, files: list[Path] | None) -> list[Path]:
    if files is not None:
        return [p for p in files if _is_valid_ui_file(p)]
    collected: list[Path] = []
    if not root.is_dir():
        return collected
    for cur_root, dirs, filenames in os.walk(root):
        dirs[:] = [d for d in dirs if d not in EXCLUDED_PARTS and d != "templates" and d != "ui_adapters"]
        base = Path(cur_root)
        for fname in filenames:
            cand = base / fname
            if _is_valid_ui_file(cand):
                collected.append(cand)
    return collected


def _is_valid_ui_file(fpath: Path) -> bool:
    if fpath.name in LINTER_INTERNAL_FILES:
        return False
    if fpath.suffix in (".pyc", ".pyo", ".pyd", ".json", ".txt", ".md"):
        return False
    if "ui_adapters" in fpath.parts or "templates" in fpath.parts:
        return False
    return EXCLUDED_PARTS.isdisjoint(fpath.parts)


def _is_suppressed(line: str, code: int) -> bool:
    return suppressed(line, code)


def _adapters_for_file(fpath: Path, source: str, adapters: list[UiAdapter]) -> list[UiAdapter]:
    name_low = fpath.name.lower()
    if (
        name_low.startswith("test_")
        or ".test." in name_low
        or ".spec." in name_low
        or name_low.endswith(("_test.go", "_test.rs"))
        or any(part in ("tests", "test", "__tests__") for part in fpath.parts)
    ):
        return []
    matched: list[UiAdapter] = []
    suffix = fpath.suffix.lower()
    for ad in adapters:
        if suffix not in ad.extensions:
            continue
        if suffix == ".py":
            if ad.name == "pyqt" and any(pkg in source for pkg in ("PyQt5", "PyQt6", "PySide2", "PySide6")):
                matched.append(ad)
            elif ad.name == "tkinter" and ("import tkinter" in source or "from tkinter" in source):
                matched.append(ad)
            elif ad.name == "wxpython" and ("import wx" in source or "from wx" in source):
                matched.append(ad)
            elif ad.name == "textual" and ("import textual" in source or "from textual" in source):
                matched.append(ad)
            elif ad.name == "kivy" and ("import kivy" in source or "from kivy" in source):
                matched.append(ad)
            elif ad.name == "pywebview" and ("import webview" in source or "from webview" in source):
                matched.append(ad)
        elif ad.name == "cpp_gui":
            if is_cpp_gui_source(fpath, source):
                matched.append(ad)
        elif ad.name == "rust_gui":
            if is_rust_gui_source(fpath, source):
                matched.append(ad)
        elif ad.name == "tauri" and suffix == ".rs":
            if "tauri::" in source:
                matched.append(ad)
        else:
            matched.append(ad)
    return matched


def _resolve_adapters(root: Path, config: UiConfig | object) -> list[UiAdapter]:
    frameworks = getattr(config, "frameworks", None) or getattr(config, "ui_frameworks", None)
    if frameworks:
        selected: list[UiAdapter] = []
        for name in frameworks:
            adapter = get_adapter(name)
            if adapter is not None:
                selected.append(adapter)
        if selected:
            return _deduplicate_web_wrappers(selected)
    return detect_adapters(root) or _deduplicate_web_wrappers(get_all_adapters())


def build_manifest(
    root: Path,
    config: UiConfig,
    files: list[Path] | None = None,
    adapters: list[UiAdapter] | None = None,
) -> UiManifest:
    manifest = UiManifest()
    active_adapters = adapters if adapters is not None else _resolve_adapters(root, config)
    target_files = _iter_valid_ui_files(root, files)

    for fpath in target_files:
        try:
            source = fpath.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        matching_adapters = _adapters_for_file(fpath, source, active_adapters)
        if not matching_adapters:
            continue

        for ad in matching_adapters:
            facts = ad.extract(fpath, source)
            manifest.controls.extend(facts.controls)
            manifest.screens.extend(facts.screens)
            manifest.tooltips.extend(facts.tooltips)

    return manifest


def evaluate_static_rules(
    root: Path,
    manifest: UiManifest,
    config: UiConfig,
    files: list[Path] | None = None,
    adapters: list[UiAdapter] | None = None,
    skip_adapter_sites: bool = False,
) -> list[tuple[Path, int, int]]:
    violations: list[tuple[Path, int, int]] = []
    active_adapters = adapters if adapters is not None else _resolve_adapters(root, config)
    target_files = _iter_valid_ui_files(root, files)

    # 1. Rule 46: Stable ID check
    screen_ids: dict[str, set[str]] = {}
    for ctrl in manifest.controls:
        if config.is_waived(ctrl.id):
            continue
        ctrl_path = Path(ctrl.file)
        if not config.matches_id_pattern(ctrl.id):
            violations.append((ctrl_path, ctrl.line, 46))
        # Duplicate ID within same screen
        seen = screen_ids.setdefault(ctrl.screen, set())
        if ctrl.id in seen:
            violations.append((ctrl_path, ctrl.line, 46))
        seen.add(ctrl.id)

    # 2. Rule 52: Tooltip registry hygiene
    if config.tooltips_registry:
        reg_path = root / config.tooltips_registry
        if reg_path.is_file():
            _audit_tooltip_registry(reg_path, manifest, violations)

    static_methods = (
        "tooltip_literal_sites",
        "layout_hazards",
        "design_token_sites",
        "keyboard_operability_sites",
        "precision_hazards",
        "missing_tooltip_sites",
    )

    # 3. File-level AST and pattern checks
    for fpath in target_files:
        try:
            rel_str = fpath.relative_to(root).as_posix()
        except ValueError:
            rel_str = fpath.as_posix()
        is_ui_test = any(
            fnmatch(rel_str, g) or fnmatch(fpath.as_posix(), g) or fnmatch(fpath.as_posix(), f"*/{g}")
            for g in config.ui_globs
        )
        try:
            source = fpath.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue

        matching_adapters = _adapters_for_file(fpath, source, active_adapters)
        if not is_ui_test and not matching_adapters:
            continue

        lines = source.splitlines()

        # Rule 48: Test bypasses in UI tests
        if is_ui_test:
            for ad in active_adapters:
                for bp in ad.test_bypass_patterns():
                    rx = _BYPASS_RE_CACHE.get(bp.pattern)
                    if rx is None:
                        rx = re.compile(bp.pattern)
                        _BYPASS_RE_CACHE[bp.pattern] = rx
                    for idx, line in enumerate(lines, 1):
                        if rx.search(line):
                            violations.append((fpath, idx, 48))

            # Rule 49: Assertions after interaction
            _audit_test_assertions(fpath, source, violations)

        # Adapter static sites (Rules 23, 28, 31, 33, 34, 35, 54, 58, 64, 80-90)
        if not skip_adapter_sites:
            for ad in matching_adapters:
                for method_name in static_methods:
                    fn = getattr(ad, method_name, None)
                    if fn is not None:
                        for site in fn(fpath, source):
                            violations.append((site.file, site.line, site.code))

        # Rule 61: Raw exception display
        for idx, line in enumerate(lines, 1):
            if RAW_EXCEPTION_RE.search(line):
                violations.append((fpath, idx, 61))
            if CONCAT_MSG_RE.search(line):
                violations.append((fpath, idx, 60))

        # Rule 62: Blocking calls in UI slots
        _audit_blocking_slots(fpath, source, violations)

        # Rule 55, 56, 57, 68, 75: Additional static UI accessibility and styling checks
        _audit_additional_static_ui(fpath, source, lines, violations)

        # Rules 116-145: UI craft, motion physics, UX laws, and anti-AI-slop rules
        scan_ui_craft_file(
            fpath,
            source,
            lines,
            violations,
            lambda ln, cd, _suf=fpath.suffix.lower(): suppressed(ln, cd, suffix=_suf),
        )

        # Rule 67: Destructive actions without confirmation
        suf_low = fpath.suffix.lower()
        name_low = fpath.name.lower()
        is_style_or_test = (
            suf_low in (".css", ".scss", ".sass", ".less", ".pcss", ".tcss")
            or name_low.startswith("test_")
            or ".test." in name_low
            or ".spec." in name_low
            or "tests" in fpath.parts
        )
        if not is_style_or_test:
            for idx, line in enumerate(lines, 1):
                stripped = line.lstrip()
                if stripped.startswith(("#", "//", "/*", "*", "<!--")):
                    continue
                if DESTRUCTIVE_NAME_RE.search(line) and ("button" in line.lower() or "action" in line.lower()):
                    window = "\n".join(lines[max(0, idx - 2) : min(len(lines), idx + 8)])
                    if not DESTRUCTIVE_CONFIRM_RE.search(window):
                        violations.append((fpath, idx, 67))

    # Rule 78: Bridge mismatch
    for ad in active_adapters:
        if hasattr(ad, "bridge_mismatch_sites"):
            for site in getattr(ad, "bridge_mismatch_sites")(root):
                violations.append((site.file, site.line, site.code))

    filtered_violations: list[tuple[Path, int, int]] = []
    seen_out: set[tuple[str, int, int]] = set()
    file_lines_cache: dict[Path, list[str]] = {}
    for fpath, lineno, code in violations:
        if fpath not in file_lines_cache:
            try:
                file_lines_cache[fpath] = fpath.read_text(encoding="utf-8", errors="ignore").splitlines()
            except OSError:
                file_lines_cache[fpath] = []
        flines = file_lines_cache[fpath]
        suf = fpath.suffix.lower()
        first_line = flines[0] if flines else ""
        line_txt = flines[lineno - 1] if 0 < lineno <= len(flines) else ""
        if suppressed(first_line, code, suffix=suf) or suppressed(line_txt, code, suffix=suf):
            continue
        key = (str(fpath), lineno, code)
        if key not in seen_out:
            seen_out.add(key)
            filtered_violations.append((fpath, lineno, code))

    return filtered_violations


def evaluate_evidence_rules(
    root: Path,
    manifest: UiManifest,
    evidence: UiEvidence | None,
    config: UiConfig,
) -> list[tuple[Path, int, int]]:
    violations: list[tuple[Path, int, int]] = []

    if not manifest.controls and not manifest.screens:
        return violations

    if evidence is None:
        # Rule 47: project-level violation if UI present but no evidence
        default_file = Path(manifest.controls[0].file) if manifest.controls else root / "ui_evidence.json"
        violations.append((default_file, 1, 47))
        return violations

    recorded_controls = {i.control_id for i in evidence.interactions if i.trusted}
    disabled_recorded = {i.control_id for i in evidence.interactions if i.trusted and i.control_state == "disabled"}
    enabled_recorded = {i.control_id for i in evidence.interactions if i.trusted and i.control_state == "enabled"}

    # Rule 47: Control never pressed with real input
    for ctrl in manifest.controls:
        if config.is_waived(ctrl.id):
            continue
        if ".dyn_" in ctrl.id:
            dyn_prefix = ctrl.id.split(".dyn_", 1)[0] + "."
            if any(rec.startswith(dyn_prefix) for rec in recorded_controls):
                continue
        if ctrl.id not in recorded_controls:
            violations.append((Path(ctrl.file), ctrl.line, 47))

    # Rule 50: can_disable controls must exercise both states
    for ctrl in manifest.controls:
        if ctrl.can_disable and not config.is_waived(ctrl.id):
            if ".dyn_" in ctrl.id:
                dyn_prefix = ctrl.id.split(".dyn_", 1)[0] + "."
                if any(rec.startswith(dyn_prefix) for rec in disabled_recorded) or any(
                    rec.startswith(dyn_prefix) for rec in enabled_recorded
                ):
                    continue
            if ctrl.id not in disabled_recorded or ctrl.id not in enabled_recorded:
                violations.append((Path(ctrl.file), ctrl.line, 50))

    controls_by_id = {c.id: c for c in manifest.controls}
    controls_by_screen: dict[str, list] = {}
    for c in manifest.controls:
        controls_by_screen.setdefault(c.screen, []).append(c)
    screens_by_id = {s.id: s for s in manifest.screens}

    # Rule 51: Combination coverage
    for screen in manifest.screens:
        screen_controls = controls_by_screen.get(screen.id, [])
        missing, _, _ = verify_screen_combinations(
            screen,
            screen_controls,
            evidence,
            config.exhaustive_state_max,
            config.ordered_triples_max_actions,
            config.max_cases_per_context,
            config.seed,
        )
        if missing:
            violations.append((Path(screen.file), screen.line, 51))

    # Rule 53: Layout findings
    for finding in evidence.layout_findings:
        target_ctrl = next((controls_by_id[eid] for eid in finding.element_ids if eid in controls_by_id), None)
        f_path = Path(target_ctrl.file) if target_ctrl else root / "ui_evidence.json"
        f_line = target_ctrl.line if target_ctrl else 1
        violations.append((f_path, f_line, 53))

    # Rule 56 / 123: Target below minimum size
    for a11y in evidence.a11y_findings:
        if a11y.type == "target_size":
            target_ctrl = controls_by_id.get(a11y.element_id)
            f_path = Path(target_ctrl.file) if target_ctrl else root / "ui_evidence.json"
            f_line = target_ctrl.line if target_ctrl else 1
            violations.append((f_path, f_line, 56))
            violations.append((f_path, f_line, 123))

    # Rule 71 / 125: Latency budget violations (> 100ms frame / > 400ms Doherty threshold)
    for sample in evidence.latency_samples:
        if sample.latency_ms > 100.0:
            target_ctrl = controls_by_id.get(sample.control_id)
            f_path = Path(target_ctrl.file) if target_ctrl else root / "ui_evidence.json"
            f_line = target_ctrl.line if target_ctrl else 1
            violations.append((f_path, f_line, 71))
        if sample.latency_ms > 400.0:
            target_ctrl = controls_by_id.get(sample.control_id)
            f_path = Path(target_ctrl.file) if target_ctrl else root / "ui_evidence.json"
            f_line = target_ctrl.line if target_ctrl else 1
            violations.append((f_path, f_line, 125))

    # Rule 72: Memory leak probes
    for probe in evidence.leak_probes:
        if probe.final_count > probe.baseline_count:
            screen = screens_by_id.get(probe.screen_id)
            f_path = Path(screen.file) if screen else root / "ui_evidence.json"
            f_line = screen.line if screen else 1
            violations.append((f_path, f_line, 72))

    return violations


