"""Kivy UI adapter parsing .kv layout files and Python modules."""

import re
from pathlib import Path
from adt.linter.ui_models import (
    BypassPattern,
    ControlRecord,
    ScreenRecord,
    Site,
    UiFileFacts,
)
from adt.linter.ui_adapters.base import compute_source_hash, iter_project_files, scan_hex_color_sites

KV_ID_RE = re.compile(r"^\s*id:\s*([a-zA-Z0-9_]+)")
KV_WIDGET_RE = re.compile(r"^\s*<([a-zA-Z0-9_]+)>|^\s*([A-Z][a-zA-Z0-9_]*):")
KIVY_INTERACTIVE_WIDGETS = {"Button", "ToggleButton", "CheckBox", "Switch", "Slider", "TextInput", "Spinner"}


class KivyAdapter:
    name: str = "kivy"
    extensions: tuple[str, ...] = (".kv", ".py")

    def detect(self, root: Path) -> bool:
        if iter_project_files(root, suffixes=(".kv",)):
            return True
        for py_path in iter_project_files(root, suffixes=(".py",)):
            try:
                head = py_path.read_text(encoding="utf-8", errors="ignore")[:1000]
                if "import kivy" in head or "from kivy" in head:
                    return True
            except OSError:
                continue
        return False

    def extract(self, path: Path, source: str) -> UiFileFacts:
        facts = UiFileFacts()
        if path.suffix != ".kv":
            return facts

        lines = source.splitlines()
        cur_widget = ""
        cur_indent = -1
        for idx, line in enumerate(lines, 1):
            stripped = line.lstrip()
            if not stripped or stripped.startswith("#"):
                continue
            indent = len(line) - len(stripped)
            w_m = KV_WIDGET_RE.match(line)
            if w_m:
                cur_widget = w_m.group(1) or w_m.group(2) or ""
                cur_indent = indent
                continue
            if indent <= cur_indent:
                cur_widget = ""
            id_m = KV_ID_RE.search(line)
            if id_m and (not cur_widget or cur_widget in KIVY_INTERACTIVE_WIDGETS):
                ctrl_id = id_m.group(1)
                facts.controls.append(
                    ControlRecord(
                        id=ctrl_id,
                        kind="button",
                        framework="kivy",
                        screen=path.stem,
                        file=str(path),
                        line=idx,
                        source_hash=compute_source_hash(line),
                        can_disable=True,
                    )
                )

        facts.screens.append(ScreenRecord(id=path.stem, kind="screen", file=str(path), line=1))
        return facts

    def test_bypass_patterns(self) -> list[BypassPattern]:
        return [
            BypassPattern(pattern=r"dispatch\(\s*['\"]on_press['\"]\)", description="dispatch bypasses touch event loop"),
            BypassPattern(pattern=r"trigger_action\(", description="trigger_action bypasses touch collide_point"),
        ]

    def tooltip_literal_sites(self, path: Path, source: str) -> list[Site]:
        return []

    def layout_hazards(self, path: Path, source: str) -> list[Site]:
        sites: list[Site] = []
        lines = source.splitlines()
        size_re = re.compile(r"^\s*size:\s*\d+,\s*\d+")
        for idx, line in enumerate(lines, 1):
            if size_re.search(line):
                indent = len(line) - len(line.lstrip())
                block_lines = [line]
                for back in range(idx - 2, -1, -1):
                    ln = lines[back]
                    if ln.strip() and not ln.lstrip().startswith("#"):
                        if len(ln) - len(ln.lstrip()) < indent:
                            break
                        block_lines.append(ln)
                for fwd in range(idx, len(lines)):
                    ln = lines[fwd]
                    if ln.strip() and not ln.lstrip().startswith("#"):
                        if len(ln) - len(ln.lstrip()) < indent:
                            break
                        block_lines.append(ln)
                if not any("pos_hint:" in bl for bl in block_lines):
                    sites.append(Site(file=path, line=idx, code=54, message="Layout hazard: fixed pixel size without pos_hint"))
        return sites

    def color_literal_sites(self, path: Path, source: str) -> list[Site]:
        return scan_hex_color_sites(path, source, r"#(?:[0-9A-Fa-f]{6}|[0-9A-Fa-f]{8})\b")

    def micro_typography_sites(self, path: Path, source: str) -> list[Site]:
        sites: list[Site] = []
        for idx, line in enumerate(source.splitlines(), 1):
            if re.search(r"font_size:\s*(?:[1-9]|10)(?:sp|dp)?\b", line):
                sites.append(Site(file=path, line=idx, code=85, message="Sub-legible micro-typography (< 11sp)"))
        return sites
