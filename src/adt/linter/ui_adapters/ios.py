"""iOS UI adapter for SwiftUI and UIKit applications."""

import os
import re
from pathlib import Path
from adt.linter.ui_models import (
    BypassPattern,
    ControlRecord,
    ScreenRecord,
    Site,
    UiFileFacts,
)
from adt.linter.ui_adapters.base import DETECT_SKIP_DIRS, compute_source_hash

IOS_CONTROL_RE = re.compile(r"\b(Button|UIButton|UISwitch|UISlider|UITextField)\s*\(")
ACCESSIBILITY_ID_RE = re.compile(r"accessibilityIdentifier\s*(?:=|\()\s*[\"']([^\"']+)[\"']")


class IosAdapter:
    name: str = "ios"
    extensions: tuple[str, ...] = (".swift", ".m", ".h")

    def detect(self, root: Path) -> bool:
        if (root / "Package.swift").is_file():
            return True
        if not root.is_dir():
            return False
        for _, dirs, files in os.walk(root):
            if any(d.endswith((".xcodeproj", ".xcworkspace")) for d in dirs):
                return True
            if "Package.swift" in files:
                return True
            dirs[:] = [d for d in dirs if d not in DETECT_SKIP_DIRS]
        return False

    def extract(self, path: Path, source: str) -> UiFileFacts:
        facts = UiFileFacts()
        lines = source.splitlines()
        controls_by_var: dict[str, ControlRecord] = {}

        for idx, line in enumerate(lines, 1):
            stripped = line.lstrip()
            if stripped.startswith(("import ", "//", "/*")):
                continue
            if IOS_CONTROL_RE.search(line):
                var_match = re.search(r"\b(?:let|var)\s+([a-zA-Z0-9_]+)\s*=", line)
                var_name = var_match.group(1) if var_match else ""
                window = "\n".join(lines[idx - 1 : min(len(lines), idx + 6)])
                id_match = ACCESSIBILITY_ID_RE.search(window)
                ctrl_id = id_match.group(1) if id_match else f"{path.stem}.ios_{idx}"
                c_hash = compute_source_hash(line)
                ctrl = ControlRecord(
                    id=ctrl_id,
                    kind="button",
                    framework="ios",
                    screen=path.stem,
                    file=str(path),
                    line=idx,
                    source_hash=c_hash,
                    can_disable=True,
                )
                facts.controls.append(ctrl)
                if var_name:
                    controls_by_var[var_name] = ctrl

            id_assign_match = re.search(r"([a-zA-Z0-9_]+)\.accessibilityIdentifier\s*=\s*[\"']([^\"']+)[\"']", line)
            if id_assign_match:
                vname, actual_id = id_assign_match.group(1), id_assign_match.group(2)
                if vname in controls_by_var:
                    controls_by_var[vname].id = actual_id

        if "viewcontroller" in path.name.lower() or "view" in path.name.lower():
            facts.screens.append(ScreenRecord(id=path.stem, kind="view_controller", file=str(path), line=1))

        return facts

    def test_bypass_patterns(self) -> list[BypassPattern]:
        return [
            BypassPattern(pattern=r"sendActions\(for:", description="sendActions bypasses window touch routing"),
            BypassPattern(pattern=r"ViewInspector.*\.tap\(", description="ViewInspector tap bypasses accessibility hit testing"),
        ]

    def tooltip_literal_sites(self, path: Path, source: str) -> list[Site]:
        sites: list[Site] = []
        for idx, line in enumerate(source.splitlines(), 1):
            if re.search(r"\.help\(\s*[\"'][^\"']+[\"']\s*\)", line):
                sites.append(Site(file=path, line=idx, code=23, message="Inline literal .help() string outside registry"))
        return sites

    def layout_hazards(self, path: Path, source: str) -> list[Site]:
        sites: list[Site] = []
        for idx, line in enumerate(source.splitlines(), 1):
            if "widthAnchor.constraint(equalToConstant:" in line and "minimumScaleFactor" not in line:
                sites.append(Site(file=path, line=idx, code=54, message="Layout hazard: pinned width constraint without scale factor"))
        return sites

    def color_literal_sites(self, path: Path, source: str) -> list[Site]:
        if "theme" in path.name.lower() or "color" in path.name.lower():
            return []
        sites: list[Site] = []
        for idx, line in enumerate(source.splitlines(), 1):
            if re.search(r"\b(?:UI)?Color\s*\(\s*red:", line):
                sites.append(Site(file=path, line=idx, code=28, message="Hardcoded RGB color outside theme"))
        return sites

    def selectable_text_hazards(self, path: Path, source: str) -> list[Site]:
        sites: list[Site] = []
        for idx, line in enumerate(source.splitlines(), 1):
            if ".textSelection(.disabled)" in line:
                sites.append(Site(file=path, line=idx, code=33, message="Text explicitly disables selection"))
        return sites

    def missing_tooltip_sites(self, path: Path, source: str) -> list[Site]:
        sites: list[Site] = []
        lines = source.splitlines()
        for idx, line in enumerate(lines, 1):
            if "Button(" in line:
                window = "\n".join(lines[idx - 1 : min(len(lines), idx + 6)])
                if "Image(systemName:" in window and ".help(" not in window and ".accessibilityLabel(" not in window:
                    sites.append(Site(file=path, line=idx, code=35, message="Icon button missing .help() or .accessibilityLabel()"))
        return sites

    def micro_typography_sites(self, path: Path, source: str) -> list[Site]:
        sites: list[Site] = []
        for idx, line in enumerate(source.splitlines(), 1):
            if re.search(r"\.font\(\.system\(size:\s*(?:[1-9]|10)\b|UIFont\.systemFont\(ofSize:\s*(?:[1-9]|10)\b", line):
                sites.append(Site(file=path, line=idx, code=85, message="Sub-legible micro-typography (< 11pt)"))
        return sites

    def ambiguous_unit_sites(self, path: Path, source: str) -> list[Site]:
        sites: list[Site] = []
        for idx, line in enumerate(source.splitlines(), 1):
            if re.search(r'"[^"]*\btons?\b[^"]*"', line, re.IGNORECASE):
                sites.append(Site(file=path, line=idx, code=90, message="Ambiguous mass unit ('tons') in UI"))
        return sites
