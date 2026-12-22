"""Rust GUI adapter supporting egui, iced, Slint, Dioxus, Leptos, and gtk-rs."""

import re
from pathlib import Path

from adt.linter.ui_adapters.base import compute_source_hash, iter_project_files
from adt.linter.ui_models import BypassPattern, ControlRecord, ScreenRecord, Site, UiFileFacts

RUST_GUI_MARKERS = (
    "egui::", "eframe::", "iced::", "slint::", "dioxus::", "leptos::", "gtk4::", "gtk::",
    "ui.button(", "Button::new(", "DragValue::new(",
)
RUST_CTRL_RE = re.compile(
    r"\b(?:ui\.button|egui::Button|iced::widget::button|Button::new|Button|CheckBox|Slider|LineEdit|SpinBox)\b"
)
RUST_TOOLTIP_LIT_RE = re.compile(r"""\.(?:on_hover_text|tooltip_text|set_tooltip_text)\s*\(\s*["'][^"']+["']""")
RUST_COLOR_RE = re.compile(
    r"Color32::from_rgb|Color::from_rgb|#(?:[0-9A-Fa-f]{3}|[0-9A-Fa-f]{6}|[0-9A-Fa-f]{8})\b"
)
RUST_WHEEL_RE = re.compile(r"\b(?:DragValue::new|SpinBox)\b")
RUST_PRECISION_RE = re.compile(r"\.max_decimals\s*\(\s*([0-3])\s*\)")
RUST_LAYOUT_RE = re.compile(r"\b(?:Fixed::new|Window::new\([^)]*\)\.fixed_size)\b|width:\s*\d+px\s*;")
RUST_PX_RE = re.compile(r"\b\d+px\b")
RUST_MICRO_TEXT_RE = re.compile(r"FontId::proportional\(\s*(?:[1-9]|10)(?:\.0)?\s*\)|font-size\s*:\s*(?:[1-9]|10)px\b")
RUST_TONS_RE = re.compile(r"""["'][^"']*\btons?\b[^"']*["']""", re.IGNORECASE)


def is_rust_gui_source(path: Path, source: str) -> bool:
    if path.suffix.lower() == ".slint":
        return True
    return any(marker in source for marker in RUST_GUI_MARKERS)


class RustGuiAdapter:
    name: str = "rust_gui"
    extensions: tuple[str, ...] = (".rs", ".slint")

    def detect(self, root: Path) -> bool:
        if iter_project_files(root, suffixes=(".slint",)):
            return True
        cargo = root / "Cargo.toml"
        if cargo.is_file():
            try:
                txt = cargo.read_text(encoding="utf-8", errors="ignore")
                if any(pkg in txt for pkg in ("eframe", "egui", "iced", "slint", "dioxus", "leptos", "gtk4")):
                    return True
            except OSError:
                return False
        return False

    def extract(self, path: Path, source: str) -> UiFileFacts:
        facts = UiFileFacts()
        if not is_rust_gui_source(path, source):
            return facts
        lines = source.splitlines()
        for idx, line in enumerate(lines, 1):
            ctrl_m = RUST_CTRL_RE.search(line)
            if ctrl_m:
                ctrl_id = f"{path.stem}.rs_ctrl_{idx}"
                facts.controls.append(
                    ControlRecord(
                        id=ctrl_id,
                        kind="button" if "button" in ctrl_m.group(0).lower() else "other_interactive",
                        framework="rust_gui",
                        screen=path.stem,
                        file=str(path),
                        line=idx,
                        source_hash=compute_source_hash(line),
                        can_disable=True,
                    )
                )
        if path.suffix.lower() == ".slint" or "impl eframe::App" in source or "Application::new" in source:
            facts.screens.append(ScreenRecord(id=path.stem, kind="window", file=str(path), line=1))
        return facts

    def test_bypass_patterns(self) -> list[BypassPattern]:
        return [
            BypassPattern(pattern=r"\.trigger_action\(", description="Direct trigger_action bypasses UI hit testing"),
            BypassPattern(pattern=r"\.emit_clicked\(", description="Direct signal emit bypasses pointer routing"),
        ]

    def tooltip_literal_sites(self, path: Path, source: str) -> list[Site]:
        if not is_rust_gui_source(path, source):
            return []
        sites: list[Site] = []
        for idx, line in enumerate(source.splitlines(), 1):
            if RUST_TOOLTIP_LIT_RE.search(line):
                sites.append(Site(file=path, line=idx, code=23, message="Inline literal tooltip in Rust GUI"))
        return sites

    def color_literal_sites(self, path: Path, source: str) -> list[Site]:
        if not is_rust_gui_source(path, source) or "theme" in path.name.lower():
            return []
        sites: list[Site] = []
        for idx, line in enumerate(source.splitlines(), 1):
            if RUST_COLOR_RE.search(line):
                sites.append(Site(file=path, line=idx, code=28, message="Hardcoded color literal outside theme"))
        return sites

    def wheel_hazards(self, path: Path, source: str) -> list[Site]:
        if not is_rust_gui_source(path, source):
            return []
        sites: list[Site] = []
        for idx, line in enumerate(source.splitlines(), 1):
            if RUST_WHEEL_RE.search(line) and "scroll" not in line.lower():
                sites.append(Site(file=path, line=idx, code=31, message="Numeric drag/spin control without wheel guard"))
        return sites

    def selectable_text_hazards(self, path: Path, source: str) -> list[Site]:
        if not is_rust_gui_source(path, source):
            return []
        sites: list[Site] = []
        for idx, line in enumerate(source.splitlines(), 1):
            if "selectable(false)" in line:
                sites.append(Site(file=path, line=idx, code=33, message="Label explicitly disables text selection"))
        return sites

    def precision_hazards(self, path: Path, source: str) -> list[Site]:
        if not is_rust_gui_source(path, source):
            return []
        sites: list[Site] = []
        for idx, line in enumerate(source.splitlines(), 1):
            if RUST_PRECISION_RE.search(line):
                sites.append(Site(file=path, line=idx, code=34, message="Low literal decimal precision truncation"))
        return sites

    def missing_tooltip_sites(self, path: Path, source: str) -> list[Site]:
        if not is_rust_gui_source(path, source):
            return []
        has_tip = any(tok in source for tok in ("on_hover_text", "tooltip", "accessible-label"))
        if has_tip:
            return []
        sites: list[Site] = []
        for idx, line in enumerate(source.splitlines(), 1):
            if "ui.button(" in line or "egui::Button" in line:
                sites.append(Site(file=path, line=idx, code=35, message="Interactive Rust GUI button missing tooltip"))
        return sites

    def layout_hazards(self, path: Path, source: str) -> list[Site]:
        if not is_rust_gui_source(path, source):
            return []
        sites: list[Site] = []
        for idx, line in enumerate(source.splitlines(), 1):
            if RUST_LAYOUT_RE.search(line):
                sites.append(Site(file=path, line=idx, code=54, message="Fixed size layout hazard in Rust GUI"))
        return sites

    def design_token_sites(self, path: Path, source: str) -> list[Site]:
        if not is_rust_gui_source(path, source) or "theme" in path.name.lower():
            return []
        sites: list[Site] = []
        for idx, line in enumerate(source.splitlines(), 1):
            if RUST_PX_RE.search(line):
                sites.append(Site(file=path, line=idx, code=58, message="Hardcoded pixel literal outside theme"))
        return sites

    def micro_typography_sites(self, path: Path, source: str) -> list[Site]:
        if not is_rust_gui_source(path, source):
            return []
        sites: list[Site] = []
        for idx, line in enumerate(source.splitlines(), 1):
            if RUST_MICRO_TEXT_RE.search(line):
                sites.append(Site(file=path, line=idx, code=85, message="Sub-legible micro-typography (< 11px/pt)"))
        return sites

    def ambiguous_unit_sites(self, path: Path, source: str) -> list[Site]:
        if not is_rust_gui_source(path, source):
            return []
        sites: list[Site] = []
        for idx, line in enumerate(source.splitlines(), 1):
            if RUST_TONS_RE.search(line):
                sites.append(Site(file=path, line=idx, code=90, message="Ambiguous mass unit ('tons') in UI"))
        return sites
