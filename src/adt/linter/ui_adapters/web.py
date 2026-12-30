"""Web UI adapter for HTML, JSX, TSX, Vue, and Svelte frontend files."""

import json
import re
from pathlib import Path
from adt.linter.rules_core import iter_markup_open_tags
from adt.linter.ui_models import (
    BypassPattern,
    ControlRecord,
    ScreenRecord,
    Site,
    UiFileFacts,
)
from adt.linter.ui_adapters.base import compute_source_hash, iter_project_files

TEST_ID_RE = re.compile(r"(?:data-testid|testID|id)=[\"']([^\"']+)[\"']")
DYNAMIC_TEST_ID_RE = re.compile(r"""(?:data-testid|testID|id)=\{`([a-z0-9_]+(?:\.[a-z0-9_]+)*)[._]\$\{[^}]+\}`\}""")
TOOLTIP_LITERAL_RE = re.compile(
    r"(?:<[a-z][a-z0-9-]*\b[^>]*\btitle=|<Tooltip\b[^>]*\btitle=|\bdata-tooltip=)[\"']([^\"']+)[\"']"
)
LAYOUT_HAZARD_RE = re.compile(r"position:\s*absolute|white-space:\s*nowrap;\s*overflow:\s*hidden")
COLOR_LITERAL_RE = re.compile(r"#(?:[0-9a-fA-F]{3,4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})\b|rgb\([^)]+\)|hsl\([^)]+\)")
PX_TOKEN_RE = re.compile(r"\b\d+px\b")
POSITIVE_TABINDEX_RE = re.compile(r"tabindex=[\"']([1-9][0-9]*)[\"']", re.IGNORECASE)
RAW_UNICODE_JSX_RE = re.compile(r"(?:>|\})[^<{\n\"'`]*\\u[0-9a-fA-F]{4}|\\u[0-9a-fA-F]{4}[^<}\n\"'`]*<")
UNGUARDED_MUTATION_RE = re.compile(r"onClick=\{.*?\b(?:setIsEditing\w*\(true\)|setEditing\w*\(|handleDelete\w*\(|onDelete\w*\()")
UNBOUNDED_BUTTON_MAP_RE = re.compile(r"(?:Object\.(?:keys|values|entries)\([^)]+\)|\b\w+List|\b\w+Items)\.map\(.*<button\b")
MICRO_TEXT_RE = re.compile(
    r"text-\[(?:[1-9]|10)(?:\.\d+)?px\]|"
    r"fontSize\s*=\s*(?:[\"'](?:[1-9]|10)(?:px)?[\"']|\{(?:[1-9]|10)\})|"
    r"fontSize\s*:\s*(?:[\"'](?:[1-9]|10)(?:px)?[\"']|(?:[1-9]|10)\b)|"
    r"font-size\s*:\s*(?:(?:[1-9]|10)(?:\.\d+)?px|0?\.[1-6]\d*rem)\b"
)
SVG_MAP_LINE_RE = re.compile(r"\.map\(")
SVG_COLLISION_GUARD_TOKENS = ("placedBoxes", "placed", "visibleIds", "showLabel", ".slice(", "compact", "ticks", "tick", "filter(", "topN")
AMBIGUOUS_MASS_UNIT_RE = re.compile(
    r"['\"][^'\"]*\btons?\b[^'\"]*['\"]|>\s*[^<]*\btons?\b[^<]*<|\$\{[^}]*(?:payload|mass|glow|weight)[^}]*\}\s*t\b|['\"](?:kg|mg|g|lb|lbs|oz)?(?:/\s*t|\s+t)['\"]",
    re.IGNORECASE,
)


class WebAdapter:
    name: str = "web"
    extensions: tuple[str, ...] = (
        ".html", ".htm", ".js", ".jsx", ".ts", ".tsx", ".vue", ".svelte",
        ".astro", ".mdx", ".razor", ".cshtml", ".css", ".scss", ".sass", ".less", ".pcss",
    )

    def detect(self, root: Path) -> bool:
        pkg_json = root / "package.json"
        if pkg_json.is_file():
            try:
                data = json.loads(pkg_json.read_text(encoding="utf-8"))
                deps = {**data.get("dependencies", {}), **data.get("devDependencies", {})}
                if any(k in deps for k in ("react", "vue", "svelte", "electron", "@tauri-apps/api")):
                    return True
            except (json.JSONDecodeError, OSError):
                return True
        return bool(iter_project_files(root, suffixes=(".html", ".htm", ".jsx", ".tsx", ".vue", ".svelte")))

    def extract(self, path: Path, source: str) -> UiFileFacts:
        facts = UiFileFacts()
        if path.suffix.lower() in (".css", ".scss", ".sass", ".less", ".pcss"):
            return facts

        for tag in iter_markup_open_tags(source):
            tag_low = tag.tag.lower()
            is_interactive = tag_low in ("button", "input", "select", "textarea", "a")
            if tag_low == "div":
                is_interactive = bool(
                    re.search(r'\brole=["\']button["\']|\bonClick\b|@click\b|on:click\b', tag.attrs, re.IGNORECASE)
                )
            if not is_interactive:
                continue
            if tag_low == "input" and re.search(r'\btype\s*=\s*["\']hidden["\']', tag.attrs, re.IGNORECASE):
                continue
            if tag_low in ("textarea", "input") and (
                re.search(r"\breadonly\b", tag.attrs, re.IGNORECASE)
                or re.search(r'\baria-readonly\s*=\s*["\']true["\']', tag.attrs, re.IGNORECASE)
            ):
                continue

            id_match = TEST_ID_RE.search(tag.attrs)
            dyn_match = None if id_match else DYNAMIC_TEST_ID_RE.search(tag.attrs)
            ctrl_id = (
                id_match.group(1)
                if id_match
                else (f"{dyn_match.group(1)}.dyn_{tag.line}" if dyn_match else f"{path.stem}.elem_{tag.line}")
            )
            c_hash = compute_source_hash(tag.raw)

            kind = "button" if tag_low in ("button", "div") else ("link" if tag_low == "a" else "other_interactive")
            has_tooltip = bool(re.search(r"\b(?:title|data-tooltip)=", tag.attrs, re.IGNORECASE))
            can_disable = tag_low in ("button", "input", "select", "textarea")

            facts.controls.append(
                ControlRecord(
                    id=ctrl_id,
                    kind=kind,
                    framework="web",
                    screen=path.stem,
                    file=str(path),
                    line=tag.line,
                    source_hash=c_hash,
                    tooltip_ref=ctrl_id if has_tooltip else None,
                    can_disable=can_disable,
                )
            )

        is_named_screen = any(keyword in path.name.lower() for keyword in ("page", "view", "screen", "dialog", "modal"))
        is_app_shell = path.suffix.lower() in (".html", ".htm") and ("<main" in source or 'role="tablist"' in source)
        if is_named_screen or is_app_shell:
            facts.screens.append(
                ScreenRecord(
                    id=path.stem,
                    kind="page" if ("page" in path.name.lower() or is_app_shell) else "dialog",
                    file=str(path),
                    line=1,
                )
            )

        return facts

    def test_bypass_patterns(self) -> list[BypassPattern]:
        return [
            BypassPattern(pattern=r"\.click\({\s*force:\s*true\s*}\)", description="force: true bypasses hit testing"),
            BypassPattern(pattern=r"\.dispatchEvent\(", description="dispatchEvent bypasses browser input engine"),
            BypassPattern(pattern=r"fireEvent\.", description="fireEvent used instead of real browser input"),
            BypassPattern(pattern=r"evaluate\(\s*.*\.click\(", description="Script-evaluated click bypasses UI"),
        ]

    def tooltip_literal_sites(self, path: Path, source: str) -> list[Site]:
        sites: list[Site] = []
        if "registry" in path.name.lower() or "tooltip" in path.name.lower():
            return sites
        for idx, line in enumerate(source.splitlines(), 1):
            if TOOLTIP_LITERAL_RE.search(line):
                sites.append(Site(file=path, line=idx, code=23, message="Inline web tooltip outside registry"))
        return sites

    def layout_hazards(self, path: Path, source: str) -> list[Site]:
        sites: list[Site] = []
        for idx, line in enumerate(source.splitlines(), 1):
            if LAYOUT_HAZARD_RE.search(line):
                sites.append(Site(file=path, line=idx, code=54, message="Layout hazard: absolute positioning or overflow clip"))
        return sites

    def wheel_hazards(self, path: Path, source: str) -> list[Site]:
        if path.suffix.lower() in (".css", ".scss", ".sass", ".less", ".pcss"):
            return []
        sites: list[Site] = []
        for tag in iter_markup_open_tags(source):
            if tag.tag.lower() == "input" and re.search(r'\btype=["\']number["\']', tag.attrs, re.IGNORECASE):
                if "onWheel" not in tag.attrs and "wheel" not in tag.attrs:
                    sites.append(Site(file=path, line=tag.line, code=31, message="Number input vulnerable to wheel scroll"))
        return sites

    def selectable_text_hazards(self, path: Path, source: str) -> list[Site]:
        sites: list[Site] = []
        for idx, line in enumerate(source.splitlines(), 1):
            if re.search(r"user-select:\s*none", line, re.IGNORECASE):
                sites.append(Site(file=path, line=idx, code=33, message="user-select: none prevents error/status selection"))
        return sites

    def color_literal_sites(self, path: Path, source: str) -> list[Site]:
        sites: list[Site] = []
        if "theme" in path.name.lower() or "palette" in path.name.lower() or "color" in path.name.lower():
            return sites
        for idx, line in enumerate(source.splitlines(), 1):
            if COLOR_LITERAL_RE.search(line):
                sites.append(Site(file=path, line=idx, code=28, message="Hardcoded color literal outside theme"))
        return sites

    def design_token_sites(self, path: Path, source: str) -> list[Site]:
        sites: list[Site] = []
        if "theme" in path.name.lower() or "token" in path.name.lower():
            return sites
        in_block_comment = False
        for idx, line in enumerate(source.splitlines(), 1):
            stripped = line.strip()
            if in_block_comment:
                if "*/" in stripped:
                    in_block_comment = False
                continue
            if stripped.startswith("/*"):
                if "*/" not in stripped:
                    in_block_comment = True
                continue
            if stripped.startswith(("//", "@media", "@container")):
                continue
            if PX_TOKEN_RE.search(line):
                sites.append(Site(file=path, line=idx, code=58, message="Hardcoded pixel token outside theme"))
        return sites

    def keyboard_operability_sites(self, path: Path, source: str) -> list[Site]:
        if path.suffix.lower() in (".css", ".scss", ".sass", ".less", ".pcss"):
            return []
        sites: list[Site] = []
        for tag in iter_markup_open_tags(source):
            if POSITIVE_TABINDEX_RE.search(tag.attrs):
                sites.append(Site(file=path, line=tag.line, code=64, message="Positive tabindex disrupts logical focus order"))
            elif tag.tag.lower() in ("div", "span") and re.search(r"(?:onClick|@click|on:click)=", tag.attrs, re.IGNORECASE):
                if not re.search(r"\b(?:onKeyDown|onKeyUp|role)=", tag.attrs, re.IGNORECASE):
                    sites.append(Site(file=path, line=tag.line, code=64, message="Clickable non-button element lacks role or keyboard handler"))
        return sites

    def precision_hazards(self, path: Path, source: str) -> list[Site]:
        if path.suffix.lower() in (".css", ".scss", ".sass", ".less", ".pcss"):
            return []
        sites: list[Site] = []
        for tag in iter_markup_open_tags(source):
            if tag.tag.lower() == "input" and re.search(r'\btype=["\']number["\']', tag.attrs, re.IGNORECASE):
                if re.search(r'\bstep=["\']0?\.\d{1,2}["\']', tag.attrs, re.IGNORECASE):
                    sites.append(Site(file=path, line=tag.line, code=34, message="Low literal step truncation on number input"))
        return sites

    def missing_tooltip_sites(self, path: Path, source: str) -> list[Site]:
        sites: list[Site] = []
        if path.suffix.lower() not in (".html", ".htm", ".jsx", ".tsx", ".vue", ".svelte", ".astro"):
            return sites
        icon_body_re = re.compile(
            r"^\s*(?:<(?:svg|img|i|span)\b[^>]*>\s*</(?:svg|img|i|span)>|<[A-Z]\w*Icon\b[^>]*/>)\s*</button>",
            re.IGNORECASE,
        )
        for tag in iter_markup_open_tags(source):
            if tag.tag.lower() != "button" or tag.raw.rstrip().endswith("/>"):
                continue
            tail = source[tag.end : tag.end + 300]
            if icon_body_re.match(tail):
                if not any(tok in tag.attrs for tok in ("title=", "data-tooltip=", "aria-label=")):
                    sites.append(Site(file=path, line=tag.line, code=35, message="Icon-only button missing tooltip or aria-label"))
        return sites

    def raw_unicode_escape_sites(self, path: Path, source: str) -> list[Site]:
        if path.suffix.lower() not in (".jsx", ".tsx", ".html", ".htm", ".vue", ".svelte", ".astro"):
            return []
        sites: list[Site] = []
        for idx, line in enumerate(source.splitlines(), 1):
            clean = line.split("//")[0].split("/*")[0]
            if "=>" in clean:
                continue
            if RAW_UNICODE_JSX_RE.search(clean):
                sites.append(Site(file=path, line=idx, code=80, message="Literal Unicode escape in JSX/HTML text"))
        return sites

    def unguarded_mutation_sites(self, path: Path, source: str) -> list[Site]:
        sites: list[Site] = []
        lower_name = path.name.lower()
        if not any(keyword in lower_name for keyword in ("view.", "display.", "details.")):
            return sites
        lines = source.splitlines()
        guarded_handlers: set[str] = set()
        for line_idx, def_line in enumerate(lines):
            handler_match = re.search(r"\bconst\s+(handle\w+)\s*=", def_line)
            if handler_match:
                handler_body = "\n".join(lines[line_idx:min(len(lines), line_idx + 16)])
                if "confirm(" in handler_body or "setUndoAction(" in handler_body:
                    guarded_handlers.add(handler_match.group(1))

        for idx, line in enumerate(lines, 1):
            if UNGUARDED_MUTATION_RE.search(line):
                window_text = "\n".join(lines[max(0, idx - 45):idx])
                has_guard = any(
                    token in window_text
                    for token in ("isEdit", "editMode", "isQuickEdit", "confirm(", "canEdit")
                )
                calls_guarded = any(f"{handler_name}(" in line for handler_name in guarded_handlers)
                if not has_guard and not calls_guarded:
                    sites.append(Site(file=path, line=idx, code=81, message="Unguarded mutating click handler in view component"))
        return sites

    def unbounded_collection_sites(self, path: Path, source: str) -> list[Site]:
        sites: list[Site] = []
        for idx, line in enumerate(source.splitlines(), 1):
            if UNBOUNDED_BUTTON_MAP_RE.search(line):
                if not any(k in line for k in (".slice(", "select", "limit")):
                    sites.append(Site(file=path, line=idx, code=83, message="Unbounded collection mapped to button chips"))
        return sites

    def unreset_control_sites(self, path: Path, source: str) -> list[Site]:
        if path.suffix not in (".css", ".scss", ".sass", ".less", ".pcss"):
            return []
        if path.stem.lower() not in ("index", "app", "globals", "main", "styles"):
            return []
        dark_tokens = ("#020617", "#0f172a", "#09090b", "slate-950", "slate-900", "zinc-950", "gray-950")
        if not any(tok in source for tok in dark_tokens):
            return []
        has_color_scheme = bool(re.search(r"color-scheme\s*:\s*dark", source))
        has_btn_reset = ("@tailwind base" in source) or bool(re.search(r"button[\s\S]{0,160}background(?:-color)?\s*:\s*transparent", source))
        if not (has_color_scheme and has_btn_reset):
            return [Site(file=path, line=1, code=84, message="Dark CSS missing color-scheme: dark or button background reset")]
        return []

    def micro_typography_sites(self, path: Path, source: str) -> list[Site]:
        sites: list[Site] = []
        if path.suffix not in (".tsx", ".jsx", ".html", ".htm", ".vue", ".svelte", ".astro", ".css", ".scss", ".sass", ".less", ".pcss"):
            return sites
        for idx, line in enumerate(source.splitlines(), 1):
            if MICRO_TEXT_RE.search(line):
                sites.append(Site(file=path, line=idx, code=85, message="Sub-legible micro-typography (< 11px) in UI"))
        return sites

    def svg_chart_sites(self, path: Path, source: str) -> list[Site]:
        if path.suffix not in (".tsx", ".jsx", ".vue", ".svelte") or "<svg" not in source:
            return []
        sites: list[Site] = []
        lines = source.splitlines()
        in_svg = False
        for idx, line in enumerate(lines, 1):
            if "<svg" in line:
                in_svg = True
            if in_svg and SVG_MAP_LINE_RE.search(line):
                window = "\n".join(lines[idx - 1:min(len(lines), idx + 4)])
                if "<text" in window and not any(tok in window for tok in SVG_COLLISION_GUARD_TOKENS):
                    sites.append(Site(file=path, line=idx, code=86, message="Unchecked SVG text map collision"))
            if "</svg>" in line:
                in_svg = False
        return sites

    def ambiguous_unit_sites(self, path: Path, source: str) -> list[Site]:
        if path.suffix not in (".tsx", ".jsx", ".html", ".htm", ".vue", ".svelte", ".astro"):
            return []
        sites: list[Site] = []
        for idx, line in enumerate(source.splitlines(), 1):
            clean = line.split("//")[0].strip()
            if AMBIGUOUS_MASS_UNIT_RE.search(clean):
                sites.append(Site(file=path, line=idx, code=90, message="Ambiguous mass unit ('tons' or bare 't') in UI"))
        return sites


class WebWrapperMixin:
    """Shared delegation of web UI checks for hybrid desktop wrappers."""

    _web = WebAdapter()
    _host_suffixes: tuple[str, ...] = ()

    def _skip_host(self, path: Path) -> bool:
        return path.suffix.lower() in self._host_suffixes

    def tooltip_literal_sites(self, path: Path, source: str) -> list[Site]:
        return [] if self._skip_host(path) else self._web.tooltip_literal_sites(path, source)

    def color_literal_sites(self, path: Path, source: str) -> list[Site]:
        return [] if self._skip_host(path) else self._web.color_literal_sites(path, source)

    def wheel_hazards(self, path: Path, source: str) -> list[Site]:
        return [] if self._skip_host(path) else self._web.wheel_hazards(path, source)

    def selectable_text_hazards(self, path: Path, source: str) -> list[Site]:
        return [] if self._skip_host(path) else self._web.selectable_text_hazards(path, source)

    def precision_hazards(self, path: Path, source: str) -> list[Site]:
        return [] if self._skip_host(path) else self._web.precision_hazards(path, source)

    def missing_tooltip_sites(self, path: Path, source: str) -> list[Site]:
        return [] if self._skip_host(path) else self._web.missing_tooltip_sites(path, source)

    def layout_hazards(self, path: Path, source: str) -> list[Site]:
        return [] if self._skip_host(path) else self._web.layout_hazards(path, source)

    def design_token_sites(self, path: Path, source: str) -> list[Site]:
        return [] if self._skip_host(path) else self._web.design_token_sites(path, source)

    def keyboard_operability_sites(self, path: Path, source: str) -> list[Site]:
        return [] if self._skip_host(path) else self._web.keyboard_operability_sites(path, source)

    def raw_unicode_escape_sites(self, path: Path, source: str) -> list[Site]:
        return [] if self._skip_host(path) else self._web.raw_unicode_escape_sites(path, source)

    def unguarded_mutation_sites(self, path: Path, source: str) -> list[Site]:
        return [] if self._skip_host(path) else self._web.unguarded_mutation_sites(path, source)

    def unbounded_collection_sites(self, path: Path, source: str) -> list[Site]:
        return [] if self._skip_host(path) else self._web.unbounded_collection_sites(path, source)

    def unreset_control_sites(self, path: Path, source: str) -> list[Site]:
        return [] if self._skip_host(path) else self._web.unreset_control_sites(path, source)

    def micro_typography_sites(self, path: Path, source: str) -> list[Site]:
        return [] if self._skip_host(path) else self._web.micro_typography_sites(path, source)

    def svg_chart_sites(self, path: Path, source: str) -> list[Site]:
        return [] if self._skip_host(path) else self._web.svg_chart_sites(path, source)

    def ambiguous_unit_sites(self, path: Path, source: str) -> list[Site]:
        return [] if self._skip_host(path) else self._web.ambiguous_unit_sites(path, source)
