"""Rule definitions, legends, patterns, and classification tables for ai-linter."""

from pathlib import Path
import re

from adt.linter.polyglot_rules import DOC_EXTENSIONS

REPORT_PATH = Path(__file__).parent / "lint_report.txt"
_DEFAULT_CACHE_PATH = Path(__file__).parent / ".lint_cache.json"

LEGEND = {
    1: "Em dash present. Rewrite the sentence fully; do not just swap punctuation.",
    2: "Non-standard unicode character (curly quote, ellipsis, en dash, nbsp, etc). Replace with plain ASCII.",
    3: "Emoji present. Remove entirely.",
    4: "AI-style filler/transition/hype phrase. Delete or rewrite plainly.",
    5: "Negative-parallelism construction ('not X, it's Y' / 'not just X but Y'). Rewrite as a direct statement.",
    6: "Vague/unsupported attribution ('some argue', 'studies show'). Replace with a specific, sourced statement or delete.",
    7: "Reasoning/history comment (explains why or references old behavior). Rewrite to state only what the code does now.",
    8: "Backwards-compatibility / legacy / deprecated construct. Delete the shim; there is only one version.",
    9: "Bare except or empty catch-all clause (except:, catch {}, Err(_) => {}). Specify explicit error handling.",
    10: "Empty stub function or except/catch block (pass or {}). Implement logic or raise NotImplementedError.",
    11: "Missing type annotation or explicit 'any' on function signature. Add parameter and return annotations.",
    12: "Import or include not at top of file. Move it to the top-level import block.",
    13: "Import or include performed inside a function body. Move to top unless justified with noqa.",
    14: "Mutable default argument. Use None/sentinel as default and assign inside the function.",
    15: "Loose or legacy null comparison ('== None', '== null', '== NULL'). Use 'is None', '=== null', or nullptr.",
    16: "Legacy string formatting (.format(), %, sprintf, util.format). Use f-strings, template literals, or safe formatting.",
    17: "Comment block longer than 2 lines without a long-comment-ok marker. Condense to <= 2 lines.",
    18: "Docstring excessively long. Shorten while keeping it clear.",
    19: "Excessive boldface/title-case heading pattern typical of AI-generated docs. Rewrite plainly.",
    20: "Duplicate/near-duplicate code block. Consolidate into a single reusable function.",
    21: "Unused function, method, or import. Remove it or suppress with noqa: 21.",
    22: "Import performed inside try/catch block. Move dependencies to top-level imports.",
    23: "Tooltip text passed as an inline literal string. Import it from a central tooltip or strings registry instead.",
    24: "TODO/FIXME/HACK/XXX comment left in code. Resolve it or file a tracked issue and remove the comment.",  # noqa: 91
    25: "Leftover debug print/console call (print, console.log, fmt.Println, println!, std::cout, Debug.WriteLine). Use logging or remove.",
    26: "Hardcoded absolute filesystem path. Use a relative path or a configured constant.",
    27: "Exception caught and re-thrown without chaining the original error ('raise ... from' or '{ cause }').",
    28: "Hardcoded color literal outside the theme/palette module. Use theme tokens instead.",
    29: "Dead file: nothing in the scanned tree imports it. Delete it or suppress with noqa: 29 (whole-folder scan only).",
    30: "Circular import: this file participates in an import cycle. Break the cycle (whole-folder scan only).",
    31: "Unprotected numeric spin/number input (QSpinBox, <input type='number'>, GtkSpinButton, NumericUpDown) vulnerable to wheel scroll.",
    32: "OS-specific API/command used in a function or file not scoped to one platform. Guard by platform or suppress with noqa: 32.",
    33: "Instructional/status text or dialog label is non-selectable (missing TextSelectableByMouse, user-select, SelectableText, textIsSelectable).",
    34: "Low literal precision truncation (setDecimals, step, toFixed, DecimalPlaces) on numeric input. Preserve precision or suppress with noqa: 34.",
    35: "Interactive UI control (button, input, action, IconButton, ImageButton) lacks a tooltip or accessible hint.",
    36: "LLM internal metadata bug or citation artifact (oaicite, [cite: X], 【X】, turn0search0, utm_source=chatgpt). Remove artifact entirely.",
    37: "Conversational AI filler or salutation ('certainly!', 'here is the updated', 'hope this helps'). Remove conversational filler.",
    38: "Non-descriptive or generic variable name (single-letter or vague identifier). Use a descriptive identifier.",
    39: "Collapsed complex equation (un-decomposed multi-operation formula) or developer typo/misspelling.",
    40: "AI docstring bloat on simple function (Args/Returns on short helpers) or standard linter violation (ruff).",
    41: "Heavy AI divider banners (######, ======). Remove or replace with simple comment.",
    42: "Cryptic micro-optimization in loop or comprehension (nested walrus / multi-conditional generator).",
    43: "Duplicate literal keys in dict/object literal or duplicate CSS properties in rule block.",
    44: "Artificial equation line break (splitting expression across lines unnecessarily when under 140 chars).",
    45: "Over-engineered OOP in numerical code (unnecessary ABC/metaclass for simple mathematical POD).",
    46: "Control without stable ID matching id_pattern. Assign a unique stable ID (screen.action format).",
    47: "Control never pressed with real input in evidence (or missing ui_evidence.json for project with UI).",
    48: "Test bypasses the UI under ui_globs (calling handler directly, emitting signal, force: true).",
    49: "No assertion after interaction in UI test function. Require at least one non-trivial assertion.",
    50: "Enabled and disabled states not both exercised for control marked can_disable in manifest.",
    51: "Combination gap. Missing required ordered pairs, ordered triples, or state vectors in ui_evidence.json.",
    52: "Tooltip registry hygiene: orphan entry, duplicate text, or style violation.",
    53: "Layout failure in evidence: element overlap, clipping, truncation, occlusion, or off-screen bounds.",
    54: "Layout hazard in source: fixed geometry, position: absolute, or overflow clip without scroll container.",
    55: "Missing accessible name: icon-only control or input lacking accessible label or contentDescription.",
    56: "Target below minimum touch size (24x24 px web, 44x44 pt iOS, 48x48 dp Android).",
    57: "Contrast failure in theme tokens: foreground/background pair fails WCAG minimum ratio.",
    58: "Design token literal: hardcoded pixel, dp, sp, or dimension literal outside theme module.",
    59: "User-visible string literal: label, title, or message hardcoded inline outside strings module.",
    60: "Sentence built by string concatenation or template assembly. Use translation templates.",
    61: "Raw exception text or traceback shown directly to user in dialog, toast, or alert.",
    62: "Blocking call in UI handler: sleep, synchronous I/O, or subprocess execution on UI thread.",
    63: "Missing global exception hook or visible error surface (sys.excepthook, window.onerror, ErrorBoundary, UnhandledException).",
    64: "Keyboard operability failure: positive tabindex, NoFocus/focusable=false, or non-keyboard clickable element.",
    65: "Shortcut conflict: duplicate keyboard shortcut bound in same scope or system shortcut shadowed.",
    66: "Dialog defaults: dialog missing default button, enter submission, or escape cancellation.",
    67: "Destructive action without confirmation or undo capability.",
    68: "Double submit: submit-like control lacks debouncing or in-flight disabled state.",
    69: "Elided or truncated text lacks full-text tooltip in registry.",
    70: "Window bounds hazard: top-level window missing minimum size or unrestricted multi-monitor restore.",
    71: "Latency budget exceeded: interaction response time exceeds 100 ms frame threshold.",
    72: "Memory leak detected: live widget/node count fails to return to baseline after open/close cycles.",
    73: "Startup flash or missing skeleton during delayed application initialization.",
    74: "Missing state matrix: view with asynchronous data loading lacks registered state variants.",
    75: "Reduced motion preference ignored: animations lack toggle or prefers-reduced-motion media query.",
    76: "Disabled control lacks visible or accessible explanation in tooltip registry.",
    77: "Locale and scale matrix not run: missing pseudo-locale, right-to-left, or font scale test cells.",
    78: "Bridge mismatch: exposed backend method uncalled or frontend calls undefined bridge channel.",
    79: "Label style inconsistency: mixed casing, trailing periods, or inconsistent action verbs.",
    80: "Literal Unicode escape sequence (e.g. \\u00D7) rendered literally in UI markup text. Use UTF-8 character or expression.",
    81: "Unguarded mutating click handler in view-only component. Gate with an explicit edit mode state or confirmation.",
    82: "Silent fallback pass-through in domain transformer. Fallback to parsing raw text rather than returning unparsed strings silently.",
    83: "Unbounded option chip collection. Map over dynamic collections using select, pagination, or search instead of raw buttons.",
    84: "Unreset browser control styling or missing dark color-scheme in root CSS. Declare color-scheme: dark and button background reset.",
    85: "Sub-legible micro-typography (< 11px/pt/sp) in UI or SVG. Use >= 12px/pt/sp for readable UI text.",
    86: "Unchecked SVG text map collision. Guard mapped <text> nodes inside <svg> against bounding-box overlap.",
    87: "Stale embedded frontend bundle or release binary. Rebuild dist/ assets and executable after source edits.",
    88: "Desktop local-server entrypoint missing lifecycle handlers (shutdown/heartbeat, console close, or --self-test).",
    89: "Release workflow triggers only on tags without push/pull_request coverage, uses a static 'latest' tag_name, signs Android release with debug key or allows cleartext traffic, or leaves superseded root scripts.",
    90: "Ambiguous mass unit ('tons', 'ton', or bare 't') in UI display. Use explicit 'lbs' or 'kg'.",
    91: "Custom user linter rule violation (banned term/pattern in linter_custom.yaml). Remove or replace the flagged pattern.",
    92: "Unsafe dynamic code execution (eval, exec, new Function, innerHTML, system(), popen(), shell=True). Use safe parsers or structured arguments.",
    93: "Insecure deserialization or YAML loading (yaml.load without SafeLoader, pickle.loads, ObjectInputStream, unserialize). Use safe loaders.",
    94: "SQL injection hazard (raw string interpolation or concatenation in SQL query). Use parameterized query execution.",
    95: "Hardcoded secret or credential token (API key, token, or private key). Load credentials from environment variables.",
    96: "Phantom or tautological test assertion (assert True, expect(true).toBe(true), or empty test body). Write verifiable assertions.",
    97: "AI hallucinated placeholder token (your_api_key_here, todo_insert_key, fake_token). Replace with genuine config.",
    98: "Accessibility or UI structure hazard in markup component (img without alt, button without type, map without key).",
    99: "AI deferred stub in production code (TODO: implement, AI placeholder, or incomplete implementation).",
    100: "Hallucinated or invalid standard library/framework import (non-existent module or incorrect type import).",
    101: "Missing required repo standard file (README.md, LICENSE, SECURITY.md, THIRD_PARTY_NOTICES.md, AGENTS.md, docs/USER_GUIDE.md, docs/DEVELOPMENT.md, ci.yml) or banned root clutter present.",
    102: "README.md violates canonical user-first layout (<=120 lines, assets/logo.png, ## Download, ## Screenshots with real local images, ## Documentation ordered User -> Developer -> Legal, and trailing ## Safety & Disclaimers).",
    103: "README.md leaks internal engineering details (checksums/SHA256SUMS, CI/CD workflow prose, git clone, test runners, or build commands).",
    104: "Markdown file uses unlinked backticked doc filename or docs/*.md lacks a '## Related Documentation' footer linking back to ../README.md.",
    105: "README.md ## Download table duplicates platforms or offers multiple assets per single platform without compatibility waiver.",
    106: "Missing conditional companion guide (docs/APK_INSTALLATION.md, docs/INSTALLATION.md, docs/UV_INSTALLATION.md, or docs/OPENFOAM_INSTALLATION.md).",
    107: "Dual branding missing or identical: assets/logo.png and cropped text-free assets/icon.png (plus .ico for Windows) must both exist and differ.",
    108: "CI/CD parity violation: require single .github/workflows/ci.yml with push+PR triggers, no paths-ignore on docs, strict linter + link checker, and semantic vX.Y.Z release (prerelease: false, make_latest: true).",
    109: "License or security policy inconsistency: LICENSE must be MIT (Copyright (c) 2026 DontKwo) and SECURITY.md must cover main-only releases and fork warnings.",
    110: "Installation or developer guide missing explicit per-platform headings (### Windows, ### macOS, ### Linux).",
    111: "Disallowed desktop GUI toolkit import (tkinter, PyQt5/6, PySide2/6, wx). Use the unified WebView architecture.",
    112: "Desktop binary build missing --self-test verification flag in CI or entrypoint.",
    113: "AI structural telling (4+ consecutive bold-lead bullets, staged opener, or forced triad). Rewrite plainly.",
    114: "Empty or assertionless test function. Add genuine assertions verifying observable behavior.",
    115: "Unhandled frontend fetch() error path or missing response.ok check. Handle errors in UI.",
    116: "Action or submit control missing success confirmation pulse feedback (ui-pulse-confirm).",
    117: "UI state swapped abruptly in place without layout/expand morphing transition.",
    118: "Icon state toggled without blurred crossfade morph transition.",
    119: "Scroll container missing rubber-band overscroll physics (overscroll-behavior or bounce helper).",
    120: "Fade-only reveal animation lacking clip-path or mask-image entrance.",
    121: "Overlay, modal, or drawer missing focus staging and dimmed backdrop scrim.",
    122: "Repetitive control animation ignores frequency-of-use scaling or motion tiers.",
    123: "Fitts's Law violation: primary or interactive button target below 44px minimum.",
    124: "Hick's Law choice overload: >6 flat menu/toolbar buttons without 'More options' disclosure.",
    125: "Doherty Threshold violation: async UI call lacks pending feedback or response exceeds 400ms.",
    126: "AI slop: arrows inside generic buttons (->, right arrow, ArrowRight).",
    127: "AI slop: little dots separating words in UI copy or chips.",
    128: "AI slop: stacked uppercase tracked eyebrow labels above headings.",
    129: "AI slop: cream or beige default background (#f5f0e8, #fdfbf7, #faf7f2, bg-amber-50).",
    130: "AI slop: single italic word styling inside a headline.",
    131: "AI slop: sparkle icons or sparkle Unicode glyphs.",
    132: "AI slop: wrapping everything in identical bordered cards (>= 4 per view).",
    133: "AI slop: hype word 'quiet' or 'quietly' inside visible UI copy.",
    134: "AI slop: decorative numbered section prefixes (01, 02, 03).",
    135: "AI slop: pulsing green status dots (animate-pulse / live-dot).",
    136: "AI slop: blurry glow blobs behind hero containers (blur-3xl glow).",
    137: "AI slop: Instrument Serif typography in styles or imports.",
    138: "AI slop: decorative colored left borders (border-l-4, border-left solid).",
    139: "AI slop: three icon cards arranged in a boilerplate 3-column grid row.",
    140: "AI slop: pill badge floating directly above an h1 headline.",
    141: "AI slop: hype word 'real' inside visible UI copy.",
    142: "AI slop: made-up static hero vanity statistics (99.9%, 10x faster, 10,000+).",
    143: "AI slop: choppy consecutive two-word tagline sentences.",
    144: "AI slop: sections fading in on scroll via IntersectionObserver/whileInView.",
    145: "AI slop: decorative dithering or feTurbulence noise overlays.",
    146: "Startup bloat: eager heavy library import at Python GUI/CLI entrypoint top level.",
    147: "Hot-path penalty: uncached static catalog parse, loop subprocess/SQL connect, or unbounded SQL LIKE.",
    148: "Bundle bloat: embedded base64 raster inside SVG, unstripped Cargo GUI release, or untrimmed PyInstaller.",
    149: "UI visual check gap: unstyled raw native file input or missing screenshot/layout verification in CI.",
    150: "UI layout regression: dark-mode light surface leak or fixed bottom bar clipping scrollable content.",
    151: "Fake or lazy UI: hardcoded 'Connected'/toast stub, generic 'converted' export name, or inline setup wall.",
    152: "Windows console flash: GUI binary or subprocess launcher missing windows_subsystem, --windowed, or CREATE_NO_WINDOW.",
    153: "CI and release drift: configure-pages without enablement, tag-only release skipping main, curl without -f, incompatible OS job, or README asset mismatch.",
    154: "Unrendered LaTeX: raw TeX backslash commands inside plain UI labels/cards without KaTeX/MathJax.",
    155: "Test weakening or run-on prose: commented-out/unjustified test skips or multi-semicolon AI run-on sentences.",
}

TOOLTIP_TARGET_CLASSES = {
    "QPushButton", "QToolButton", "QCheckBox", "QRadioButton",
    "QComboBox", "QAction", "NoScrollSpinBox", "NoScrollDoubleSpinBox",
    "ClickableImagePreview",
}

DIALOG_BASE_NAMES = {"QDialog", "QWizard", "QWizardPage"}
SPINBOX_EXEMPT_FILES = {"spinbox.py"}
SPINBOX_MAX_DECIMALS = 10
PLATFORM_NAME_KEYWORDS = ("windows", "win32", "linux", "macos", "darwin", "posix")

OS_SPECIFIC_RE = re.compile(  # noqa: 32
    r"winreg|ctypes\.windll|os\.startfile|win32com|win32api|win32con|pywintypes|"  # noqa: 32
    r"HKEY_CURRENT_USER|HKEY_LOCAL_MACHINE|SHOpenWithDialog|"  # noqa: 32
    r"AppKit|NSWorkspace|CoreFoundation|LaunchServices|"  # noqa: 32
    r"xdg-mime|xdg-open|osascript|duti|launchctl|defaults write|reg\.exe",  # noqa: 32
    re.IGNORECASE,
)

SUPPORTED_EXTENSIONS = {
    ".py", ".md", ".txt", ".rst",
    ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs",
    ".html", ".htm", ".css", ".scss", ".sass", ".less", ".pcss",
    ".vue", ".svelte", ".astro", ".mdx", ".razor", ".cshtml", ".svg",
    ".rs", ".go", ".c", ".cpp", ".cc", ".cxx", ".h", ".hpp", ".hh", ".m", ".mm", ".cu", ".cuh",
    ".java", ".kt", ".kts", ".cs", ".fs", ".dart", ".swift", ".rb", ".php", ".lua", ".zig",
    ".scala", ".groovy", ".ex", ".exs", ".hs", ".jl", ".r", ".f90", ".f95", ".sql",
    ".sh", ".bash", ".zsh", ".fish", ".ps1", ".psm1", ".bat", ".cmd",
    ".ui", ".qml", ".xml", ".kv", ".tcss", ".xaml", ".axaml", ".slint", ".blp", ".glade", ".fxml",
}

EXCLUDED_DIRS = {
    ".venv", "venv", ".toolchain", "node_modules", ".git", "__pycache__",
    ".pytest_cache", ".mypy_cache", ".ruff_cache", ".tox", ".nox", ".eggs",
    "dist", "build", ".next", ".nuxt", ".cache", ".turbo", "out",
    "target", "vendor", "Pods", "obj", "coverage", "htmlcov",
    "wasm-pkg", ".wasm-pkg",
    ".ai_checkpoints", "references", "reference", "frontend_dist", "gui_dist",
}

UNICODE_BAD = {
    "\u2014": 1,
    "\u2013": 2,
    "\u2018": 2, "\u2019": 2,
    "\u201c": 2, "\u201d": 2,
    "\u2026": 2,
    "\u00a0": 2,
    "\u200b": 2,
    "\ufeff": 2,
    "\u2022": 2,
    "\u2032": 2, "\u2033": 2,
    "\u00ad": 2,
}

class _EmojiMatcher:
    """Linear-time emoji and symbol range matcher."""

    _RANGES: tuple[tuple[int, int], ...] = (
        (0x1F300, 0x1FAFF),
        (0x2600, 0x27BF),
        (0x1F1E6, 0x1F1FF),
        (0x2190, 0x21FF),
        (0x2B00, 0x2BFF),
    )

    @classmethod
    def _is_flagged(cls, ch: str) -> bool:
        cp = ord(ch)
        return any(lo <= cp <= hi for lo, hi in cls._RANGES)

    @classmethod
    def search(cls, text: str) -> re.Match[str] | None:
        for ch in text:
            if cls._is_flagged(ch):
                return re.search(re.escape(ch), text)
        return None

    @classmethod
    def sub(cls, replacement: str, text: str) -> str:
        return "".join(replacement if cls._is_flagged(ch) else ch for ch in text)


EMOJI_RE = _EmojiMatcher()

AI_PHRASES = [
    "serves as a", "serves as an", "serves as the", "stands as a", "stands as an",
    "stands as the", "functions as a", "functions as an", "operates as a", "operates as an",
    "marks a pivotal", "marks a significant", "marks the beginning", "marks the transition",
    "represents a pivotal", "represents a significant", "represents a major",
    "acts as a cornerstone", "acts as a beacon", "acts as a testament", "acts as a catalyst",
    "serves to highlight", "serves to underscore", "serves to illustrate", "serves to demonstrate",
    "boasts a wide", "boasts an impressive", "boasts a diverse", "boasts a rich",
    "boasts features", "boasts state-of-the-art", "boasts a", "boasts an", "boasts the",
    "aligns with the", "align with the", "resonates with", "resonate with",
    "cultivating a", "cultivating an", "cultivating the", "fostering a", "fostering an",
    "symbolizing its ongoing", "symbolizing its enduring", "symbolizing its lasting",
    "reflects the ongoing", "underscores the enduring", "bolstered by", "bolstering the",
    "pivotal moment", "pivotal role", "pivotal turning point", "pivotal milestone",
    "enduring legacy", "lasting legacy", "indelible mark", "indelible impression",
    "transformative power", "transformative impact", "transformative era",
    "rich tapestry", "intricate tapestry", "cultural tapestry", "historical tapestry",
    "testament to the", "stands as a testament", "serves as a testament", "living testament",
    "solidify its role", "solidified its role", "solidify its place", "solidified its status",
    "cementing its status", "cemented its place", "cementing its reputation",
    "carved out a niche", "carving out a niche", "beacon of hope", "beacon of innovation",
    "cornerstone of modern", "cornerstone of the", "linchpin of the", "bedrock of modern",
    "watershed moment", "heralded a new", "ushered in a new", "ushering in an era",
    "left an indelible", "resonant legacy", "defining chapter", "golden age of",
    "part of a broader movement", "part of a larger trend", "reflects a broader shift",
    "contributes to the broader", "contribute to the broader", "broader reflection on",
    "prompts broader reflection", "prompted broader reflection", "generated debate about",
    "generated considerable debate", "sparked discussion on", "sparked intense debate",
    "raising philosophical questions", "raises important questions", "shaped emerging policy",
    "shaping the discourse", "participated in public discussions", "intertwined with the",
    "inextricably linked", "deeply intertwined", "closely tied to the broader",
    "situated at the intersection", "at the crossroads of", "at the nexus of",
    "a delicate balance between", "striking a balance between", "a dynamic interplay",
    "intricate dynamics", "intricacies of", "symbiotic relationship", "symbiotic interplay",
    "groundbreaking", "cutting-edge", "game-changer", "game changer", "revolutionary",
    "state-of-the-art", "world-class", "unparalleled", "unrivaled", "second to none",
    "unwavering commitment", "unwavering dedication", "unwavering support",
    "meticulously crafted", "meticulously designed", "meticulously planned", "meticulous attention to",
    "robust solution", "robust framework", "robust architecture", "robust ecosystem",
    "holistic approach", "holistic view", "holistic perspective", "paradigm shift",
    "synergy", "synergies", "synergistic", "unlock the potential", "unlocking the potential",
    "unleash the power", "unleashing the potential", "harness the power", "harnessing the power",
    "empower users", "empowering individuals", "spearheaded the", "spearheading the",
    "trailblazing", "visionary leadership", "seamless integration", "seamlessly integrated",
    "seamlessly blends", "seamlessly connects", "seamlessly navigates", "bespoke solution",
    "breathtaking", "awe-inspiring", "tour de force", "redefining the landscape",
    "supercharge your", "elevate your workflow", "quantum leap", "poised to revolutionize",
    "poised to", "poised for",
    "in summary,", "in conclusion,", "to summarize,", "to sum up,", "overall,",
    "all in all,", "at its core,", "in essence,", "needless to say,", "it goes without saying",
    "with that said,", "with that being said,", "that being said,", "all things considered,",
    "at the end of the day,", "first and foremost,", "last but not least,", "in light of these",
    "shed light on", "sheds light on", "shedding light on", "delve into", "delves into", "delving into",
    "dive into", "dive deep into", "deep dive into", "let's dive in", "without further ado",
    "paves the way", "paved the way", "bridges the gap", "embark on", "embarking on",
    "unprecedented scale", "unprecedented level", "fosters a", "fosters an", "boast a",
    "underscores the", "underscoring the",
    "navigate the complexities", "navigating the complexities", "navigate the landscape",
    "navigating the turbulent", "multifaceted nature", "multifaceted approach",
    "myriad of", "a plethora of", "invaluable asset", "far-reaching implications",
    "far-reaching consequences", "bustling hub", "vibrant community", "nestled in the",
    "in today's world", "in today's fast-paced", "in today's digital age", "in an ever-changing",
    "in an ever-evolving", "fast-paced world", "digital landscape", "the landscape of",
    "in the realm of", "in the world of", "when it comes to", "it remains to be seen",
    "only time will tell", "cannot be overstated", "cannot be overlooked",
    "stands out as a", "serves as a reminder", "a stark reminder",
    "furthermore,", "moreover,", "additionally,", "notably,", "crucially,",
    "future prospects", "looking ahead,", "challenges and opportunities",
    "as of my last update", "as of my knowledge cutoff",
    "it's important to note", "it is important to note", "it's worth noting", "it is worth noting",
    "it is crucial to remember", "it is vital to understand", "it should be noted that",
    "one must consider", "plays a crucial role", "plays a vital role", "plays a pivotal role",
    "plays a key role", "plays an essential role", "plays a fundamental role",
    "underscores the importance", "underscoring the importance", "highlights the importance",
    "highlighting the need", "emphasizes the importance", "emphasizing the need",
    "widely regarded as", "critically acclaimed", "received widespread acclaim",
    "garnered significant attention", "garnered widespread praise", "heralded as a",
    "lauded for its", "celebrated for its", "renowned for its",
]

NEGATIVE_PARALLELISM_RE = re.compile(
    r"\b(?:not\s+(?:only\s+|just\s+|merely\s+|simply\s+)?[a-z0-9 ',/-]{2,50},?\s*(?:but\s+(?:also\s+)?|it'?s\s+|it\s+is\s+)|"
    r"[a-z0-9 '/-]{2,35}\s+rather\s+than\s+[a-z0-9 '/-]{2,35})\b",
    re.IGNORECASE,
)

STAGED_OPENER_RE = re.compile(
    r"\b(?:let's break down|below is a breakdown|in this section, we'll|whether you're building|"
    r"from .{3,25} to .{3,25}, and everything in between)\b",
    re.IGNORECASE,
)
FORCED_TRIAD_RE = re.compile(
    r"\b(?:clarity|speed|reliability|scalability|security|maintainability),\s+"
    r"(?:clarity|speed|precision|reliability|scalability|security|maintainability),\s+and\s+"
    r"(?:elegance|confidence|ease|velocity|reliability|security)\b",
    re.IGNORECASE,
)
BOLD_LEAD_BULLET_RE = re.compile(r"^\s*[-*]\s+\*\*[^*\[]+\*\*\s*[:—-]")

AI_METADATA_RE = re.compile(
    r":contentReference\[oaicite:\d+\]|"
    r"\[oai_citation:\d+[^\]]*\]|"
    r"\[cite:\s*\d+\]|"
    r"\[span_\d+\]\(start_span\)|"
    r"\bturn0search0\b|"
    r"\battributableIndex\b|"
    r"\bgrok_card\b|"
    r"\bgrok_render_citation_card\b|"
    r"\bppl-ai-file-upload\b|"
    r"【\d+†source】|【\d+】|"
    r":::writing\b|"
    r"utm_source=(?:chatgpt\.com|openai)|"
    r"https?://(?:www\.)?google\.com/search\?q=",
    re.IGNORECASE,
)

CONVERSATIONAL_AI_PHRASES = [
    "certainly! here", "certainly, here", "certainly!", "sure thing!", "sure thing", "hope this helps!", "hope this helps.",
    "feel free to ask", "feel free to reach out", "let me know if you have", "let me know if you need",
    "as an ai language model", "as a large language model", "as an ai,", "as an artificial intelligence",
    "as requested, here", "as you requested", "here is the updated code", "here is the complete code", "here is the code",
    "let's explore", "let's take a closer look", "let's examine", "in the following sections,",
    "in this article, we will", "in this guide, we will", "in this section, we will delve", "in this step, we will",
]

VAGUE_ATTRIBUTION = [
    "some argue", "some believe", "many believe", "it is often said",
    "critics say", "experts say", "studies show", "research suggests",
    "some critics", "many experts", "widely believed that",
    "scholars agree", "observers note",
]

REASONING_COMMENT_PHRASES = [
    "this was changed", "previously,", "used to ", "now we ",
    "originally,", "in the past,", "we changed", "we used to",
    "old behavior", "old version", "no longer ", "this used to",
    "this is because", "the reason", "this fixes", "this was because",
]

COMPAT_PHRASES = [
    "backwards compatible", "backward compatible", "backwards compatibility",
    "backward compatibility", "legacy", "deprecated", "for compatibility",
    "still support", "keep for now", "old version", "maintain compatibility",
    "shim", "fallback for old", "support old", "legacy support",
    "compat layer", "compatibility layer",
]

VAGUE_VAR_NAMES = {
    "temp", "tmp", "val", "ret", "foo", "bar", "baz", "dummy", "stuff", "thing",
}
ALLOWED_SHORT_VARS = {
    "_", "i", "j", "k", "x", "y", "z", "e", "f", "m", "n", "p", "t", "v", "w",
    "a", "b", "c", "d", "g", "h", "q", "r", "s", "u",
    "T", "P", "A", "F", "V", "Q", "W", "H", "S", "U", "K", "L", "D",
    "gam", "cp", "Cp", "R", "M", "T04", "T03", "T0a", "Ta", "P05_P04", "p0_px",
    "p_rat", "PR", "TSFC", "ISP", "GLOW", "TW0", "dV", "m_prop", "m_inert",
    "m0", "v_i", "v_h", "mu", "nt", "Tmax", "c4", "s4", "s2_c2", "exp", "sqr",
    "num", "denom", "term1", "term2", "term3", "term_axial", "term_coupling",
    "term_transverse", "expansion_term",
}

TYPO_PATTERNS = {
    "recieve": "receive", "recieved": "received", "seperate": "separate",
    "seperated": "separated", "definately": "definitely", "occured": "occurred",
    "occurance": "occurrence", "dependancy": "dependency", "compatability": "compatibility",
    "paramater": "parameter", "arguement": "argument", "neccessary": "necessary",
    "untill": "until", "wierd": "weird", "truely": "truly", "maintainance": "maintenance",
    "modifed": "modified", "calback": "callback", "synchornize": "synchronize",
    "insteuctions": "instructions", "evrry": "every", "autoamtically": "automatically",
    "ahrdcoded": "hardcoded", "repsonse": "response", "resposne": "response",
    "succesful": "successful", "succesfully": "successfully", "enviroment": "environment",
    "enviornment": "environment", "heigth": "height", "widht": "width", "lenght": "length",
    "retreive": "retrieve", "acheive": "achieve", "overriden": "overridden",
    "refered": "referred", "occurence": "occurrence", "existance": "existence",
    "seperately": "separately", "defualt": "default", "fucntion": "function",
    "funtion": "function", "retrun": "return", "improt": "import",
    "authentification": "authentication", "initialze": "initialize", "intialize": "initialize",
    "configuraton": "configuration",
}

AI_BANNER_RE = re.compile(r"^(?:#+|//+|/\*|\*+|<!--|--)\s*([#=*\-]{5,})\s*(?:\*/|-->)?$|^([#=]{5,})\s*$")
CALC_NAME_KEYWORDS = (
    "thrust", "isp", "tsfc", "delta_v", "glow", "mach", "enthalpy",
    "entropy", "reynolds", "trajectory", "orbit", "stage_mass", "prop_mass",
)

LEVEL_RULES: dict[str, set[int]] = {
    "safe": {
        9, 10, 14, 15, 22, 26, 27, 43, 80, 91,
        92, 93, 94, 95, 96, 97, 99, 100, 114, 115,
    },
    "standard": {
        1, 2, 3, 4, 5, 6, 7, 8, 9, 10,
        14, 15, 16, 17, 18, 19, 22, 24, 27,
        36, 37, 40, 41, 44, 80, 91,
        92, 93, 94, 95, 96, 97, 99, 100, 113, 114,
    },
    "strict": {
        1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13,
        14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 26, 27, 28,
        31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45,
        46, 47, 48, 49, 54, 55, 56, 57, 58, 60, 61, 62, 63, 64, 67, 68, 74, 75, 79,
        80, 81, 82, 83, 84, 85, 86, 87, 88, 89, 90, 91,
        92, 93, 94, 95, 96, 97, 98, 99, 100,
        101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112,
        113, 114, 115,
        *range(116, 156),
    },
    "full": set(range(1, 156)),
}

HEADING_RE = re.compile(r"^#{1,6}\s+(.+)$")
LONG_OK_RE = re.compile(r"(?:#|//|/\*|<!--|--)\s*long-comment-ok", re.IGNORECASE)
TODO_RE = re.compile(r"(?:#|//|/\*|<!--|--)\s*(TODO|FIXME|HACK|XXX)\b", re.IGNORECASE)  # noqa: 91
HARDCODED_PATH_RE = re.compile(r"(?:^|[\s\"'])([A-Za-z]:[\\/][^\n\"']+|/(?:home|Users|root)/[^\n\"']+)")
HEX_COLOR_RE = re.compile(r"^#(?:[0-9A-Fa-f]{3}|[0-9A-Fa-f]{6}|[0-9A-Fa-f]{8})$")
CSS_COLOR_VALUE_RE = re.compile(
    r"(?:color|background(?:-color)?|border-color|fill|stroke)\s*:\s*"
    r"(?:#(?:[0-9A-Fa-f]{3}|[0-9A-Fa-f]{6}|[0-9A-Fa-f]{8})\b|(?:rgba?|hsla?)\s*\([^)]+\))",
    re.IGNORECASE,
)

DEBUG_PATTERNS = [
    re.compile(r"\bconsole\.(?:log|debug|info)\s*\("),
    re.compile(r"\bfmt\.Print(?:ln|f)?\s*\("),
    re.compile(r"\b(?:println!|eprintln!|dbg!)\s*\("),
    re.compile(r"\bstd::cout\s*<<|\bprintf\s*\("),
    re.compile(r"\bSystem\.(?:out|err)\.print(?:ln|f)?\s*\("),
    re.compile(r"\b(?:Console|Debug)\.Write(?:Line)?\s*\("),
    re.compile(r"\b(?:println|debugPrint)\s*\("),
    re.compile(r"\bvar_dump\s*\(|\bprint_r\s*\("),
    re.compile(r"(?:^|[;\s])puts\s*\("),
    re.compile(r"\bNSLog\s*\(|\bIO\.inspect\s*\("),
]

SECRET_PATTERNS = [
    re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9_]{36,}\b"),
    re.compile(r"\bsk-(?:ant-|proj-|live-)?[a-zA-Z0-9_-]{20,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bxox[baprs]-[0-9A-Za-z-]{10,}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"),
    re.compile(r"[a-zA-Z0-9+]+://[^:\s/]+:[^@\s/]+@[^/\s]+/\w+"),
    re.compile(r"-----BEGIN\s+(?:RSA|DSA|EC|OPENSSH)?\s*PRIVATE\s+KEY-----"),
]

AI_PLACEHOLDER_RE = re.compile(
    r"\b(?:your[_-]api[_-]key[_-]here|insert[_-]api[_-]key|todo[_-]insert|"
    r"your[_-]token[_-]here|fake[_-]token|sk-placeholder)\b",
    re.IGNORECASE,
)
AI_STUB_RE = re.compile(
    r"(?:#|//|/\*|<!--|--)\s*(?:ai(?:\s+generated)?\s+placeholder|will\s+implement\s+later|"
    r"todo:?\s*implement\s+(?:this|later)|placeholder\s+for\s+future)\b",
    re.IGNORECASE,
)

IMG_MISSING_ALT_RE = re.compile(r"<img\b(?![^>]*\balt=)[^>]*>", re.IGNORECASE | re.DOTALL)
BUTTON_MISSING_TYPE_RE = re.compile(r"<button\b(?![^>]*\btype=)[^>]*>", re.IGNORECASE | re.DOTALL)

HALLUCINATED_IMPORTS: dict[str, set[str]] = {
    "typing": {"String", "Integer", "Boolean", "Float", "Array", "Map", "Number", "OptionalList"},
    "typing_extensions": {"String", "Integer", "Boolean", "Float"},
    "asyncio": {"coroutine"},
    "urllib": {"request_handler"},
    "collections": {"OrderedDefaultDict"},
    "pathlib": {"Pathlib"},
}


def _compile_phrase_union(phrases: list[str]) -> re.Pattern[str]:
    ordered = sorted(set(phrases), key=len, reverse=True)
    parts: list[str] = []
    for phrase in ordered:
        escaped = re.escape(phrase)
        prefix = r"\b" if phrase[0].isalnum() else ""
        suffix = r"\b" if phrase[-1].isalnum() else ""
        parts.append(f"{prefix}{escaped}{suffix}")
    return re.compile("|".join(parts), re.IGNORECASE)


_AI_PHRASES_RE = _compile_phrase_union(AI_PHRASES)
_VAGUE_ATTR_RE = _compile_phrase_union(VAGUE_ATTRIBUTION)
_REASONING_RE = _compile_phrase_union(REASONING_COMMENT_PHRASES)
_COMPAT_RE = _compile_phrase_union(COMPAT_PHRASES)
_CONVERSATIONAL_RE = _compile_phrase_union(CONVERSATIONAL_AI_PHRASES)
_TYPO_RE = re.compile(r"\b(?:" + "|".join(re.escape(t) for t in sorted(TYPO_PATTERNS)) + r")\b", re.IGNORECASE)


def _is_comment_or_doc_line(suffix: str, line: str) -> bool:
    if suffix in DOC_EXTENSIONS:
        return True
    stripped = line.lstrip()
    if suffix in (".py", ".pyi", ".sh", ".bash", ".zsh", ".fish", ".rb", ".r", ".jl", ".kv", ".ps1", ".psm1"):
        return stripped.startswith(("#", '"""', "'''"))
    return stripped.startswith(("//", "/*", "*", "<!--", "--"))
