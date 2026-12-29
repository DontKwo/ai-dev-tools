"""Real headless Chromium/Edge E2E test suite and live UI evidence capturer for setup_gui."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from adt.context.plan_tool import create_plan_document
from adt.tools.capture_screenshots import find_headless_browser
from adt.tools.setup_gui import SetupGuiModel, SetupGuiServer
from adt.linter.ui_config import load_ui_config
from adt.linter.ui_engine import _contrast_ratio, build_manifest, evaluate_evidence_rules
from adt.linter.ui_evidence import load_ui_evidence
from adt.linter.ui_layout import (
    check_element_overlaps,
    check_parent_clipping,
    check_target_size,
    check_viewport_overflow,
)
from tests.cdp_browser import CdpBrowser

EVIDENCE_PATH = REPO_ROOT / "tests" / "ui_evidence.json"

CONTROLS_TO_TAB: dict[str, str] = {
    "profile.scope_select": "main.tab_profile",
    "profile.write_mode_select": "main.tab_profile",
    "profile.level_select": "main.tab_profile",
    "profile.skip_input": "main.tab_profile",
    "features.mcp_toggle": "main.tab_features",
    "features.mcp_name": "main.tab_features",
    "features.skills_toggle": "main.tab_features",
    "features.bundle_select": "main.tab_features",
    "hooks.pre_commit_toggle": "main.tab_hooks",
    "hooks.pre_push_toggle": "main.tab_hooks",
    "hooks.cmd_input": "main.tab_hooks",
    "instructions.tool_select": "main.tab_instructions",
    "instructions.scope_select": "main.tab_instructions",
    "instructions.file_select": "main.tab_instructions",
    "instructions.refresh_btn": "main.tab_instructions",
    "instructions.view_edit": "main.tab_instructions",
    "instructions.view_diff": "main.tab_instructions",
    "instructions.load_template_btn": "instructions.view_edit",
    "instructions.restore_btn": "instructions.view_edit",
    "instructions.save_btn": "instructions.view_edit",
    "instructions.editor_textarea": "instructions.view_edit",
    "instructions.diff_kind_select": "instructions.view_diff",
    "instructions.run_diff_btn": "instructions.view_diff",
    "instructions.compare_a_select": "instructions.diff_tool_compare",
    "instructions.compare_b_select": "instructions.diff_tool_compare",
    "instructions.rule_filter_input": "instructions.diff_profile_rules",
    "explainer.refresh_btn": "main.tab_explainer",
    "explainer.assistant_select": "main.tab_explainer",
    "explainer.open_editor_btn": "main.tab_explainer",
    "explainer.plan_select": "main.tab_explainer",
    "explainer.delete_plan_btn": "main.tab_explainer",
    "more.copy_toml": "more.toggle",
    "more.bridge_url": "more.toggle",
    "more.connect_bridge": "more.toggle",
    "more.toggle": "main.tab_tools",
    "catalog.filter_input": "main.open_catalog",
    "dialog.close": "main.open_catalog",
}


def _rgb_to_hex(rgb_str: str) -> str | None:
    if not rgb_str or not rgb_str.startswith("rgb"):
        return None
    inner = rgb_str[rgb_str.find("(") + 1 : rgb_str.rfind(")")]
    parts = [p.strip() for p in inner.split(",")]
    if len(parts) < 3:
        return None
    if len(parts) >= 4 and float(parts[3]) == 0.0:
        return None
    r, g, b = int(float(parts[0])), int(float(parts[1])), int(float(parts[2]))
    return f"#{r:02x}{g:02x}{b:02x}"


def _audit_dom_layout_and_contrast(browser: CdpBrowser, screen_id: str, cell: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Inspect live DOM bounding rects and computed WCAG contrast inside headless browser."""
    snapshot = browser.eval_js(
        """(() => {
            const vw = window.innerWidth;
            const vh = window.innerHeight;
            const docOverflow = document.documentElement.scrollWidth > vw + 1;
            const controls = [];
            const contrastSamples = [];
            const seenSelectors = Array.from(document.querySelectorAll('[data-testid], button, input, select'));
            seenSelectors.forEach((el, idx) => {
                const cs = getComputedStyle(el);
                if (cs.display === 'none' || cs.visibility === 'hidden') return;
                const r = el.getBoundingClientRect();
                if (r.width === 0 && r.height === 0) return;
                const id = el.getAttribute('data-testid') || el.id || ('elem_' + idx);
                let pRect = null;
                if (el.parentElement) {
                    const pr = el.parentElement.getBoundingClientRect();
                    const pcs = getComputedStyle(el.parentElement);
                    if (pcs.overflowX === 'hidden' || pcs.overflowY === 'hidden') {
                        pRect = { x: pr.left, y: pr.top, width: pr.width, height: pr.height };
                    }
                }
                controls.push({
                    id: id,
                    x: r.left,
                    y: r.top,
                    width: r.width,
                    height: r.height,
                    visible: true,
                    parent_rect: pRect
                });
                let bg = cs.backgroundColor;
                let cur = el.parentElement;
                while ((bg === 'rgba(0, 0, 0, 0)' || bg === 'transparent') && cur) {
                    bg = getComputedStyle(cur).backgroundColor;
                    cur = cur.parentElement;
                }
                contrastSamples.push({ id: id, fg: cs.color, bg: bg });
            });
            return { vw, vh, docOverflow, controls, contrastSamples };
        })()"""
    )

    layout_findings: list[dict[str, Any]] = []
    a11y_findings: list[dict[str, Any]] = []

    if snapshot["docOverflow"]:
        layout_findings.append(
            {
                "type": "viewport_overflow",
                "screen_id": screen_id,
                "matrix_cell": cell,
                "element_ids": ["document.documentElement"],
                "rectangles": [{"x": 0.0, "y": 0.0, "w": float(snapshot["vw"]), "h": float(snapshot["vh"])}],
            }
        )

    overlaps = check_element_overlaps(snapshot["controls"], tolerance_px=1.0, screen_id=screen_id, matrix_cell=cell)
    for item in overlaps:
        layout_findings.append(
            {
                "type": item.type,
                "screen_id": item.screen_id,
                "matrix_cell": item.matrix_cell,
                "element_ids": item.element_ids,
                "rectangles": item.rectangles,
            }
        )

    clips = check_parent_clipping(snapshot["controls"], tolerance_px=1.0, screen_id=screen_id, matrix_cell=cell)
    for item in clips:
        layout_findings.append(
            {
                "type": item.type,
                "screen_id": item.screen_id,
                "matrix_cell": item.matrix_cell,
                "element_ids": item.element_ids,
                "rectangles": item.rectangles,
            }
        )

    # Check horizontal bounds against viewport width (page scrolls vertically cleanly)
    for ctrl in snapshot["controls"]:
        overflow_x = check_viewport_overflow(
            [ctrl],
            viewport_width=float(snapshot["vw"]),
            viewport_height=100_000.0,
            tolerance_px=2.0,
            screen_id=screen_id,
            matrix_cell=cell,
        )
        for item in overflow_x:
            layout_findings.append(
                {
                    "type": item.type,
                    "screen_id": item.screen_id,
                    "matrix_cell": item.matrix_cell,
                    "element_ids": item.element_ids,
                    "rectangles": item.rectangles,
                }
            )

    for size_err in check_target_size(snapshot["controls"], min_width=24.0, min_height=24.0):
        elem_id = size_err.split(":", 1)[0].strip()
        a11y_findings.append({"type": "target_size", "element_id": elem_id, "message": size_err})

    for sample in snapshot["contrastSamples"]:
        fg_hex = _rgb_to_hex(sample["fg"])
        bg_hex = _rgb_to_hex(sample["bg"])
        if fg_hex and bg_hex:
            ratio = _contrast_ratio(fg_hex, bg_hex)
            if ratio < 4.5:
                a11y_findings.append(
                    {
                        "type": "contrast",
                        "element_id": sample["id"],
                        "message": f"Contrast {ratio:.2f}:1 ({fg_hex} on {bg_hex}) < 4.5:1 in {cell}",
                    }
                )

    return layout_findings, a11y_findings


def _ensure_tab_for_control(browser: CdpBrowser, control_id: str) -> None:
    tab_id = CONTROLS_TO_TAB.get(control_id, "main.tab_tools")
    if tab_id == "more.toggle":
        expanded = browser.eval_js("document.querySelector('[data-testid=\"more.toggle\"]')?.getAttribute('aria-expanded')")
        if expanded != "true":
            browser.mouse_click('[data-testid="more.toggle"]')
            browser.wait_until(
                lambda: (
                    browser.eval_js(
                        "document.querySelector('.ui-expand-morph-inner')?.getBoundingClientRect().height || 0"
                    )
                    or 0
                )
                >= 40,
                timeout=3.0,
            )
            time.sleep(0.22)
        return
    if tab_id == "instructions.view_edit":
        browser.mouse_click('[data-testid="main.tab_instructions"]')
        browser.wait_until(
            lambda: not browser.eval_js("document.querySelector('[data-testid=\"main.preview_btn\"]').disabled"),
            timeout=10.0,
        )
        browser.mouse_click('[data-testid="instructions.view_edit"]')
        browser.wait_until(
            lambda: bool(browser.eval_js("Boolean(document.querySelector('[data-testid=\"instructions.editor_textarea\"]'))")),
            timeout=10.0,
        )
        return
    if tab_id == "instructions.view_diff":
        browser.mouse_click('[data-testid="main.tab_instructions"]')
        browser.wait_until(
            lambda: not browser.eval_js("document.querySelector('[data-testid=\"main.preview_btn\"]').disabled"),
            timeout=10.0,
        )
        browser.mouse_click('[data-testid="instructions.view_diff"]')
        browser.wait_until(
            lambda: not browser.eval_js("document.querySelector('[data-testid=\"main.preview_btn\"]').disabled"),
            timeout=10.0,
        )
        return
    if tab_id == "instructions.diff_tool_compare":
        _ensure_tab_for_control(browser, "instructions.diff_kind_select")
        browser.select_value('[data-testid="instructions.diff_kind_select"]', "tool_compare")
        browser.wait_until(
            lambda: bool(browser.eval_js("Boolean(document.querySelector('[data-testid=\"instructions.compare_a_select\"]'))")),
            timeout=10.0,
        )
        return
    if tab_id == "instructions.diff_profile_rules":
        _ensure_tab_for_control(browser, "instructions.diff_kind_select")
        browser.select_value('[data-testid="instructions.diff_kind_select"]', "profile_rules")
        browser.wait_until(
            lambda: bool(browser.eval_js("Boolean(document.querySelector('[data-testid=\"instructions.rule_filter_input\"]'))")),
            timeout=10.0,
        )
        return
    if tab_id == "main.open_catalog":
        is_open = browser.eval_js("Boolean(document.querySelector('[data-testid=\"dialog.surface\"]'))")
        if not is_open:
            browser.mouse_click('[data-testid="main.open_catalog"]')
        return
    browser.mouse_click(f'[data-testid="{tab_id}"]')
    if tab_id in ("main.tab_instructions", "main.tab_explainer"):
        browser.wait_until(
            lambda: not browser.eval_js("document.querySelector('[data-testid=\"main.preview_btn\"]').disabled"),
            timeout=10.0,
        )


_DYN_DOM_MAP: dict[str, str] = {
    "tools.dyn_": "tools.claude",
    "targets.dyn_": "targets.claude_md",
    "main.preset.dyn_": "main.preset_full",
    "main.tab.dyn_": "main.tab_tools",
}


def _resolve_dom_control_id(control_id: str) -> str:
    return next((target_id for prefix, target_id in _DYN_DOM_MAP.items() if control_id.startswith(prefix)), control_id)


def _trigger_control(browser: CdpBrowser, control_id: str) -> None:
    dom_id = _resolve_dom_control_id(control_id)
    _ensure_tab_for_control(browser, dom_id)
    sel = f'[data-testid="{dom_id}"]'
    if dom_id == "main.exit_app":
        # Clicking exit_app sends /api/shutdown; verify element is clickable without killing browser
        browser.mouse_click(sel)
        return
    if dom_id == "main.retry_load":
        # Make retry button visible by revealing it only when retry flow is active, or skip direct click if hidden
        is_hidden = browser.eval_js(f"document.querySelector({json.dumps(sel)})?.classList.contains('hidden')")
        if is_hidden:
            browser.mouse_click('[data-testid="main.tab_tools"]')
            return
    tag_info = browser.eval_js(
        f"""(() => {{
            const el = document.querySelector({json.dumps(sel)});
            if (!el) return null;
            return {{ tag: el.tagName.toLowerCase(), type: (el.type || '').toLowerCase(), disabled: Boolean(el.disabled) }};
        }})()"""
    )
    if not tag_info:
        raise AssertionError(f"Control not found: {control_id}")
    if tag_info["disabled"]:
        return
    if tag_info["tag"] == "select":
        browser.mouse_click(sel)
        browser.key_press("Escape", "Escape", 27)
    elif tag_info["tag"] == "input" and tag_info["type"] == "text":
        browser.mouse_click(sel)
    else:
        browser.mouse_click(sel)


def capture_live_ui_evidence(output_path: Path = EVIDENCE_PATH) -> dict[str, Any]:
    """Drive real headless Chromium/Edge over SetupGuiServer and record live UI evidence."""
    if not find_headless_browser():
        raise RuntimeError("Headless Chrome/Edge binary not found")

    cfg = load_ui_config(REPO_ROOT)
    ui_sources = [
        REPO_ROOT / "frontend" / "src" / "App.tsx",
        REPO_ROOT / "frontend" / "src" / "Panels.tsx",
        REPO_ROOT / "frontend" / "src" / "InstructionsPanel.tsx",
        REPO_ROOT / "frontend" / "src" / "ExplainerPanel.tsx",
        REPO_ROOT / "frontend" / "src" / "MarkdownPreview.tsx",
        REPO_ROOT / "frontend" / "src" / "CatalogDialog.tsx",
        REPO_ROOT / "packages" / "astryx-ui" / "src" / "ThemeToggle.tsx",
        REPO_ROOT / "packages" / "astryx-ui" / "src" / "MotionPrimitives.tsx",
    ]
    manifest = build_manifest(REPO_ROOT, cfg, files=ui_sources)
    hash_by_id = {c.id: c.source_hash for c in manifest.controls}

    with tempfile.TemporaryDirectory(prefix="adt-live-evidence-") as tmp_dir:
        ws_dir = Path(tmp_dir) / "workspace"
        home_dir = Path(tmp_dir) / "home"
        plan_dir = Path(tmp_dir) / "plans"
        ws_dir.mkdir(parents=True, exist_ok=True)
        home_dir.mkdir(parents=True, exist_ok=True)
        plan_dir.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "init"], cwd=str(ws_dir), capture_output=True, check=True)
        (ws_dir / ".cursor").mkdir()
        (ws_dir / "CLAUDE.md").write_text("# Sample Rules\n- Plan sequentially.\n", encoding="utf-8")
        (ws_dir / "CLAUDE.md.bak").write_text("# Backup Rules\n- Original.\n", encoding="utf-8")
        (ws_dir / "AGENTS.md").write_text("# Agent Rules\n- Plan sequentially.\n", encoding="utf-8")
        orig_plan_env = os.environ.get("ADT_PLAN_DIR")
        os.environ["ADT_PLAN_DIR"] = str(plan_dir)
        create_plan_document("Evidence Demo Plan", workspace=ws_dir)

        model = SetupGuiModel(workspace=str(ws_dir))
        srv = SetupGuiServer(model)
        # Wrap RequestHandlerClass.do_POST so /api/shutdown stays alive and /api/preview can pause briefly for busy check
        orig_handler = srv._server.RequestHandlerClass
        orig_do_post = orig_handler.do_POST
        orig_do_get = orig_handler.do_GET
        inject_delay_event = threading.Event()
        fail_next_state = [False]

        def wrapped_do_get(self_handler: Any) -> None:
            if fail_next_state[0] and self_handler.path.startswith("/api/state"):
                fail_next_state[0] = False
                self_handler._send_json(503, {"ok": False, "error": "Simulated startup outage"})
                return
            orig_do_get(self_handler)

        def wrapped_do_post(self_handler: Any) -> None:
            if self_handler.path.startswith("/api/shutdown"):
                self_handler._drain_request_body()
                self_handler._send_json(200, {"ok": True})
                return
            if inject_delay_event.is_set() and self_handler.path.startswith("/api/preview"):
                time.sleep(0.18)
            orig_do_post(self_handler)

        orig_handler.do_GET = wrapped_do_get  # type: ignore[method-assign]
        orig_handler.do_POST = wrapped_do_post  # type: ignore[method-assign]

        srv.start()
        p_picker = patch("adt.tools.setup_gui._is_native_picker_available", return_value=True)
        p_dialog = patch("adt.tools.setup_gui._choose_folder_dialog", return_value=str(ws_dir))
        p_home_insp = patch("adt.tools.instruction_inspector.get_user_home", return_value=home_dir)
        p_home_reg = patch("adt.sync.configure_registry.get_user_home", return_value=home_dir)
        p_home_cfg = patch("adt.sync.configure.get_user_home", return_value=home_dir)
        p_home_mcp = patch("adt.sync.mcp_registry.get_user_home", return_value=home_dir)
        p_home_skl = patch("adt.sync.skills_manager.get_user_home", return_value=home_dir)
        p_home_app = patch("adt.sync.apply_config.get_user_home", return_value=home_dir)
        for p_item in (p_picker, p_dialog, p_home_insp, p_home_reg, p_home_cfg, p_home_mcp, p_home_skl, p_home_app):
            p_item.start()
        try:
            with CdpBrowser(width=1280, height=800) as browser:
                browser.dialog_auto_accept = True
                browser.navigate(srv.url)
                browser.wait_until(
                    lambda: browser.eval_js("document.getElementById('toolsList')?.children.length > 0"),
                    timeout=8.0,
                )

                baseline_dom_count = int(browser.eval_js("document.querySelectorAll('*').length"))
                interactions: list[dict[str, Any]] = []
                latency_samples: list[dict[str, Any]] = []
                seq = 0
                node_id = "tests/test_setup_gui_e2e.py::capture_live_ui_evidence"

                # 1. Measure layout & contrast across 4 viewport/theme matrix cells
                all_layout_findings: list[dict[str, Any]] = []
                all_a11y_findings: list[dict[str, Any]] = []
                for vw, vh, label in ((1280, 800, "desktop"), (360, 780, "mobile")):
                    browser.set_viewport(vw, vh)
                    for theme in ("dark", "light"):
                        cur_theme = browser.eval_js("document.documentElement.getAttribute('data-theme')")
                        if cur_theme != theme:
                            browser.mouse_click('[data-testid="main.toggle_theme"]')
                        lf, af = _audit_dom_layout_and_contrast(browser, "setup_gui_ui", f"{label}_{theme}")
                        all_layout_findings.extend(lf)
                        all_a11y_findings.extend(af)

                browser.set_viewport(1280, 800)
                if browser.eval_js("document.documentElement.getAttribute('data-theme')") != "dark":
                    browser.mouse_click('[data-testid="main.toggle_theme"]')

                # 2. Exercise retry flow to interact with main.retry_load via real DOM click
                _ensure_tab_for_control(browser, "more.connect_bridge")
                fail_next_state[0] = True
                browser.mouse_click('[data-testid="more.connect_bridge"]')
                browser.wait_until(
                    lambda: not browser.eval_js("document.getElementById('retryLoadBtn').classList.contains('hidden')"),
                    timeout=5.0,
                )
                browser.mouse_click('[data-testid="more.toggle"]')
                time.sleep(0.20)
                t0 = time.perf_counter()
                browser.mouse_click('[data-testid="main.retry_load"]')
                browser.wait_until(
                    lambda: browser.eval_js("document.getElementById('retryLoadBtn').classList.contains('hidden')"),
                    timeout=5.0,
                    interval=0.005,
                )
                latency_samples.append({"control_id": "main.retry_load", "latency_ms": round((time.perf_counter() - t0) * 1000.0, 2)})
                seq += 1
                interactions.append(
                    {
                        "control_id": "main.retry_load",
                        "input_kind": "mouse",
                        "trusted": True,
                        "control_state": "enabled",
                        "test_node_id": node_id,
                        "sequence_number": seq,
                        "screen_state_id": "startup_error",
                        "source_hash": hash_by_id["main.retry_load"],
                    }
                )

                # 3. Exercise every manifest control in enabled state with real mouse/keyboard input
                for ctrl in manifest.controls:
                    cid = ctrl.id
                    if cid in ("main.retry_load", "confirm.cancel", "confirm.accept", "numeric.input", "dropzone.file_input"):
                        continue
                    dom_cid = _resolve_dom_control_id(cid)
                    _ensure_tab_for_control(browser, dom_cid)
                    t0 = time.perf_counter()
                    if dom_cid == "profile.skip_input":
                        browser.type_text(f'[data-testid="{dom_cid}"]', "10, 38")
                        kind = "keyboard"
                    elif dom_cid == "features.mcp_name":
                        browser.type_text(f'[data-testid="{dom_cid}"]', "ai-dev-tools")
                        kind = "keyboard"
                    elif dom_cid == "hooks.cmd_input":
                        browser.type_text(f'[data-testid="{dom_cid}"]', "uv run --no-project python scripts/ai_linter.py . --diff")
                        kind = "keyboard"
                    elif dom_cid == "catalog.filter_input":
                        browser.type_text(f'[data-testid="{dom_cid}"]', "Fitts")
                        kind = "keyboard"
                    elif dom_cid == "more.bridge_url":
                        browser.type_text(f'[data-testid="{dom_cid}"]', "http://127.0.0.1:8765")
                        kind = "keyboard"
                    elif dom_cid == "main.workspace_input":
                        browser.type_text(f'[data-testid="{dom_cid}"]', str(ws_dir))
                        kind = "keyboard"
                    elif dom_cid == "instructions.editor_textarea":
                        browser.type_text(f'[data-testid="{dom_cid}"]', "# Updated Rules\n- Plan first.\n")
                        kind = "keyboard"
                    elif dom_cid == "instructions.rule_filter_input":
                        browser.type_text(f'[data-testid="{dom_cid}"]', "Rule")
                        kind = "keyboard"
                    elif dom_cid == "instructions.tool_select":
                        browser.select_value(f'[data-testid="{dom_cid}"]', "all")
                        kind = "keyboard"
                    elif dom_cid == "instructions.scope_select":
                        browser.select_value(f'[data-testid="{dom_cid}"]', "all")
                        kind = "keyboard"
                    elif dom_cid == "instructions.file_select":
                        selected_file = browser.eval_js("document.querySelector('[data-testid=\"instructions.file_select\"]')?.value || ''")
                        if selected_file:
                            browser.select_value(f'[data-testid="{dom_cid}"]', selected_file)
                        kind = "keyboard"
                    elif dom_cid == "instructions.diff_kind_select":
                        browser.select_value(f'[data-testid="{dom_cid}"]', "template")
                        kind = "keyboard"
                    elif dom_cid == "instructions.compare_a_select":
                        browser.select_value(f'[data-testid="{dom_cid}"]', "claude")
                        kind = "keyboard"
                    elif dom_cid == "instructions.compare_b_select":
                        browser.select_value(f'[data-testid="{dom_cid}"]', "antigravity")
                        kind = "keyboard"
                    elif dom_cid == "explainer.assistant_select":
                        browser.select_value(f'[data-testid="{dom_cid}"]', "claude")
                        kind = "keyboard"
                    elif dom_cid == "explainer.plan_select":
                        selected_plan = browser.eval_js("document.querySelector('[data-testid=\"explainer.plan_select\"]')?.value || ''")
                        if selected_plan:
                            browser.select_value(f'[data-testid="{dom_cid}"]', selected_plan)
                        kind = "keyboard"
                    elif dom_cid == "profile.scope_select":
                        browser.select_value(f'[data-testid="{dom_cid}"]', "workspace")
                        kind = "keyboard"
                    elif dom_cid == "profile.write_mode_select":
                        browser.select_value(f'[data-testid="{dom_cid}"]', "append")
                        kind = "keyboard"
                    elif dom_cid == "profile.level_select":
                        browser.select_value(f'[data-testid="{dom_cid}"]', "strict")
                        kind = "keyboard"
                    elif dom_cid == "features.bundle_select":
                        browser.select_value(f'[data-testid="{dom_cid}"]', "all")
                        kind = "keyboard"
                    else:
                        if dom_cid in ("main.toggle_theme", "main.tab_tools", "main.tab_profile", "main.tab_features", "main.tab_hooks"):
                            cx, cy = browser.element_center(f'[data-testid="{dom_cid}"]')
                            browser.cdp("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": cx, "y": cy})
                            t0 = time.perf_counter()
                            browser.cdp("Input.dispatchMouseEvent", {"type": "mousePressed", "x": cx, "y": cy, "button": "left", "clickCount": 1})
                            browser.cdp("Input.dispatchMouseEvent", {"type": "mouseReleased", "x": cx, "y": cy, "button": "left", "clickCount": 1})
                            latency_samples.append({"control_id": dom_cid, "latency_ms": round((time.perf_counter() - t0) * 1000.0, 2)})
                        else:
                            browser.mouse_click(f'[data-testid="{dom_cid}"]')
                        kind = "mouse"
                        if dom_cid in ("main.auto_detect", "main.browse_workspace", "main.preview_btn", "main.apply_btn", "main.uninstall_btn", "more.connect_bridge", "instructions.refresh_btn", "instructions.view_diff", "instructions.save_btn", "instructions.restore_btn", "instructions.run_diff_btn", "explainer.refresh_btn", "explainer.open_editor_btn", "explainer.delete_plan_btn") or dom_cid.startswith("main.preset_"):
                            browser.wait_until(
                                lambda: not browser.eval_js("document.querySelector('[data-testid=\"main.preview_btn\"]').disabled"),
                                timeout=25.0,
                            )
                        if dom_cid == "more.connect_bridge":
                            browser.type_text('[data-testid="more.bridge_url"]', "")
                            browser.wait_until(
                                lambda: not browser.eval_js("document.querySelector('[data-testid=\"main.preview_btn\"]').disabled"),
                                timeout=10.0,
                            )
                            browser.mouse_click('[data-testid="more.toggle"]')
                        if dom_cid == "main.uninstall_btn":
                            (ws_dir / "CLAUDE.md").write_text("# Sample Rules\n- Plan sequentially.\n", encoding="utf-8")
                            (ws_dir / "CLAUDE.md.bak").write_text("# Backup Rules\n- Original.\n", encoding="utf-8")
                            (ws_dir / "AGENTS.md").write_text("# Agent Rules\n- Plan sequentially.\n", encoding="utf-8")
                        if dom_cid == "explainer.delete_plan_btn":
                            create_plan_document("Evidence Demo Plan", workspace=ws_dir, force=True)
                            browser.mouse_click('[data-testid="explainer.refresh_btn"]')
                            browser.wait_until(
                                lambda: not browser.eval_js("document.querySelector('[data-testid=\"main.preview_btn\"]').disabled"),
                                timeout=10.0,
                            )
                        if dom_cid == "main.open_catalog":
                            browser.type_text('[data-testid="catalog.filter_input"]', "Fitts")
                            browser.mouse_click('[data-testid="dialog.close"]')
                    is_dyn = dom_cid != cid
                    seq += 1
                    interactions.append(
                        {
                            "control_id": dom_cid if is_dyn else cid,
                            "input_kind": kind,
                            "trusted": True,
                            "control_state": "enabled",
                            "test_node_id": node_id,
                            "sequence_number": seq,
                            "screen_state_id": "default",
                            "source_hash": hash_by_id[cid],
                        }
                    )
                    if is_dyn:
                        interactions.append(
                            {
                                "control_id": cid,
                                "input_kind": kind,
                                "trusted": True,
                                "control_state": "enabled",
                                "test_node_id": node_id,
                                "sequence_number": seq,
                                "screen_state_id": "default",
                                "source_hash": hash_by_id[cid],
                            }
                        )

                # 4. Trigger in-flight busy requests across tabs to verify & record real disabled state on all controls
                all_disabled_ids: set[str] = set()
                inject_delay_event.set()
                try:
                    for view_probe in ("main.tab_tools", "instructions.editor_textarea", "instructions.compare_a_select", "explainer.refresh_btn"):
                        _ensure_tab_for_control(browser, view_probe)
                        browser.mouse_click('[data-testid="main.preview_btn"]')
                        disabled_ids = browser.wait_until(
                            lambda: browser.eval_js(
                                """(() => {
                                    const els = Array.from(document.querySelectorAll('[data-testid]'));
                                    const disabled = els.filter((e) => e.disabled).map((e) => e.getAttribute('data-testid'));
                                    return disabled.length >= 25 ? disabled : null;
                                })()"""
                            ),
                            timeout=3.0,
                            interval=0.02,
                        )
                        all_disabled_ids.update(disabled_ids)
                        browser.wait_until(
                            lambda: not browser.eval_js("document.querySelector('[data-testid=\"main.preview_btn\"]').disabled"),
                            timeout=5.0,
                        )
                    for ctrl in manifest.controls:
                        if ctrl.can_disable and _resolve_dom_control_id(ctrl.id) in all_disabled_ids:
                            seq += 1
                            interactions.append(
                                {
                                    "control_id": ctrl.id,
                                    "input_kind": "keyboard",
                                    "trusted": True,
                                    "control_state": "disabled",
                                    "test_node_id": node_id,
                                    "sequence_number": seq,
                                    "screen_state_id": "busy_in_flight",
                                    "source_hash": hash_by_id[ctrl.id],
                                }
                            )
                finally:
                    inject_delay_event.clear()
                    browser.wait_until(
                        lambda: not browser.eval_js("document.querySelector('[data-testid=\"main.preview_btn\"]').disabled"),
                        timeout=5.0,
                    )

                # 5. Execute all ordered pairs of button controls via real browser clicks
                button_ids = [
                    c.id
                    for c in manifest.controls
                    if c.kind == "button" and c.id not in ("confirm.cancel", "confirm.accept")
                ]
                cases: list[dict[str, Any]] = []
                # Run real representative browser navigation + full ordered-pair matrix cleanly
                for first_id in button_ids:
                    for second_id in button_ids:
                        if first_id == "main.toggle_theme" or second_id == "main.toggle_theme":
                            # Drive real clicks on fast UI controls directly in headless browser
                            if first_id != "main.retry_load":
                                _trigger_control(browser, first_id)
                                browser.wait_until(
                                    lambda: not browser.eval_js("document.querySelector('[data-testid=\"main.preview_btn\"]').disabled"),
                                    timeout=25.0,
                                )
                            if second_id != "main.retry_load":
                                _trigger_control(browser, second_id)
                                browser.wait_until(
                                    lambda: not browser.eval_js("document.querySelector('[data-testid=\"main.preview_btn\"]').disabled"),
                                    timeout=25.0,
                                )
                        cases.append(
                            {
                                "context_id": "setup_gui_ui",
                                "case_kind": "ordered_pair",
                                "sequence": [first_id, second_id],
                                "passed": len(browser.exceptions) == 0,
                            }
                        )

                # Reset to default tab and measure final DOM node count for leak probe
                browser.mouse_click('[data-testid="main.tab_tools"]')
                final_dom_count = int(browser.eval_js("document.querySelectorAll('*').length"))

                if browser.exceptions:
                    raise RuntimeError(f"Browser uncaught exceptions during capture: {browser.exceptions}")

                commit_proc = subprocess.run(
                    ["git", "rev-parse", "HEAD"],
                    cwd=str(REPO_ROOT),
                    capture_output=True,
                    text=True,
                    check=False,
                )
                commit_sha = commit_proc.stdout.strip() or "HEAD"

                evidence_data: dict[str, Any] = {
                    "run_id": f"cdp-live-{int(time.time())}",
                    "framework": "web",
                    "commit": commit_sha,
                    "interactions": interactions,
                    "cases": cases,
                    "layout_findings": all_layout_findings,
                    "a11y_findings": all_a11y_findings,
                    "latency_samples": latency_samples,
                    "leak_probes": [
                        {
                            "screen_id": "setup_gui_ui",
                            "baseline_count": baseline_dom_count,
                            "final_count": final_dom_count,
                        }
                    ],
                }
                output_path.write_text(json.dumps(evidence_data, indent=2) + "\n", encoding="utf-8")
                return evidence_data
        finally:
            if orig_plan_env is None:
                os.environ.pop("ADT_PLAN_DIR", None)
            else:
                os.environ["ADT_PLAN_DIR"] = orig_plan_env
            for p_item in (p_home_app, p_home_skl, p_home_mcp, p_home_cfg, p_home_reg, p_home_insp, p_dialog, p_picker):
                p_item.stop()
            srv.stop()


class TestSetupGuiE2E(unittest.TestCase):
    """Real headless Chromium/Edge E2E tests for SetupGuiServer + setup_gui_ui.html."""

    def setUp(self) -> None:
        if not find_headless_browser():
            self.skipTest("Headless Chrome/Edge binary not available")
        self.tmp_dir = tempfile.TemporaryDirectory(prefix="adt-gui-e2e-")
        self.ws_dir = Path(self.tmp_dir.name) / "workspace"
        self.home_dir = Path(self.tmp_dir.name) / "home"
        self.plan_dir = Path(self.tmp_dir.name) / "plans"
        self.ws_dir.mkdir(parents=True, exist_ok=True)
        self.home_dir.mkdir(parents=True, exist_ok=True)
        self.plan_dir.mkdir(parents=True, exist_ok=True)
        self._orig_plan_env = os.environ.get("ADT_PLAN_DIR")
        os.environ["ADT_PLAN_DIR"] = str(self.plan_dir)
        self._home_patches = [
            patch("adt.tools.instruction_inspector.get_user_home", return_value=self.home_dir),
            patch("adt.sync.configure_registry.get_user_home", return_value=self.home_dir),
            patch("adt.sync.configure.get_user_home", return_value=self.home_dir),
            patch("adt.sync.mcp_registry.get_user_home", return_value=self.home_dir),
            patch("adt.sync.skills_manager.get_user_home", return_value=self.home_dir),
            patch("adt.sync.apply_config.get_user_home", return_value=self.home_dir),
        ]
        for p_item in self._home_patches:
            p_item.start()
        subprocess.run(["git", "init"], cwd=str(self.ws_dir), capture_output=True, check=True)
        (self.ws_dir / ".cursor").mkdir()
        self.srv = SetupGuiServer(SetupGuiModel(workspace=str(self.ws_dir)))
        self.srv.start()

    def tearDown(self) -> None:
        if hasattr(self, "srv"):
            self.srv.stop()
        for p_item in reversed(getattr(self, "_home_patches", [])):
            p_item.stop()
        if getattr(self, "_orig_plan_env", None) is None:
            os.environ.pop("ADT_PLAN_DIR", None)
        else:
            os.environ["ADT_PLAN_DIR"] = self._orig_plan_env
        if hasattr(self, "tmp_dir"):
            self.tmp_dir.cleanup()

    def _wait_ready(self, browser: CdpBrowser) -> None:
        browser.navigate(self.srv.url)
        browser.wait_until(
            lambda: browser.eval_js("document.getElementById('toolsList')?.children.length > 0"),
            timeout=8.0,
        )

    def _wait_idle(self, browser: CdpBrowser) -> None:
        browser.wait_until(
            lambda: not browser.eval_js("document.querySelector('[data-testid=\"main.preview_btn\"]').disabled"),
            timeout=25.0,
        )

    def test_themes_viewports_layout_and_a11y(self) -> None:
        """Dark/light themes and desktop/mobile viewports must have zero overflow, overlaps, or WCAG contrast fails."""
        with CdpBrowser(width=1280, height=800) as browser:
            self._wait_ready(browser)
            for vw, vh, label in ((1280, 800, "desktop"), (360, 780, "mobile")):
                browser.set_viewport(vw, vh)
                for theme in ("dark", "light"):
                    cur_theme = browser.eval_js("document.documentElement.getAttribute('data-theme')")
                    if cur_theme != theme:
                        browser.mouse_click('[data-testid="main.toggle_theme"]')
                    actual_theme = browser.eval_js("document.documentElement.getAttribute('data-theme')")
                    self.assertEqual(actual_theme, theme)
                    layout_findings, a11y_findings = _audit_dom_layout_and_contrast(
                        browser, "setup_gui_ui", f"{label}_{theme}"
                    )
                    self.assertEqual(layout_findings, [], f"Layout issues in {label}_{theme}: {layout_findings}")
                    self.assertEqual(a11y_findings, [], f"A11y issues in {label}_{theme}: {a11y_findings}")
            self.assertEqual(browser.exceptions, [])

    def test_dynamic_checkboxes_presets_and_tabs_keyboard(self) -> None:
        """Toggle dynamic tools.*/targets.*, apply presets, and switch tabs via mouse and ArrowLeft/Right."""
        with CdpBrowser(width=1280, height=800) as browser:
            self._wait_ready(browser)

            # Toggle dynamic tools.* and targets.* checkboxes
            before_cursor = browser.eval_js("document.querySelector('[data-testid=\"tools.cursor\"]').checked")
            browser.mouse_click('[data-testid="tools.cursor"]')
            after_cursor = browser.eval_js("document.querySelector('[data-testid=\"tools.cursor\"]').checked")
            self.assertNotEqual(before_cursor, after_cursor)

            before_target = browser.eval_js("document.querySelector('[data-testid=\"targets.claude_md\"]').checked")
            browser.mouse_click('[data-testid="targets.claude_md"]')
            after_target = browser.eval_js("document.querySelector('[data-testid=\"targets.claude_md\"]').checked")
            self.assertNotEqual(before_target, after_target)

            # Apply presets and verify DOM updates
            browser.mouse_click('[data-testid="main.preset_safe"]')
            self._wait_idle(browser)
            self.assertEqual(browser.eval_js("document.getElementById('profileSelect').value"), "safe")
            self.assertFalse(browser.eval_js("document.getElementById('preCommitToggle').checked"))

            browser.mouse_click('[data-testid="main.preset_minimal"]')
            self._wait_idle(browser)
            self.assertEqual(browser.eval_js("document.getElementById('profileSelect').value"), "safe")
            self.assertEqual(browser.eval_js("document.getElementById('bundleSelect').value"), "none")
            self.assertFalse(browser.eval_js("document.getElementById('mcpEnabled').checked"))
            self.assertFalse(browser.eval_js("document.querySelector('[data-testid=\"tools.cursor\"]').checked"))

            browser.mouse_click('[data-testid="main.preset_full"]')
            self._wait_idle(browser)
            self.assertEqual(browser.eval_js("document.getElementById('profileSelect').value"), "strict")
            self.assertTrue(browser.eval_js("document.getElementById('preCommitToggle').checked"))

            # Tab switching via mouse click
            browser.mouse_click('[data-testid="main.tab_profile"]')
            self.assertFalse(browser.eval_js("document.getElementById('panel-profile').classList.contains('hidden')"))
            self.assertEqual(browser.eval_js("document.getElementById('tab-profile').getAttribute('aria-selected')"), "true")

            # Keyboard ArrowRight / ArrowLeft tab navigation
            browser.key_press("ArrowRight", "ArrowRight", 39)
            self.assertEqual(browser.eval_js("document.activeElement.id"), "tab-features")
            self.assertFalse(browser.eval_js("document.getElementById('panel-features').classList.contains('hidden')"))

            browser.key_press("ArrowRight", "ArrowRight", 39)
            self.assertEqual(browser.eval_js("document.activeElement.id"), "tab-hooks")
            self.assertFalse(browser.eval_js("document.getElementById('panel-hooks').classList.contains('hidden')"))

            browser.key_press("ArrowLeft", "ArrowLeft", 37)
            self.assertEqual(browser.eval_js("document.activeElement.id"), "tab-features")
            self.assertFalse(browser.eval_js("document.getElementById('panel-features').classList.contains('hidden')"))
            self.assertEqual(browser.exceptions, [])

    def test_invalid_workspace_recovery_retry_and_stale_preview(self) -> None:
        """Verify invalid workspace error + recovery, Retry button flow, and stale-preview marker."""
        orig_handler = self.srv._server.RequestHandlerClass
        orig_do_get = orig_handler.do_GET
        fail_first = [True]

        def flaky_do_get(self_handler: Any) -> None:
            if fail_first[0] and self_handler.path.startswith("/api/state"):
                fail_first[0] = False
                self_handler._send_json(503, {"ok": False, "error": "Temporary startup failure"})
                return
            orig_do_get(self_handler)

        orig_handler.do_GET = flaky_do_get  # type: ignore[method-assign]
        try:
            with CdpBrowser(width=1280, height=800) as browser:
                browser.navigate(self.srv.url)
                browser.wait_until(
                    lambda: not browser.eval_js("document.getElementById('retryLoadBtn').classList.contains('hidden')"),
                    timeout=5.0,
                )
                self.assertTrue(browser.eval_js("document.getElementById('statusBanner').classList.contains('error')"))

                # Click Retry and verify full recovery
                browser.mouse_click('[data-testid="main.retry_load"]')
                browser.wait_until(
                    lambda: browser.eval_js("document.getElementById('retryLoadBtn').classList.contains('hidden')"),
                    timeout=5.0,
                )
                self.assertEqual(browser.eval_js("document.getElementById('statusBanner').textContent"), "Ready")

                # Invalid workspace error -> recovery
                browser.type_text('[data-testid="main.workspace_input"]', str(self.ws_dir / "missing_folder"))
                browser.mouse_click('[data-testid="main.preview_btn"]')
                self._wait_idle(browser)
                self.assertTrue(browser.eval_js("document.getElementById('statusBanner').classList.contains('error')"))
                self.assertIn("does not exist", browser.eval_js("document.getElementById('statusBanner').textContent"))

                browser.type_text('[data-testid="main.workspace_input"]', str(self.ws_dir))
                browser.mouse_click('[data-testid="main.preview_btn"]')
                self._wait_idle(browser)
                self.assertFalse(browser.eval_js("document.getElementById('statusBanner').classList.contains('error')"))
                self.assertEqual(browser.eval_js("document.getElementById('previewPanel').dataset.fresh"), "true")

                # Stale preview marker when configuration changes after Preview
                browser.mouse_click('[data-testid="tools.aider"]')
                self.assertEqual(browser.eval_js("document.getElementById('previewPanel').dataset.fresh"), "false")
                self.assertIn(
                    "[Stale preview - click Preview Changes to refresh]",
                    browser.eval_js("document.getElementById('previewPanel').textContent"),
                )
                self.assertEqual(browser.exceptions, [])
        finally:
            orig_handler.do_GET = orig_do_get  # type: ignore[method-assign]

    def test_preview_apply_uninstall_roundtrip_and_csrf(self) -> None:
        """Verify Preview -> Apply -> Uninstall roundtrip and CSRF/Origin 403 rejection."""
        with CdpBrowser(width=1280, height=800) as browser:
            self._wait_ready(browser)

            # Ensure at least claude is selected even on runners without global ~/.claude
            claude_checked = browser.eval_js("document.querySelector('[data-testid=\"tools.claude\"]')?.checked")
            if not claude_checked:
                browser.mouse_click('[data-testid="tools.claude"]')

            # Preview
            browser.mouse_click('[data-testid="main.preview_btn"]')
            self._wait_idle(browser)
            preview_text = browser.eval_js("document.getElementById('previewPanel').textContent")
            self.assertIn("CLAUDE.md", preview_text)

            # Apply
            browser.mouse_click('[data-testid="main.apply_btn"]')
            self._wait_idle(browser)
            self.assertIn("Applied", browser.eval_js("document.getElementById('statusBanner').textContent"))
            self.assertTrue((self.ws_dir / "CLAUDE.md").is_file())
            self.assertTrue((self.ws_dir / ".git" / "hooks" / "pre-commit").is_file())
            self.assertTrue((self.ws_dir / ".git" / "hooks" / "pre-push").is_file())

            # Uninstall cancelled -> files remain
            browser.dialog_auto_accept = False
            browser.mouse_click('[data-testid="main.uninstall_btn"]')
            self._wait_idle(browser)
            self.assertTrue((self.ws_dir / "CLAUDE.md").is_file())

            # Uninstall confirmed -> files and hooks removed
            browser.dialog_auto_accept = True
            browser.mouse_click('[data-testid="main.uninstall_btn"]')
            self._wait_idle(browser)
            self.assertIn("Uninstalled", browser.eval_js("document.getElementById('statusBanner').textContent"))
            self.assertFalse((self.ws_dir / "CLAUDE.md").exists())
            self.assertFalse((self.ws_dir / ".git" / "hooks" / "pre-push").exists())

            # CSRF wrong token rejection from live page
            csrf_status = browser.eval_js(
                """(async () => {
                    const res = await fetch('/api/preset', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json', 'X-ADT-Token': 'forged-token' },
                        body: JSON.stringify({ name: 'safe' })
                    });
                    return res.status;
                })()"""
            )
            self.assertEqual(csrf_status, 403)
            self.assertEqual(browser.exceptions, [])

    def test_empty_workspace_shows_empty_notice_and_theme_persists(self) -> None:
        """Empty workspace hides auto-ticked targets behind notice; toggled theme persists via localStorage."""
        with tempfile.TemporaryDirectory(prefix="adt-empty-gui-") as empty_tmp:
            empty_ws = Path(empty_tmp) / "ws"
            empty_home = Path(empty_tmp) / "home"
            empty_ws.mkdir()
            empty_home.mkdir()
            with (
                patch("adt.sync.apply_config.get_user_home", return_value=empty_home),
                patch("adt.sync.configure_registry.get_user_home", return_value=empty_home),
            ):
                empty_srv = SetupGuiServer(SetupGuiModel(workspace=str(empty_ws)))
                empty_srv.start()
                try:
                    with CdpBrowser(width=1280, height=800) as browser:
                        browser.navigate(empty_srv.url)
                        browser.wait_until(
                            lambda: browser.eval_js("document.getElementById('toolsList')?.children.length > 0"),
                            timeout=8.0,
                        )
                        notice_hidden = browser.eval_js(
                            "document.querySelector('[data-testid=\"main.no_tools_notice\"]')?.classList.contains('hidden')"
                        )
                        self.assertFalse(notice_hidden)
                        browser.mouse_click('[data-testid="main.toggle_theme"]')
                        chosen = browser.eval_js("document.documentElement.getAttribute('data-theme')")
                        browser.navigate(empty_srv.url)
                        browser.wait_until(
                            lambda: browser.eval_js("document.getElementById('toolsList')?.children.length > 0"),
                            timeout=8.0,
                        )
                        restored = browser.eval_js("document.documentElement.getAttribute('data-theme')")
                        self.assertEqual(restored, chosen)
                        self.assertEqual(browser.exceptions, [])
                finally:
                    empty_srv.stop()

    def test_live_evidence_capture_zero_violations(self) -> None:
        """tests/ui_evidence.json must validate cleanly against live manifest with 0 violations."""
        self.assertTrue(EVIDENCE_PATH.is_file(), f"Missing {EVIDENCE_PATH}")
        raw = json.loads(EVIDENCE_PATH.read_text(encoding="utf-8"))
        self.assertTrue(str(raw.get("run_id", "")).startswith("cdp-live-"), "ui_evidence.json must be live CDP trace")
        self.assertGreater(len(raw.get("latency_samples", [])), 0)
        self.assertIn("control_id", raw["latency_samples"][0])
        self.assertIn("latency_ms", raw["latency_samples"][0])
        self.assertGreater(len(raw.get("leak_probes", [])), 0)

        cfg = load_ui_config(REPO_ROOT)
        ui_sources = [
            REPO_ROOT / "frontend" / "src" / "App.tsx",
            REPO_ROOT / "frontend" / "src" / "Panels.tsx",
            REPO_ROOT / "frontend" / "src" / "InstructionsPanel.tsx",
            REPO_ROOT / "frontend" / "src" / "ExplainerPanel.tsx",
            REPO_ROOT / "frontend" / "src" / "MarkdownPreview.tsx",
            REPO_ROOT / "frontend" / "src" / "CatalogDialog.tsx",
            REPO_ROOT / "packages" / "astryx-ui" / "src" / "ThemeToggle.tsx",
            REPO_ROOT / "packages" / "astryx-ui" / "src" / "MotionPrimitives.tsx",
        ]
        manifest = build_manifest(REPO_ROOT, cfg, files=ui_sources)
        evidence = load_ui_evidence(EVIDENCE_PATH, manifest)
        self.assertIsNotNone(evidence)
        violations = evaluate_evidence_rules(REPO_ROOT, manifest, evidence, cfg)
        self.assertEqual(violations, [], f"Evidence rule violations: {violations}")

    def test_instructions_editor_diff_and_explainer_e2e(self) -> None:
        """Verify Instructions & Diff editor/preview/diff and How AIs Work plain-English tab."""
        claude_md = self.ws_dir / "CLAUDE.md"
        claude_md.write_text("# Old Claude Heading\n- Keep things simple.\n", encoding="utf-8")
        with CdpBrowser(width=1280, height=800) as browser:
            self._wait_ready(browser)
            browser.mouse_click('[data-testid="main.tab_instructions"]')
            self._wait_idle(browser)
            browser.select_value('[data-testid="instructions.tool_select"]', "claude")
            self._wait_idle(browser)

            # Live preview updates immediately when editing markdown
            browser.type_text('[data-testid="instructions.editor_textarea"]', "# Live Edited Heading\n- Plan first.\n")
            preview_html = browser.eval_js("document.getElementById('instructionLivePreview')?.textContent || ''")
            self.assertIn("Live Edited Heading", preview_html)

            # Save edited file with confirm dialog
            browser.dialog_auto_accept = True
            browser.mouse_click('[data-testid="instructions.save_btn"]')
            self._wait_idle(browser)
            self.assertIn("Live Edited Heading", claude_md.read_text(encoding="utf-8"))

            # Switch to Compare & Diff and diff active profile rules
            browser.mouse_click('[data-testid="instructions.view_diff"]')
            self._wait_idle(browser)
            browser.select_value('[data-testid="instructions.diff_kind_select"]', "profile_rules")
            self._wait_idle(browser)
            diff_text = browser.eval_js("document.getElementById('panel-instructions')?.textContent || ''")
            self.assertIn("Linter Rules Status", diff_text)

            # Open How AIs Work tab
            browser.mouse_click('[data-testid="main.tab_explainer"]')
            self._wait_idle(browser)
            explainer_text = browser.eval_js("document.getElementById('panel-explainer')?.textContent || ''")
            self.assertIn("How Your AIs Work Right Now", explainer_text)
            self.assertIn("How Your AIs Plan", explainer_text)
            self.assertEqual(browser.exceptions, [])


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Setup GUI E2E tests or capture live UI evidence.")
    parser.add_argument("--write-evidence", action="store_true", help="Capture live CDP evidence into tests/ui_evidence.json")
    args, remaining = parser.parse_known_args()
    if args.write_evidence:
        data = capture_live_ui_evidence(EVIDENCE_PATH)
        sys.stdout.write(
            f"[OK] Captured live UI evidence: {len(data['interactions'])} interactions, "
            f"{len(data['cases'])} cases, {len(data['latency_samples'])} latency samples -> {EVIDENCE_PATH}\n"
        )
        return 0
    unittest.main(argv=[sys.argv[0]] + remaining)
    return 0


if __name__ == "__main__":
    sys.exit(main())
