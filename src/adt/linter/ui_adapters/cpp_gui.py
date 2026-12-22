"""C and C++ GUI adapter supporting Qt, GTK/gtkmm, Dear ImGui, wxWidgets, and JUCE."""

import re
from pathlib import Path

from adt.linter.ui_adapters.base import compute_source_hash, iter_project_files
from adt.linter.ui_models import BypassPattern, ControlRecord, ScreenRecord, Site, UiFileFacts

CPP_GUI_MARKERS = (
    "QApplication", "QWidget", "QMainWindow", "QDialog", "#include <Q",
    "gtk/gtk.h", "gtkmm.h", "gtk_application_new",
    "imgui.h", "ImGui::",
    "wx/wx.h", "wxButton", "wxFrame",
    "FL/Fl.H", "juce::Component",
)
CPP_CTRL_RE = re.compile(
    r"\b(?:QPushButton|QToolButton|QCheckBox|QRadioButton|QComboBox|QSpinBox|QDoubleSpinBox|"
    r"wxButton|wxCheckBox|wxSpinCtrl|GtkButton|GtkSpinButton|ImGui::Button|ImGui::Checkbox)\b"
)
CPP_VAR_RE = re.compile(r"([A-Za-z_]\w*)\s*=\s*new\s+(?:Q\w+|wx\w+)|gtk_button_new")
CPP_TOOLTIP_LIT_RE = re.compile(
    r"""(?:setToolTip|gtk_widget_set_tooltip_text|set_tooltip_text|ImGui::SetTooltip|SetToolTip)\s*\([^)]*["'][^"']+["']"""
)
CPP_COLOR_RE = re.compile(
    r"#(?:[0-9A-Fa-f]{3}|[0-9A-Fa-f]{6}|[0-9A-Fa-f]{8})\b|\b(?:QColor|ImVec4|GdkRGBA)\s*\("
)
CPP_WHEEL_RE = re.compile(r"\b(?:QSpinBox|QDoubleSpinBox|GtkSpinButton|wxSpinCtrl|wxSpinCtrlDouble)\b")
CPP_PRECISION_RE = re.compile(
    r"(?:setDecimals|gtk_spin_button_set_digits)\s*\(\s*([0-9])\s*\)|ImGui::InputFloat\([^,]+,[^,]+,\s*[^,]+,\s*[^,]+,\s*\"%\.[0-2]f\""
)
CPP_LAYOUT_RE = re.compile(r"\b(?:setFixedSize|setFixedWidth|setGeometry|gtk_fixed_put|ImGui::SetNextWindowPos)\s*\(")
CPP_PX_RE = re.compile(r"\b\d+px\b")
CPP_NOFOCUS_RE = re.compile(r"Qt::NoFocus|gtk_widget_set_can_focus\s*\([^,]+,\s*FALSE")
CPP_MICRO_TEXT_RE = re.compile(r"(?:setPointSize|setPixelSize)\s*\(\s*([1-9]|10)\s*\)|font-size\s*:\s*([1-9]|10)px\b")
CPP_TONS_RE = re.compile(r"""["'][^"']*\btons?\b[^"']*["']""", re.IGNORECASE)


def is_cpp_gui_source(path: Path, source: str) -> bool:
    if path.suffix.lower() in (".blp", ".glade"):
        return True
    return any(marker in source for marker in CPP_GUI_MARKERS)


class CppGuiAdapter:
    name: str = "cpp_gui"
    extensions: tuple[str, ...] = (
        ".cpp", ".cc", ".cxx", ".c", ".h", ".hpp", ".hh", ".ui", ".qml", ".blp", ".glade"
    )

    def detect(self, root: Path) -> bool:
        if iter_project_files(root, suffixes=(".glade", ".blp")):
            return True
        for cand in iter_project_files(root, suffixes=(".cpp", ".cc", ".cxx", ".h", ".hpp", ".hh")):
            try:
                head = cand.read_text(encoding="utf-8", errors="ignore")[:2500]
                if any(marker in head for marker in CPP_GUI_MARKERS):
                    return True
            except OSError:
                continue
        return False

    def extract(self, path: Path, source: str) -> UiFileFacts:
        facts = UiFileFacts()
        if not is_cpp_gui_source(path, source):
            return facts
        lines = source.splitlines()
        for idx, line in enumerate(lines, 1):
            ctrl_m = CPP_CTRL_RE.search(line)
            if ctrl_m:
                var_m = CPP_VAR_RE.search(line)
                ctrl_id = var_m.group(1) if var_m else f"{path.stem}.{ctrl_m.group(0).replace('::', '_')}_{idx}"
                facts.controls.append(
                    ControlRecord(
                        id=ctrl_id,
                        kind="button" if "Button" in ctrl_m.group(0) else "other_interactive",
                        framework="cpp_gui",
                        screen=path.stem,
                        file=str(path),
                        line=idx,
                        source_hash=compute_source_hash(line),
                        can_disable=True,
                    )
                )
            if re.search(r"\bclass\s+[A-Za-z_]\w*(?:Window|Dialog|Widget|View|Frame)\b", line):
                facts.screens.append(ScreenRecord(id=path.stem, kind="window", file=str(path), line=idx))
        return facts

    def test_bypass_patterns(self) -> list[BypassPattern]:
        return [
            BypassPattern(pattern=r"->click\(\)", description="Direct ->click() bypasses Qt event queue"),
            BypassPattern(pattern=r"\bemit\s+clicked\(", description="Direct signal emit bypasses UI input"),
            BypassPattern(pattern=r"gtk_button_clicked\(", description="gtk_button_clicked bypasses GTK event routing"),
            BypassPattern(pattern=r"wxPostEvent\(", description="wxPostEvent bypasses physical input routing"),
        ]

    def tooltip_literal_sites(self, path: Path, source: str) -> list[Site]:
        if not is_cpp_gui_source(path, source):
            return []
        sites: list[Site] = []
        for idx, line in enumerate(source.splitlines(), 1):
            if CPP_TOOLTIP_LIT_RE.search(line):
                sites.append(Site(file=path, line=idx, code=23, message="Inline tooltip string in C/C++ GUI"))
        return sites

    def color_literal_sites(self, path: Path, source: str) -> list[Site]:
        if not is_cpp_gui_source(path, source) or "theme" in path.name.lower():
            return []
        sites: list[Site] = []
        for idx, line in enumerate(source.splitlines(), 1):
            if CPP_COLOR_RE.search(line):
                sites.append(Site(file=path, line=idx, code=28, message="Hardcoded color literal outside theme"))
        return sites

    def wheel_hazards(self, path: Path, source: str) -> list[Site]:
        if not is_cpp_gui_source(path, source) or "spinbox" in path.name.lower():
            return []
        sites: list[Site] = []
        for idx, line in enumerate(source.splitlines(), 1):
            if CPP_WHEEL_RE.search(line) and "NoScroll" not in line:
                sites.append(Site(file=path, line=idx, code=31, message="Spin control vulnerable to accidental wheel scroll"))
        return sites

    def selectable_text_hazards(self, path: Path, source: str) -> list[Site]:
        if not is_cpp_gui_source(path, source):
            return []
        sites: list[Site] = []
        has_sel = ("setTextInteractionFlags" in source) or ("gtk_label_set_selectable" in source)
        for idx, line in enumerate(source.splitlines(), 1):
            if ("setWordWrap(true)" in line or "gtk_label_set_wrap" in line) and not has_sel:
                sites.append(Site(file=path, line=idx, code=33, message="Wrapped label missing selectable text flag"))
        return sites

    def precision_hazards(self, path: Path, source: str) -> list[Site]:
        if not is_cpp_gui_source(path, source):
            return []
        sites: list[Site] = []
        for idx, line in enumerate(source.splitlines(), 1):
            if CPP_PRECISION_RE.search(line):
                sites.append(Site(file=path, line=idx, code=34, message="Low literal decimal precision truncation"))
        return sites

    def missing_tooltip_sites(self, path: Path, source: str) -> list[Site]:
        if not is_cpp_gui_source(path, source):
            return []
        has_tooltip = any(tok in source for tok in ("setToolTip", "set_tooltip_text", "SetToolTip", "SetTooltip"))
        if has_tooltip:
            return []
        sites: list[Site] = []
        for idx, line in enumerate(source.splitlines(), 1):
            if re.search(r"\b(?:QPushButton|QToolButton|wxButton|GtkButton)\b", line):
                sites.append(Site(file=path, line=idx, code=35, message="Interactive C/C++ control missing tooltip"))
        return sites

    def layout_hazards(self, path: Path, source: str) -> list[Site]:
        if not is_cpp_gui_source(path, source):
            return []
        sites: list[Site] = []
        for idx, line in enumerate(source.splitlines(), 1):
            if CPP_LAYOUT_RE.search(line):
                sites.append(Site(file=path, line=idx, code=54, message="Fixed pixel geometry or positioning hazard"))
        return sites

    def design_token_sites(self, path: Path, source: str) -> list[Site]:
        if not is_cpp_gui_source(path, source) or "theme" in path.name.lower():
            return []
        sites: list[Site] = []
        for idx, line in enumerate(source.splitlines(), 1):
            if CPP_PX_RE.search(line):
                sites.append(Site(file=path, line=idx, code=58, message="Hardcoded pixel literal outside theme"))
        return sites

    def keyboard_operability_sites(self, path: Path, source: str) -> list[Site]:
        if not is_cpp_gui_source(path, source):
            return []
        sites: list[Site] = []
        for idx, line in enumerate(source.splitlines(), 1):
            if CPP_NOFOCUS_RE.search(line):
                sites.append(Site(file=path, line=idx, code=64, message="Control disables keyboard focus"))
        return sites

    def micro_typography_sites(self, path: Path, source: str) -> list[Site]:
        if not is_cpp_gui_source(path, source):
            return []
        sites: list[Site] = []
        for idx, line in enumerate(source.splitlines(), 1):
            if CPP_MICRO_TEXT_RE.search(line):
                sites.append(Site(file=path, line=idx, code=85, message="Sub-legible micro-typography (< 11px/pt)"))
        return sites

    def ambiguous_unit_sites(self, path: Path, source: str) -> list[Site]:
        if not is_cpp_gui_source(path, source):
            return []
        sites: list[Site] = []
        for idx, line in enumerate(source.splitlines(), 1):
            if CPP_TONS_RE.search(line):
                sites.append(Site(file=path, line=idx, code=90, message="Ambiguous mass unit ('tons') in UI"))
        return sites
