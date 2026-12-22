# AI Linter Rules & Reference

`ai_linter.py` (`ai-linter` / `ailint`) enforces high-signal AI coding standards, anti-hallucination/anti-fluff prose constraints, universal multi-language code cleanliness, and cross-framework UI/GUI design rules across web, desktop, mobile, and terminal toolkits.

---

## Command Line Usage

### Standard Run
Run the linter against a single file, a subdirectory, or the entire repository root (or use the `ailint` CLI shortcut):
```bash
uv run --no-project python scripts/ai_linter.py <file_or_directory>
```
The report is written to:
`scripts/lint_report_<project>.txt`

If there are no violations, the report will state:
```
None. Lint clean.
```
Otherwise the report emits a compact dictionary (`ROOT`, `FILES` `F1 = relpath`, `RULES` `<code> = <desc>`, `VIOLATIONS` `F1: <code>@l1,l2`) to minimize tokens; pass `--verbose` for line-by-line expanded paths.

### Git Diff Scoped Linting (`--diff` / `--staged`)
Lint only files modified or untracked in git to accelerate iterative workflows (pass `--full` for a whole-repository audit):
```bash
# Lint all modified and untracked files
uv run --no-project python scripts/ai_linter.py --diff

# Lint only staged git changes
uv run --no-project python scripts/ai_linter.py --staged
```

### Incremental Caching (`--no-cache`)
By default, `ai_linter.py` uses `.lint_cache.json` to store hashes and violation results. Clean, unmodified files are skipped automatically:
```bash
# Force a clean re-scan bypassing the cache
uv run --no-project python scripts/ai_linter.py . --no-cache
```

### Parallel File Scanning (`--no-parallel`)
For large codebases, the linter utilizes parallel worker processes capped at `min(cpu_count, 4)`:
```bash
# Force single-threaded sequential execution
uv run --no-project python scripts/ai_linter.py . --no-parallel
```

### Suppression Audit (`--noqa`)
Audit all suppressions across your codebase:
```bash
uv run --no-project python scripts/ai_linter.py <file_or_directory> --noqa
```
This scans and reports every instance of `# noqa`, `// noqa`, `/* noqa */`, `<!-- noqa -->`, `-- noqa`, `# type: ignore`, `// @ts-ignore`, `# pragma: no cover`, `# pylint: disable`, `eslint-disable`, `#[allow(`, `// NOLINT`, `# nosec`, and `TODO/FIXME/HACK/XXX` comments. <!-- noqa: 91 -->

---

## Rule Profiles & Customization

The linter provides tiered verification profiles. Strict evaluation remains the default. Teams and developers can select relaxed presets, define custom profiles, or toggle individual rules.

### Built-in Profiles

| Profile | Level | Default Skips | Description |
|:---|:---|:---|:---|
| **`full`** | `full` | None | All 155 rules active including runtime evidence, module graph, and full UI craft matrices. |
| **`strict` (Default)** | `strict` | None | Core AST safety, type hints, anti-slop, UI craft static rules, repo standards, and cleanliness. |
| **`standard`** | `standard` | 1, 5, 17, 38 | Core AST safety, hallucination guards, dependencies, and secrets; relaxes prose style, comment limits, and single-letter variable checks. |
| **`safe`** | `standard` | 1, 2, 3, 4, 5, 6, 7, 8, 11, 17, 18, 19, 23, 24, 25, 28, 31, 33, 34, 38, 41, 44, 113 | Essential runtime safety: catches crashes, bad syntax, hallucinated imports, and secrets without enforcing style opinions. |
| **`minimal`** | `safe` | None | Safe-level core AST runtime crashes, syntax, dependencies, and secrets only (`--level safe`). |

Note: `--level safe` (passed directly to `ai_linter.py`) restricts execution strictly to safe runtime/security AST checks, whereas `--profile safe` (`adt lint --profile safe`) expands to `--level standard` with the opinionated styling rule skips above.

### CLI Profile Selection

Select a profile during ad-hoc terminal invocations:
```bash
# Run with safe profile on git diff
adt lint --profile safe --diff

# Run with standard profile
adt lint --profile standard
```

### Declarative Configuration (`.aitools.toml`)

Configure repository-wide profiles and fine-grained rule overrides in `.aitools.toml` (or `pyproject.toml` under `[tool.ai-dev-tools]`):

```toml
[linter]
# Active profile preset: "strict", "standard", "safe", or custom profile name
profile = "strict"

# Verification level override: "standard", "strict", "full"
level = "strict"

# Scope to git diff by default inside git repositories
diff_only = true

# Manually disable specific rule codes (adds to profile skips)
disable = [1, 5, 38]

# Manually enable specific rule codes (removes from profile skips)
enable = []

# Custom named profile definition
[linter.profiles.team]
level = "standard"
skip = [1, 5, 38]
only = []
```

---

## Suppression Rules

- **Inline suppression**: End a line with `# noqa`, `// noqa`, `/* noqa */`, `<!-- noqa -->`, or `-- noqa` to suppress all checks on that line, or append `: <code>` (e.g. `// noqa: 11, 25`) to suppress specific codes.
- **Strict suppression policy**: `noqa` must only be used when an exception is genuinely correct as-is; it is never a shortcut.
- **Comment block exemption**: Place `# long-comment-ok` (or `// long-comment-ok`, `/* long-comment-ok */`, `<!-- long-comment-ok -->`, `-- long-comment-ok`) on or directly above a multi-line comment block to exempt it from Rule 17 (2-line comment limit).

---

## Complete Rule Legend

| Code | Category | Rule & Description | How to Fix |
|:---:|:---|:---|:---|
| **1** | AI Writing | Em dash (`—`) present | Rewrite the sentence fully; do not just swap punctuation. (Automated replacement is strictly forbidden). |
| **2** | AI Writing | Non-standard unicode (curly quotes, ellipsis `...`, en dash, nbsp, BOM, etc.) | Replace with plain standard ASCII characters. |
| **3** | AI Writing | Emoji present | Remove entirely from code, comments, and strings. |
| **4** | AI Writing | AI-style filler/transition/hype phrase (Over 300+ guards against AI copulatives, significance inflations, and conversational fluff) | Delete or rewrite plainly with direct technical language. |
| **5** | AI Writing | Negative-parallelism construction (`"not X, it's Y"` / `"not just X but Y"` / `"Y rather than X"`) | Rewrite as a direct, positive statement. |
| **6** | AI Writing | Vague or unsupported attribution (`"some argue"`, `"studies show"`, `"critics say"`) | Replace with a specific, sourced statement or delete. |
| **7** | Documentation | Reasoning or history comment (`explaining past changes` or `referencing old behavior`) | Rewrite to state only what the code does now. |
| **8** | Architecture | Historical construct (`delete legacy shim`) | Delete fallback wrapper; maintain only one active version. |
| **9** | Code Safety | Bare `except:` or empty catch-all handler (`catch {}`, `Err(_) => {}`) | Specify exact exception type(s) or explicit error handling. |
| **10** | Code Safety | Empty stub function or catch block (`pass` or `{}`) | Implement logic or raise `NotImplementedError`. |
| **11** | Type Safety | Missing type hints or explicit `any` on function signature | Add parameter and return annotations across typed languages (Python, TS, etc.). |
| **12** | Imports | Import or `#include` not at top of file | Move imports/includes to the top-level import block. |
| **13** | Imports | Import or `#include` performed inside a function body | Move to top of file unless explicitly justified with `noqa: 13`. |
| **14** | Code Safety | Mutable default argument (list, dict, set) | Use `None`/sentinel as default and assign inside the function. |
| **15** | Code Safety | Loose null comparison (`== None`, `== null`, `== NULL`) | Use `is None`, `=== null`, or `nullptr`. |
| **16** | Code Cleanliness | Percent or `.format()` / `sprintf` string formatting | Convert to f-strings, template literals, or safe formatting. |
| **17** | Code Cleanliness | Comment block longer than 2 lines without `long-comment-ok` | Condense comment to &le; 2 lines, or add `long-comment-ok`. |
| **18** | Documentation | Docstring or JSDoc/Doxygen block excessively long (&gt; 6 lines) | Shorten doc comment while retaining core technical summary. |
| **19** | Documentation | AI title-case heading pattern or skipped heading levels in Markdown | Rewrite headings plainly without excessive capitalization or boldface. |
| **20** | Architecture | Duplicate / near-duplicate code block across functions (all languages) | Consolidate duplicate blocks into a single reusable function. |
| **21** | Code Cleanliness | Unused function, method, or import (Python `vulture` + JS/TS ES imports) | Remove dead code or suppress with `noqa: 21`. |
| **22** | Imports | Import performed inside `try/except` or `try/catch` block | Manage dependencies cleanly and move import to top level. |
| **23** | UI / Tooltips | Tooltip text passed as an inline literal string (any UI framework) | Import from tooltip/strings registry instead of hardcoding inline. |
| **24** | Code Cleanliness | `TODO` / `FIXME` / `HACK` / `XXX` comment left in code | Resolve the issue directly or track in issue tracker, then remove comment. | <!-- noqa: 91 -->
| **25** | Code Cleanliness | Leftover debug print/console call (`print`, `console.log`, `fmt.Println`, `println!`, `std::cout`, `System.out`, `Debug.WriteLine`) | Use standard logging or remove debug print. |
| **26** | Portability | Hardcoded absolute filesystem path (e.g. `<drive>:\...`, `<posix-user-root>/...`) | Use relative paths or configuration constants. |
| **27** | Code Safety | Exception caught and re-thrown without chaining original error (`raise ... from` / `{ cause }`) | Chain original exception or preserve original error. |
| **28** | UI / Styling | Hardcoded color literal outside theme/palette module (all languages & UI frameworks) | Reference central theme/palette tokens instead of literal `#RRGGBB` / `Color(...)`. |
| **29** | Architecture | Dead file: file is never imported anywhere in scanned tree | Delete unused file or suppress with `noqa: 29` on line 1. |
| **30** | Architecture | Circular import detected in project dependency graph | Break circular dependency chain (via dependency injection or restructuring). |
| **31** | UI / Inputs | Unprotected spin/number input (`QSpinBox`, `<input type="number">`, `GtkSpinButton`, `NumericUpDown`, `DragValue`) | Use scroll-safe wrapper or wheel guard to prevent accidental wheel scrolling. |
| **32** | Portability | OS-specific API/command used in un-scoped function or file | Guard with platform check (`sys.platform`, `process.platform`, `#ifdef`, `#[cfg(target_os)]`, `runtime.GOOS`). |
| **33** | UI / Text | Non-selectable instructional/status text or dialog label | Enable text selection (`TextSelectableByMouse`, `SelectableText`, `textIsSelectable`, avoid `user-select: none`). |
| **34** | UI / Precision | Low literal precision truncation (`setDecimals`, `step`, `toFixed`, `DecimalPlaces`) | Preserve full numeric precision or suppress with `noqa: 34` if fixed-precision. |
| **35** | UI / A11y | Interactive UI control or icon button lacking tooltip or accessible hint | Assign tooltip or accessible label via registry across Qt, Web, Android, iOS, Flutter, .NET, C++, Rust. |
| **36** | AI Artifacts | LLM internal metadata bug or citation artifact (`oaicite`, `[cite: X]`, `【X】`, `turn0search0`, `utm_source=chatgpt`) | Delete internal citation artifact or hallucinated search query link entirely. |
| **37** | AI Writing | Conversational AI filler or salutation (`"certainly!"`, `"here is the updated code"`, `"hope this helps"`) | Remove chatbot conversational residue completely. |
| **38** | Code Quality | Non-descriptive or generic variable name (single-letter or vague identifier) | Rename variable to a descriptive identifier. |
| **39** | Engineering | Collapsed complex equation or developer typo | Decompose into intermediate terms (`term1`, `num`, `denom`) and fix typos. |
| **40** | Code Cleanliness | Docstring bloat on simple function or ruff violation | Avoid multi-line docstrings on short math helpers; run standard linter. |
| **41** | Style | Heavy AI divider banners (`######`, `======`) | Replace with concise single-line comment. |
| **42** | Engineering | Cryptic micro-optimization in loop or comprehension | Use straightforward forward loops over nested walrus generators. |
| **43** | Code Quality | Duplicate literal keys in dict/object or duplicate CSS properties in rule block | Remove or rename duplicate keys/properties. |
| **44** | Style | Artificial equation line break when under 140 characters | Keep expressions on a single horizontal line up to 140 chars. |
| **45** | Engineering | Over-engineered OOP in numerical code | Favor plain dictionaries and data structures over abstract base classes. |
| **46** | UI / Identity | Control without stable ID matching id_pattern | Assign a unique stable ID (screen.action format). |
| **47** | UI / Evidence | Control never pressed with real input | Execute control in automated test via real user input to generate evidence trace. |
| **48** | UI / Safety | Test bypasses the UI under ui_globs | Replace direct handler calls, signal emits, or force flags with real input drivers. |
| **49** | UI / Testing | No assertion after interaction | Add at least one non-trivial assertion following the user interaction in the test. |
| **50** | UI / Evidence | Enabled and disabled states not both exercised | Exercise control in both enabled and disabled states to verify behavior. |
| **51** | UI / Evidence | Combination gap | Run combination harness (combo.run) covering required state vectors and action sequences. |
| **52** | UI / Registry | Tooltip registry hygiene | Clean up orphan registry entries, duplicate text, trailing periods, or capitalization flaws. |
| **53** | UI / Layout | Element overlap, clipping, truncation, occlusion, or off-screen | Adjust layout geometry, word wrap, or minimum bounds to resolve layout findings. |
| **54** | UI / Layout | Layout hazard in source | Remove fixed pixel dimensions, absolute positioning, or un-scrolled single-line bounds. |
| **55** | UI / A11y | Missing accessible name | Provide accessible name or description via registry or accessibility attributes. |
| **56** | UI / A11y | Target below minimum touch size | Enforce minimum control dimensions (24x24 px web, 44x44 pt iOS, 48x48 dp Android). |
| **57** | UI / Styling | Contrast failure in theme tokens | Adjust foreground and background color pairs to meet WCAG contrast ratio (4.5:1 text, 3:1 icons). |
| **58** | UI / Styling | Design token literal | Replace inline pixel, dp, or dimension constants with tokens from central theme module. |
| **59** | UI / i18n | User-visible string literal | Extract hardcoded UI text into string registry or localization module. |
| **60** | UI / i18n | Sentence built by concatenation | Use parameterized translation templates with positional or named placeholders. |
| **61** | UI / UX | Raw exception text shown to user | Catch exceptions and show friendly actionable messages; write details to logs. |
| **62** | UI / Perf | Blocking call in UI handler | Offload heavy operations (sleep, network, disk, subprocess) to background worker threads. |
| **63** | UI / Robustness | Missing global exception hook | Install global uncaught exception handler (sys.excepthook, window.onerror). |
| **64** | UI / A11y | Keyboard operability failure | Remove positive tabindex, ensure logical tab sequence, and support Space/Enter activation. |
| **65** | UI / UX | Shortcut conflict | Resolve duplicate shortcut bindings in same scope or standard system shortcut shadowing. |
| **66** | UI / UX | Dialog defaults missing | Designate default button, support Enter submission, and wire Escape cancellation. |
| **67** | UI / UX | Destructive action without confirmation | Add confirmation dialog or reversible undo mechanism for destructive operations. |
| **68** | UI / Safety | Double submit vulnerability | Disable submit button or display loading indicator while operation is in-flight. |
| **69** | UI / Layout | Elided text without full-text tooltip | Expose complete un-truncated text in tooltip registry for elided labels. |
| **70** | UI / Window | Window bounds hazard | Enforce minimum window geometry and constrain restore position to active monitors. |
| **71** | UI / Perf | Latency budget exceeded | Optimize handler execution to complete within 100 ms frame threshold. |
| **72** | UI / Memory | Memory leak detected | Ensure widget and node allocations return to baseline across dialog lifecycle cycles. |
| **73** | UI / Perf | Startup flash or delayed initialization | Delay window visibility until content is ready (ready-to-show) or display skeleton UI. |
| **74** | UI / Testing | Missing state matrix | Register loading, empty, error, and populated state variants for screen audit. |
| **75** | UI / A11y | Reduced motion ignored | Gate animations behind user accessibility settings or prefers-reduced-motion. |
| **76** | UI / A11y | Disabled control lacks explanation | Add disabled explanation to tooltip registry so users understand reason for state. |
| **77** | UI / Testing | Locale and scale matrix not run | Execute UI audit matrix with pseudo-locale, right-to-left layout, and 1.5x font scale. |
| **78** | UI / Architecture | Bridge mismatch | Synchronize exported host methods with invoked frontend bridge channels. |
| **79** | UI / Copy | Label style inconsistency | Standardize action verbs and casing conventions across application controls. |
| **80** | Web / JSX | Literal Unicode escape sequence rendered in JSX/HTML text (`\u00D7`) | Replace with the literal UTF-8 character (`×`) or a JS string expression. |
| **81** | Web / Safety | Unguarded mutating click handler in view component | Gate handler behind explicit edit mode state or a `confirm()` / undo guard. |
| **82** | Architecture | Silent fallback pass-through in domain transformer | Parse raw text fallback before returning unparsed strings silently. |
| **83** | Web / UX | Unbounded option chip collection mapped to raw buttons | Replace raw chip button mapping with `<select>`, search filter, or pagination. |
| **84** | Web / Styling | Unreset browser control styling or missing `color-scheme: dark` in dark CSS | Declare `color-scheme: dark` and button background reset (`background-color: transparent`). |
| **85** | Web / A11y | Sub-legible micro-typography (`< 11px`) in UI or SVG | Increase font size to at least `12px` (`text-xs`) for readable UI labels. |
| **86** | Web / SVG | Unchecked SVG `<text>` map without collision guard | Guard mapped SVG text elements against bounding-box overlap (`placedBoxes`, `.slice()`, `filter()`). |
| **87** | Release / Bundle | Stale embedded frontend bundle or release binary | Rebuild `dist/` frontend assets and desktop binary after source changes. |
| **88** | Desktop / Lifecycle | Local-server desktop entrypoint missing lifecycle handlers | Wire shutdown/heartbeat, console close handling, or `--self-test` startup checks. |
| **89** | CI / Hygiene | Tag-only release workflow, static `'latest'` release tag, Android debug-signed or cleartext release, or superseded root scripts | Trigger releases on `push`/`pull_request`, publish unique semantic version tags, sign Android release builds properly with `usesCleartextTraffic="false"`, and remove obsolete scripts. |
| **90** | Web / Units | Ambiguous mass unit (`tons`, `ton`, or bare `t`) in UI display | Display unambiguous units such as `lbs` or `kg`. |
| **91** | Custom YAML | User-configured custom lint rule from `linter_custom.yaml` (`remove`, `replace`, `banned_imports`, or `file_guards`) | Remove or replace the flagged pattern, avoid the banned import, or satisfy the custom file guard rule. |
| **92** | Security / Safety | Unsafe dynamic code execution (`eval`, `exec`, or `subprocess`/`os.system` with `shell=True` on dynamic strings) | Replace with safe parsers (`ast.literal_eval`) or structured argument lists without `shell=True`. |
| **93** | Security / Deserialization | Insecure deserialization or unsafe YAML loading (`yaml.load()` without SafeLoader, `pickle.loads()`, `marshal.loads()`) | Use `yaml.safe_load()` or secure data formats (JSON). |
| **94** | Security / SQL | Raw SQL query construction via string formatting (f-string, `%`, or `.format()` inside `.execute()`) | Use parameterized queries with DB-API bind parameters. |
| **95** | Security / Credentials | Hardcoded secret or credential token (API key, auth token, or private key) | Load secrets from environment variables or a secrets manager. |
| **96** | Testing / Integrity | Phantom or tautological test assertion (`assert True`, `assert 1 == 1`, or empty test function body) | Write genuine behavioral assertions that verify public seams and can fail if logic breaks. |
| **97** | AI Artifacts | AI hallucinated placeholder token (`your_api_key_here`, `todo_insert_key`, `fake_token`, `sk-placeholder`) | Replace fake placeholders with genuine configuration or test fixtures. |
| **98** | Web / A11y | Accessibility or UI structure hazard (`<img>` missing `alt`, `<button>` missing `type`, `.map()` missing `key`) | Provide accessible labels, explicit button types (`type="button"`), and unique key props. |
| **99** | AI Shortcuts | AI deferred stub in production code (`# deferred: implement`, `# AI generated stub`, `# Implement later`) | Complete the production implementation. Avoid placeholder comments. <!-- noqa: 24 --> |
| **100** | Code Quality | Hallucinated or invalid standard library import (non-existent module or incorrect type import) | Use canonical Python standard library modules and correct typing primitives (`str` instead of `String`). |
| **101** | Repo Hygiene | Missing required root/doc/CI files or root scratch/design/binary artifacts (`PLAN.md`, `DESIGN.md`, root `.exe`/`.apk`) | Move technical facts to `docs/ARCHITECTURE.md` / `docs/VALIDATION.md`, remove root artifacts, add required files. |
| **102** | README Layout | `README.md` violates user-first structure (`<= 120` lines, logo, `## Download`, `## Screenshots`, `## Documentation`, and trailing `## Safety & Disclaimers`) | Format `README.md` from `templates/repo_blueprint/README_TEMPLATE.md` with local screenshots and trailing disclaimers. |
| **103** | README Purity | `README.md` contains checksums (`SHA256SUMS`), CI/CD explanations, `git clone`, or test/build commands | Move technical and build instructions into `docs/DEVELOPMENT.md` and remove checksum text. |
| **104** | Circular Docs | Prose references backticked doc files instead of linking, or `docs/*.md` lacks `## Related Documentation` footer | Use direct clickable Markdown links everywhere and add `## Related Documentation` linking to `../README.md`. |
| **105** | Minimal Downloads | `## Download` table repeats an OS platform or offers multiple archives per platform without justification | Keep one primary downloadable artifact per supported platform. |
| **106** | Companion Guides | Missing `docs/APK_INSTALLATION.md`, `docs/INSTALLATION.md`, `docs/UV_INSTALLATION.md`, or `docs/OPENFOAM_INSTALLATION.md` | Copy and tailor matching guides from `templates/repo_blueprint/`. |
| **107** | Dual Branding | Missing `assets/logo.png` or distinct text-free cropped `assets/icon.png` (and `assets/icon.ico` for Windows) | Run `scripts/crop_icons.py` to generate separate full wordmark and square icon assets. |
| **108** | CI/CD Parity | Competing workflow files or `ci.yml` missing push/PR triggers, strict linter, link checker, or semantic `vX.Y.Z` release config | Consolidate into single `.github/workflows/ci.yml` matching `templates/repo_blueprint/ci-template.yml`. |
| **109** | Legal & Security | `LICENSE` not MIT (`Copyright (c) 2026 DontKwo`) or `SECURITY.md` missing `main`-only and fork safety policy | Sync `LICENSE` and `SECURITY.md` from `templates/repo_blueprint/`. |
| **110** | Platform Sections | Installation or runtime guide missing explicit `### Windows`, `### macOS`, and `### Linux` sections | Add explicit per-platform subsections (or set `[project] single_os` in `.aitools.toml` for single-OS apps). |
| **111** | Unified GUI Stack | Application imports disallowed legacy toolkits (`tkinter`, `PyQt5/6`, `PySide2/6`, `wx`) <!-- noqa: 8 --> | Migrate UI to the unified HTML/React WebView desktop architecture or native Jetpack Compose. |
| **112** | Binary Self-Test | Desktop binary build missing `--self-test` startup and health check verification | Implement `--self-test` flag in desktop entrypoint and execute it in `.github/workflows/ci.yml`. |
| **113** | Prose Polish | Staged openers, forced 3+ triads, or 5+ consecutive bold-lead list items (`- **Label**: ...`) | Rewrite openings directly, vary rhythm, and use tables or plain bullets instead of repetitive bold-lead dumps. |
| **114** | Test Coverage | Test function contains zero assertions or verification calls (empty or smoke-only test body) | Add explicit behavioral assertions (or `pytest.raises` / `assertRaises`) verifying observable outputs or failure modes. |
| **115** | Network Errors | Frontend `fetch(...)` call lacks try/catch or response status/error handling | Check `response.ok`, catch rejection errors, and render user-visible error state. |
| **116** | UI / Feedback | Action or submit button lacks tactile confirmation pulse (`ui-pulse-confirm`) | Trigger a visual pulse confirmation on save, submit, apply, or copy actions. |
| **117** | UI / Transitions | UI element or panel swapped abruptly instead of morphing in place | Use layout/grid-row expansion or shared-element transitions instead of raw conditional swaps. |
| **118** | UI / Icons | Icon toggle swaps glyphs harshly without a blurred crossfade | Apply blur and opacity transition helper (`ui-icon-morph` / `Crossfade`) when toggling icon states. |
| **119** | UI / Scroll | Scroll container stops sharply without rubber-band overscroll resistance | Set `overscroll-behavior` or spring bounce helper on scrollable viewports. |
| **120** | UI / Motion | Reveal keyframe fades opacity only without a clip-path or mask entrance | Add `clip-path` or `mask-image` progression (`ui-mask-reveal`) to panel entrances. |
| **121** | UI / Focus | Overlay, dialog, or drawer opens without dimming background surfaces | Render focus scrim (`ui-focus-scrim` / `inert` background) when modal overlays open. |
| **122** | UI / Motion | Repetitive controls animate slowly without frequency-of-use scaling | Keep frequent repeated interactions concise and declare motion tiers (`data-frequency`). |
| **123** | UI / Fitts Law | Primary or interactive button target height or width is under 44px | Size interactive targets to `>= 44x44px` (`48x48dp` Android) near active work. |
| **124** | UI / Hick Law | Toolbar or nav exposes more than 6 flat actions without a disclosure menu | Group secondary choices under a `"More options"` or `"Advanced"` collapsible menu. |
| **125** | UI / Doherty | Async UI call lacks pending feedback or response latency exceeds 400ms | Set optimistic/pending state immediately and keep interaction latency under `400ms`. |
| **126** | UI Slop | Arrows placed on every button (`->`, right arrow, `ArrowRight`) | Remove decorative arrows from standard action buttons. |
| **127** | UI Slop | Little dots (`·`, `•`) separating chains of UI words or chips | Use spacing, clean layout groups, or punctuation-free lists instead of dot chains. |
| **128** | UI Slop | Stacked uppercase tracked eyebrow labels above headings | Let headings carry hierarchy cleanly without decorative kickers. |
| **129** | UI Slop | Cream or beige AI template backgrounds (`#f5f0e8`, `#fdfbf7`, `bg-amber-50`) | Replace with neutral surface steps tinted intentionally to the product world. |
| **130** | UI Slop | Single italic word styled inside a headline (`<h1>Word <em>ital</em></h1>`) | Keep headline font style uniform and signal emphasis through layout or copy. |
| **131** | UI Slop | Sparkle icons (`Sparkles`, `AutoAwesome`, sparkle glyphs) | Replace generic sparkles with concrete domain icons or plain text. |
| **132** | UI Slop | Wrapping all UI sections in identical `.card` containers | Vary visual grouping using hairlines, split views, and whitespace rhythm. |
| **133** | UI Slop | Overused word `quiet` or `quietly` in visible UI copy | State literal product behavior plainly without vague copywriting tells. |
| **134** | UI Slop | Decorative `01`, `02`, `03` numbered section headers | Use descriptive section titles without template step badges. |
| **135** | UI Slop | Pulsing green live status dots (`animate-pulse` on green circle) | Replace animated status beacons with static crisp status indicators or text. |
| **136** | UI Slop | Blurry decorative gradient glow blobs behind hero sections | Remove large `blur-3xl` glow layers; create depth with surface contrast. |
| **137** | UI Slop | `Instrument Serif` font styling or webfont imports | Use clean product-matched sans/monospace pairings (`adt design`). |
| **138** | UI Slop | Decorative colored left borders (`border-l-4`, `border-left: 4px solid`) | Use neutral hairlines and surface contrast to separate panels. |
| **139** | UI Slop | Three icon cards arranged in a boilerplate 3-column grid row | Present domain workspaces or primary controls instead of 3-card feature grids. |
| **140** | UI Slop | Pill badge floating directly above an `h1` headline | Start directly with concise heading and primary product focus. |
| **141** | UI Slop | Hype word `real` in visible UI copy (`real craft`, `real magic`) | Replace with concrete nouns or direct verbs describing what happens. |
| **142** | UI Slop | Made-up vanity marketing statistics (`99.9%`, `10x faster`, `10,000+`) | Show computed metrics from real app state or omit synthetic stats. |
| **143** | UI Slop | Choppy consecutive two-word tagline sentences (`Zero bloat. Pure speed.`) | Write plain complete sentences explaining functionality. |
| **144** | UI Slop | Sections fading in on scroll (`IntersectionObserver` / `whileInView`) | Render structural content stably or use crisp directional masks where purposeful. |
| **145** | UI Slop | Decorative dithering or `feTurbulence` noise texture overlays | Remove synthetic noise filters and keep UI surfaces crisp. |
| **146** | Startup | Eager heavy library import in Python GUI/CLI entrypoint (`pandas`, `matplotlib`, `cv2`, `OCP`, `rembg`, `whisper`) | Move heavy imports into deferred `_load_*` helpers invoked on demand. |
| **147** | Perf | Uncached static catalog `json.loads`/`serde_json::from_str`, loop `subprocess`/`sqlite3.connect`, or unbounded SQL `LIKE` | Cache static parses (`OnceLock`/`@lru_cache`), reuse DB handles, and bound prefix queries. |
| **148** | Bloat | Base64 raster image inside `.svg`, unstripped Cargo GUI binary, or untrimmed PyInstaller command | Use vector SVG artwork, add `lto`/`strip` in `[profile.release]`, and pass `--exclude-module`. |
| **149** | UI Audit | Raw unstyled native `<input type="file">` or Playwright/UI suite missing screenshot layout checks in CI | Use a custom styled dropzone with hidden file input and run viewport screenshot checks in CI. |
| **150** | UI Layout | Dark-mode light background leak (`bg-white`/`#fff` inside dark/preview pane) or fixed bar clipping scroll list | Use theme tokens on preview panes and add bottom scroll padding equal to fixed bar height. |
| **151** | UI Truth | Hardcoded `"Connected"` auth/sync stub, `"API method not available"`, generic `"converted"` export name, or inline setup wall | Wire real backend/API calls, preserve input basenames on export, and move long guides into modals. |
| **152** | Win GUI | Rust/PyInstaller Windows GUI flashing a black console window or missing `--windowed`/`CREATE_NO_WINDOW` | Add `windows_subsystem = "windows"`, PyInstaller `--windowed --icon`, and `CREATE_NO_WINDOW`. |
| **153** | CI Parity | `configure-pages` without `enablement: true`, tag-only release skipping `main`, `curl` without `-f`, wrong-OS build, or README asset drift | Enable Pages automatically, release from `main`, keep OS targets matching `single_os` and README links. |
| **154** | Math UI | Raw LaTeX commands (`\lambda`, `\frac{`, `tau_0`) in plain UI copy outside KaTeX/MathJax renderers | Render TeX formulas via KaTeX/MathJax or proper Unicode mathematical symbols. |
| **155** | Test/Prose | Commented-out assertions, unjustified test skips, or multi-semicolon AI run-on sentences in docs | Keep assertions active with concrete expectations and split compound sentences cleanly. |

---

## Supported Languages & UI Frameworks

The linter scans code across multiple ecosystems:
- Python: `.py` (Full AST, typing, PyQt/PySide, Tkinter, wxPython, Textual, Kivy)
- Web & Hybrid Desktop Frontend: `.js`, `.jsx`, `.ts`, `.tsx`, `.mjs`, `.cjs`, `.html`, `.htm`, `.css`, `.scss`, `.sass`, `.less`, `.pcss`, `.vue`, `.svelte`, `.astro`, `.mdx`, `.razor`, `.cshtml`, `.svg` (Plain Web, React, Vue, Svelte, Electron, pywebview, Tauri)
- Mobile: Kotlin/Java (`.kt`, `.kts`, `.java`, `res/layout/*.xml` for Android Views and Jetpack Compose), Dart (`.dart` for Flutter), Swift/Objective-C (`.swift`, `.m`, `.mm` for SwiftUI and UIKit)
- Systems, Native GUI & Desktop: `.c`, `.cpp`, `.cc`, `.cxx`, `.h`, `.hpp`, `.hh`, `.cu`, `.cuh`, `.ui`, `.qml`, `.blp`, `.glade` (C/C++ Qt, GTK, Dear ImGui, wxWidgets, JUCE), `.rs`, `.slint` (Rust egui, iced, Slint, Dioxus, Leptos, gtk4), `.xaml`, `.axaml`, `.cs`, `.fs` (.NET, WPF, Avalonia, MAUI), `.go`, `.zig`, `.scala`, `.groovy`, `.rb`, `.php`, `.lua`, `.ex`, `.exs`, `.hs`, `.jl`, `.r`, `.f90`, `.f95`, `.sql`
- Shell & Automation: `.sh`, `.bash`, `.zsh`, `.fish`, `.ps1`, `.psm1`, `.bat`, `.cmd`
- Documentation: `.md`, `.txt`, `.rst`

---

## Companion Tools

### 1. Safe Auto-Fixer (`scripts/lint_fixer.py`)
Applies guaranteed, low-risk, formulaic fixes:
- Fixes Rule 15 (`== None` $\to$ `is None`, `!= None` $\to$ `is not None`)
- Normalizes Rule 2 Unicode curly quotes, ellipsis, and non-breaking spaces
- Replaces literal JSX/HTML Unicode escapes (Rule 80) with literal UTF-8 characters (`×`, `°`, `±`, `÷`, `≈`)
- Safely strips Rule 3 emojis (with `--fix-emojis`)
- **Safety Guarantee**: Rule 1 (em dash) is **never** automated and requires manual sentence rewriting.

```bash
# Preview changes safely without touching files
uv run --no-project python scripts/lint_fixer.py . --dry-run

# Apply safe fixes
uv run --no-project python scripts/lint_fixer.py .
```

### 2. Symbol & Dependency Map Generator (`scripts/repo_map.py`)
Builds a compressed AST-level structural map of codebases for LLM context in under 500 lines:
```bash
uv run --no-project python scripts/repo_map.py . -o repo_map.txt
```

### 3. Prompt Minifier (`scripts/minify_instructions.py`)
Compacts instruction files (`CLAUDE.md`, `.cursorrules`, etc.) while retaining 100% directive strength:
```bash
uv run --no-project python scripts/minify_instructions.py templates/INSTRUCTIONS_TEMPLATE.md -i
```

### 4. Search Utility (`scripts/grep_keywords.py`)
Smart directory-aware regex search ignoring cache and build folders:
```bash
uv run --no-project python scripts/grep_keywords.py "noqa" . --ext py
```

---

## Per-Rule Accuracy Benchmark

Measured against the labeled corpus in `tests/rule_samples/` (3 positive triggers and 3 look-alike clean samples per rule via [test_rule_accuracy.py](../tests/test_rule_accuracy.py)):

| Rule | Description | TP | FN | FP | TN | Precision | Recall |
|:---:|:---|---:|---:|---:|---:|---:|---:|
| **1** | Em dash present | 3 | 0 | 0 | 3 | 100% | 100% |
| **2** | Non-standard unicode character (curly quote, ellipsis, en dash, nbsp, etc) | 3 | 0 | 0 | 3 | 100% | 100% |
| **3** | Emoji present | 3 | 0 | 0 | 3 | 100% | 100% |
| **4** | AI-style filler/transition/hype phrase | 3 | 0 | 0 | 3 | 100% | 100% |
| **5** | Negative-parallelism phrasing (contrast templates) | 3 | 0 | 0 | 3 | 100% | 100% |
| **6** | Vague or unsupported attribution phrases | 3 | 0 | 0 | 3 | 100% | 100% |
| **7** | History or rationale comment referencing prior state | 3 | 0 | 0 | 3 | 100% | 100% |
| **8** | Compatibility wrapper or deprecated helper construct | 3 | 0 | 0 | 3 | 100% | 100% | <!-- noqa: 8 -->
| **9** | Bare except or empty catch-all clause (except:, catch {}, Err(_) => {}) | 3 | 0 | 0 | 3 | 100% | 100% |
| **10** | Empty stub function or except/catch block (pass or {}) | 3 | 0 | 0 | 3 | 100% | 100% |
| **11** | Missing type annotation or explicit 'any' on function signature | 3 | 0 | 0 | 3 | 100% | 100% |
| **12** | Import or include not at top of file | 3 | 0 | 0 | 3 | 100% | 100% |
| **13** | Import or include performed inside a function body | 3 | 0 | 0 | 3 | 100% | 100% |
| **14** | Mutable default argument | 3 | 0 | 0 | 3 | 100% | 100% |
| **15** | Loose null equality comparison (`== None`, `== null`, `== NULL`) | 3 | 0 | 0 | 3 | 100% | 100% |
| **16** | Old string formatting (`.format()`, `%`, `sprintf`, `util.format`) | 3 | 0 | 0 | 3 | 100% | 100% |
| **17** | Comment block longer than 2 lines without a long-comment-ok marker | 3 | 0 | 0 | 3 | 100% | 100% |
| **21** | Unused function, method, or import | 3 | 0 | 0 | 3 | 100% | 100% |
| **24** | `TODO`/`FIXME`/`HACK`/`XXX` comment left in code | 3 | 0 | 0 | 3 | 100% | 100% | <!-- noqa: 91 -->
| **25** | Leftover debug print/console call (print, console.log, fmt.Println, println!, std::cout, Debug.WriteLine) | 3 | 0 | 0 | 3 | 100% | 100% |

---

## Related Documentation

- [Project Overview](../README.md)
- [User Guide](USER_GUIDE.md)
- [Developer Guide](DEVELOPMENT.md)
- [Developer Manual](DEV_MANUAL.md)
- [Security Policy](../SECURITY.md)
