"""Static UI motion physics, ergonomic UX laws (116-125), and anti-AI-slop rules (126-145)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Callable

from adt.linter.rules_core import build_line_offsets, offset_to_lineno

STYLE_EXTS = {".css", ".scss", ".sass", ".less", ".pcss", ".tcss"}
MARKUP_EXTS = {".html", ".htm", ".jsx", ".tsx", ".vue", ".svelte", ".astro", ".razor", ".cshtml"}
MOBILE_UI_EXTS = {".kt", ".swift", ".dart"}

# Motion / UX Craft rules (116-125)
PULSE_ACTION_RE = re.compile(
    r"(?:type\s*=\s*[\"']submit[\"']|\b(?:onSave|onApply|onCopy|handleSave|handleApply|handleSubmit)\b)"
)
PULSE_TOKEN_RE = re.compile(
    r"(?:ui-pulse-confirm|pulse-confirm|pulseConfirm|confirmPulse|pulseSuccess|"
    r"data-pulse|animate-pulse-confirm|@keyframes\s+[\w-]*pulse[\w-]*confirm)",
    re.IGNORECASE,
)
SWAP_NODE_RE = re.compile(
    r"\{[a-zA-Z0-9_.()]+\s*\?\s*<(?:section|div|form|article|aside|ul|main)\b[^:]*:\s*"
    r"<(?:section|div|form|article|aside|ul|main)\b"
)
MORPH_TOKEN_RE = re.compile(
    r"(?:ui-expand-morph|expand-morph|grid-template-rows|layoutId|"
    r"AnimatedContent|AnimatedVisibility|animateContentSize|data-morph)"
)
ICON_SWAP_RE = re.compile(
    r"\{[^{}\n]+\?\s*<\s*(?:[A-Z]\w*Icon|svg|Menu|X|Check|Copy|Sun|Moon|Play|Pause|Chevron\w*)\b[^:\n]*:\s*"
    r"<\s*(?:[A-Z]\w*Icon|svg|Menu|X|Check|Copy|Sun|Moon|Play|Pause|Chevron\w*)\b"
)
ICON_MORPH_TOKEN_RE = re.compile(r"(?:ui-icon-morph|icon-crossfade|iconCrossfade|Crossfade|filter\s*:\s*blur)")
CSS_SCROLL_RE = re.compile(r"\boverflow(?:-[xy])?\s*:\s*(?:auto|scroll)\b")
JSX_SCROLL_RE = re.compile(r"\boverflow[XY]?\s*:\s*[\"'](?:auto|scroll)[\"']|\boverflow-(?:y-)?(?:auto|scroll)\b")
RUBBER_SCROLL_RE = re.compile(
    r"(?:overscroll-behavior|ui-rubber-scroll|rubber-band|rubberBand|overscrollEffect|data-overscroll)"
)
KEYFRAME_BLOCK_RE = re.compile(r"@keyframes\s+([a-zA-Z0-9_-]+)\s*\{([^{}]*(?:\{[^{}]*\}[^{}]*)*)\}", re.DOTALL)
MASK_REVEAL_TOKEN_RE = re.compile(r"(?:clip-path|mask-image|-webkit-mask-image|ui-mask-reveal|maskReveal)")
OVERLAY_RE = re.compile(r"(?:role\s*=\s*[\"']dialog[\"']|<dialog\b|ModalBottomSheet|AlertDialog\s*\()")
FOCUS_DIM_TOKEN_RE = re.compile(
    r"(?:ui-focus-scrim|backdrop-dim|modal-scrim|scrimColor|::backdrop|\binert\b)"
)
SLOW_FREQ_CSS_RE = re.compile(
    r"(?:(?:button|input|\.tab\b|\.nav-item\b|\.chip\b)[^{]{0,60}\{[^}]*transition[^;]*\b(?:3[5-9]\d|[4-9]\d\d|0\.[3-9]\d*)m?s|\btransition\s*:\s*all\b|\btransition-all\b)",
    re.DOTALL | re.IGNORECASE,
)
FREQ_TIER_TOKEN_RE = re.compile(r"(?:data-frequency|--motion-frequent|--motion-tier|motion-tier|motionFrequency)")
FITTS_SMALL_DIM_CSS_RE = re.compile(
    r"(?:button|\.btn\b|\.cta\b|a\.btn\b)[^{]{0,50}\{[^}]*\b(?:min-)?(?:height|width)\s*:\s*(?:[1-3]\d|4[0-3])px\b",
    re.DOTALL | re.IGNORECASE,
)
FITTS_SMALL_BTN_TW_RE = re.compile(
    r"<(?:button|Button)\b[^>]*class(?:Name)?=[\"'][^\"']*\b(?:h-(?:[1-9]|10)|min-h-\[(?:[1-3]\d|4[0-3])px\])\b"
)
FLAT_CHOICE_CONTAINER_RE = re.compile(r"<(?:nav|header)\b[^>]*>[\s\S]{1,1200}?</(?:nav|header)>", re.IGNORECASE)
DISCLOSURE_TOKEN_RE = re.compile(r"(?:More options|Advanced|<details\b|DropdownMenu|data-more-options|aria-expanded)")
ASYNC_FETCH_RE = re.compile(r"(?:\basync\b[^;{]{0,80}\{[\s\S]{0,600}?\b(?:fetch|invoke)\s*\()")
OPTIMISTIC_STATE_RE = re.compile(r"(?:setPending|setLoading|setBusy|isLoading|aria-busy|optimistic)")
SLOW_INTERACTION_CSS_RE = re.compile(
    r"(?:transition(?:-duration)?|animation(?:-duration)?)\s*:[^;\n]*?(?:\b(?:[4-9]\d{2}|[1-9]\d{3})ms|(?<![.\d])0\.[5-9]\d*s|(?<![.\d])[1-9](?:\.\d*)?s)"
)

# 20 Anti-AI-Slop rules (126-145)
BUTTON_ARROW_RE = re.compile(
    r"(?:<button\b[^>]*>[^<]*(?:\u2192|\u2190|->|&rarr;|<ArrowRight|<ArrowForward)[\s\S]{0,80}?</button>|"
    r"\b(?:OutlinedButton|TextButton|Button)\s*\([^)]*\)\s*\{[\s\S]{0,120}?(?:ArrowForward|\u2192|->))",
    re.IGNORECASE,
)
DOT_CHAIN_RE = re.compile(
    r"(?:[A-Za-z0-9/+-]{2,20}\s*(?:\u00b7|\u2022|&middot;|&bull;)\s*){2,}[A-Za-z0-9/+-]{2,20}"
)
EYEBROW_RE = re.compile(
    r"(?:\bclass(?:Name)?\s*=\s*[\"'][^\"']*\b(?:eyebrow|section-kicker|hero-kicker)\b|\.\s*(?:eyebrow|section-kicker)\b|"
    r"uppercase[^\"']{0,60}tracking-(?:wider|widest|\[0\.))"
)
CREAM_BG_RE = re.compile(
    r"(?:#(?:f5f0e8|fdfbf7|faf7f2|fefae0|f8f4ec|f9f6f0|fffbeb|faf8f5)\b|\bbg-(?:amber|stone)-50\b)",
    re.IGNORECASE,
)
ITALIC_HEADLINE_RE = re.compile(
    r"<h[1-3]\b[^>]*>[\s\S]{0,160}?(?:<(?:em|i)\b|<span[^>]*italic)[\s\S]{0,80}?</h[1-3]>",
    re.IGNORECASE,
)
SPARKLE_SLOP_RE = re.compile(r"(?:\u2728|\\u2728|\bSparkles\b|\bSparkleIcon\b|\bAutoAwesome\b)")
CARD_TAG_RE = re.compile(r"(?:\bclass(?:Name)?\s*=\s*[\"'][^\"']*\bcard\b|<Card\b|\bCard\s*\()")
QUIET_COPY_RE = re.compile(r">\s*[^<{]*\bquiet(?:ly)?\b[^<}]*<|[\"'][^\"']*\bquiet(?:ly)?\b[^\"']*[\"']", re.IGNORECASE)
NUMBERED_SEC_RE = re.compile(
    r"(?:<h[1-4]\b[^>]*>\s*(?:<span[^>]*>)?\s*0[1-9]\b|\b(?:section-number|step-num|step-badge)\b)"
)
PULSING_GREEN_DOT_RE = re.compile(
    r"(?:animate-(?:pulse|ping)[^\"']*(?:green|emerald)|(?:green|emerald)[^\"']*animate-(?:pulse|ping)|"
    r"\.(?:live-dot|status-dot)\s*\{[^}]*animation\s*:)",
    re.IGNORECASE,
)
HERO_GLOW_RE = re.compile(
    r"(?:\b(?:blur-3xl|blur-2xl)\b|\.(?:hero-glow|glow-blob)\b|filter\s*:\s*blur\((?:[4-9]\d|\d{3})px\))"
)
INSTRUMENT_SERIF_RE = re.compile(r"Instrument\s+Serif|instrument-serif", re.IGNORECASE)
COLORED_LEFT_BORDER_RE = re.compile(
    r"(?:\bborder-l-[248]\b|border-left\s*:\s*[2-9]px\s+solid\s+(?!transparent\b))"
)
THREE_ICON_CARDS_RE = re.compile(
    r"(?:\bgrid-cols-3\b|grid-template-columns\s*:\s*repeat\(\s*3)[\s\S]{0,600}?(?:\bcard\b|<svg|<Icon)",
    re.IGNORECASE,
)
PILL_ABOVE_H1_RE = re.compile(
    r"(?:\b(?:rounded-full|hero-pill)\b)[\s\S]{0,180}?<h1\b",
    re.IGNORECASE,
)
REAL_HYPE_COPY_RE = re.compile(r">\s*[^<{]*\breal\b[^<}]*<|\bText\s*\(\s*\"[^\"]*\breal\b[^\"]*\"", re.IGNORECASE)
MADE_UP_STATS_RE = re.compile(
    r"(?:\b(?:99\.9\d*%|10x\s+faster\b|100x\b|(?:Lorem\s+ipsum|Acme\s+Inc|John\s+Doe)\b)|10,000\+|50k\+|100k\+|\$123,456\b|\b(?:hero-stats|vanity-stat)\b)",
    re.IGNORECASE,
)
TWO_WORD_SENTENCE_RE = re.compile(r"\b[A-Z][a-z]{1,12}\s+[a-z]{2,12}\.\s+[A-Z][a-z]{1,12}\s+[a-z]{2,12}\.")
SCROLL_FADE_RE = re.compile(
    r"(?:IntersectionObserver[\s\S]{0,180}?(?:opacity|fade)|\bwhileInView\s*=|\bdata-aos\s*=|\b(?:fade-on-scroll|reveal-on-scroll)\b)"
)
DITHERING_SLOP_RE = re.compile(r"(?:feTurbulence|fractalNoise|\bdither-overlay\b|\bgrain-overlay\b|\bbayerMatrix\b)", re.IGNORECASE)


def _is_ui_craft_target(path: Path, source: str) -> bool:
    name_low = path.name.lower()
    if (
        name_low.startswith(("test_", "capture_"))
        or ".test." in name_low
        or ".spec." in name_low
        or any(part in ("tests", "test", "__tests__", "templates", "ui_adapters", "scripts") for part in path.parts)
    ):
        return False
    suf = path.suffix.lower()
    if suf in STYLE_EXTS or suf in MARKUP_EXTS:
        return True
    if suf == ".kt":
        return "@Composable" in source or "androidx.compose" in source
    if suf == ".xml":
        return any(part in ("layout", "values", "drawable") for part in path.parts) or "<Button" in source
    if suf in MOBILE_UI_EXTS:
        return True
    if suf in (".js", ".ts"):
        return "<" in source or "IntersectionObserver" in source or "feTurbulence" in source
    return False


def scan_ui_craft_file(
    path: Path,
    source: str,
    lines: list[str],
    violations: list[tuple[Path, int, int]],
    suppressed_fn: Callable[[str, int | None], bool],
) -> None:
    """Scan a UI component or stylesheet for Rules 116-145."""
    if not _is_ui_craft_target(path, source):
        return
    suf = path.suffix.lower()
    offsets = build_line_offsets(source)

    def _emit(line_no: int, code: int) -> None:
        txt = lines[line_no - 1] if 0 < line_no <= len(lines) else ""
        if not suppressed_fn(txt, code):
            violations.append((path, line_no, code))

    # 116: Action handler / submit without confirmation pulse token
    for match in PULSE_ACTION_RE.finditer(source):
        if not PULSE_TOKEN_RE.search(source):
            _emit(offset_to_lineno(offsets, match.start()), 116)
            break

    # 117: Inline DOM swap without morph/expand transition
    for match in SWAP_NODE_RE.finditer(source):
        win = source[max(0, match.start() - 120) : min(len(source), match.end() + 120)]
        if not MORPH_TOKEN_RE.search(win):
            _emit(offset_to_lineno(offsets, match.start()), 117)

    # 118: Icon state swap without blur crossfade transition
    for match in ICON_SWAP_RE.finditer(source):
        win = source[max(0, match.start() - 100) : min(len(source), match.end() + 100)]
        if not ICON_MORPH_TOKEN_RE.search(win):
            _emit(offset_to_lineno(offsets, match.start()), 118)

    # 119: Scroll container lacking rubber-band overscroll physics
    if suf in STYLE_EXTS:
        for match in CSS_SCROLL_RE.finditer(source):
            block = source[source.rfind("{", 0, match.start()) : source.find("}", match.end()) + 1]
            if not RUBBER_SCROLL_RE.search(block) and not RUBBER_SCROLL_RE.search(source):
                _emit(offset_to_lineno(offsets, match.start()), 119)
    else:
        for match in JSX_SCROLL_RE.finditer(source):
            win = source[max(0, match.start() - 80) : min(len(source), match.end() + 80)]
            if not RUBBER_SCROLL_RE.search(win):
                _emit(offset_to_lineno(offsets, match.start()), 119)

    # 120: Fade-only keyframe without clip-path/mask reveal
    if suf in STYLE_EXTS or "<style" in source:
        for match in KEYFRAME_BLOCK_RE.finditer(source):
            k_name = match.group(1).lower()
            k_body = match.group(2)
            if any(tok in k_name for tok in ("enter", "reveal", "fade", "show", "open")):
                if "opacity" in k_body and not MASK_REVEAL_TOKEN_RE.search(k_body):
                    _emit(offset_to_lineno(offsets, match.start()), 120)

    # 121: Overlay / modal without focus dimming / scrim
    for match in OVERLAY_RE.finditer(source):
        if not FOCUS_DIM_TOKEN_RE.search(source):
            _emit(offset_to_lineno(offsets, match.start()), 121)
            break

    # 122: Slow transitions on high-frequency controls without frequency scaling
    for match in SLOW_FREQ_CSS_RE.finditer(source):
        if not FREQ_TIER_TOKEN_RE.search(source):
            _emit(offset_to_lineno(offsets, match.start()), 122)

    # 123: Fitts's Law small interactive target (<44px)
    for pat in (FITTS_SMALL_DIM_CSS_RE, FITTS_SMALL_BTN_TW_RE):
        for match in pat.finditer(source):
            _emit(offset_to_lineno(offsets, match.start()), 123)

    # 124: Hick's Law choice overload (>6 flat choices without disclosure menu)
    for match in FLAT_CHOICE_CONTAINER_RE.finditer(source):
        segment = match.group(0)
        btn_count = len(re.findall(r"<(?:button|NavLink|a)\b|role=[\"']tab[\"']", segment))
        if btn_count > 6 and not DISCLOSURE_TOKEN_RE.search(segment):
            _emit(offset_to_lineno(offsets, match.start()), 124)

    # 125: Doherty threshold (async UI call without pending state, or slow >400ms transition)
    for match in ASYNC_FETCH_RE.finditer(source):
        if not OPTIMISTIC_STATE_RE.search(match.group(0)):
            _emit(offset_to_lineno(offsets, match.start()), 125)
    if suf in STYLE_EXTS:
        for match in SLOW_INTERACTION_CSS_RE.finditer(source):
            _emit(offset_to_lineno(offsets, match.start()), 125)

    # 126-145: Anti-AI-slop rules
    multiline_checks: tuple[tuple[re.Pattern[str], int], ...] = (
        (BUTTON_ARROW_RE, 126),
        (DOT_CHAIN_RE, 127),
        (EYEBROW_RE, 128),
        (CREAM_BG_RE, 129),
        (ITALIC_HEADLINE_RE, 130),
        (SPARKLE_SLOP_RE, 131),
        (QUIET_COPY_RE, 133),
        (NUMBERED_SEC_RE, 134),
        (PULSING_GREEN_DOT_RE, 135),
        (HERO_GLOW_RE, 136),
        (INSTRUMENT_SERIF_RE, 137),
        (COLORED_LEFT_BORDER_RE, 138),
        (THREE_ICON_CARDS_RE, 139),
        (PILL_ABOVE_H1_RE, 140),
        (REAL_HYPE_COPY_RE, 141),
        (MADE_UP_STATS_RE, 142),
        (TWO_WORD_SENTENCE_RE, 143),
        (SCROLL_FADE_RE, 144),
        (DITHERING_SLOP_RE, 145),
    )
    for pattern, code in multiline_checks:
        for match in pattern.finditer(source):
            _emit(offset_to_lineno(offsets, match.start()), code)

    # 132: Everything wrapped in uniform cards (>=4 occurrences per component file)
    card_hits = list(CARD_TAG_RE.finditer(source))
    if len(card_hits) >= 4:
        _emit(offset_to_lineno(offsets, card_hits[3].start()), 132)
