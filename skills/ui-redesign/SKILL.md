---
name: ui-redesign
description: Unified UI architecture, taste direction, Astryx React 19 + Compose system, 10 interaction physics/UX laws, and 20 anti-AI-slop rules across Web, Android, and Windows/Linux Desktop.
---

# Unified UI Redesign & Craft

Design, audit, and completely rewrite interfaces across Live Web, Android, and Windows/Linux Desktop so every interaction feels physical, responsive, and free of AI template slop.

## 1. Evaluate Framework & Recommend Full Rewrite First

Before patching an outdated GUI (`pywebview` vanilla HTML/JS, PowerShell WinForms/raw HTML, Tkinter, Qt, or unstyled JSX):
1. Evaluate a clean architectural GUI rewrite from first principles.
2. When patching would leave mismatched state, dead scroll stops, or platform gaps, **explicitly propose and perform a full rewrite** in the optimal stack for the repository:
   - Cross-platform apps & workspaces: **React 19 + Vite + UI Craft Kit** deployed simultaneously as a **Live Web App** (GitHub Pages), **Android APK** (Capacitor/WebView), and **Windows + Linux Desktop App** (Tauri or embedded WebView).
   - Native Android apps with existing Room/SQLite persistence (such as `AutoSpanish`): **Jetpack Compose** implementing matching motion physics and anti-slop tokens on Android paired with React 19 Web + Windows/Linux Desktop views sharing the offline data store.
   - OS-locked host utilities (`sane-windows`): build ONLY the target OS (`[project] single_os = "windows"`); do not ship meaningless Android APKs or macOS/Linux builds for Windows Registry tools. Ensure every published README download link and GitHub Pages URL returns HTTP 200.

## 2. Ten Interaction Physics & UX Laws (Rules 116-125)

1. Pulse to confirm success (Rule 116): Trigger a crisp tactile confirmation pulse (`ui-pulse-confirm` / spring scale) on saves, copies, applies, and submissions.
2. Morph in place (Rule 117): Expand or morph the active element in place (`ui-expand-morph`, CSS `grid-template-rows`, `AnimatedContent`) instead of swapping unrelated DOM blocks.
3. Blur-crossfade icons (Rule 118): Swap stateful icons through a subtle blurred crossfade (`ui-icon-morph` / `Crossfade` + blur) so icons morph cleanly instead of blinking.
4. Rubber-band overscroll (Rule 119): Give scrollable containers edge resistance and rubber-band bounce (`ui-rubber-scroll`, `overscroll-behavior`, custom spring bounce) rather than dead hard stops.
5. Mask reveals (Rule 120): Introduce drawers, modals, and panels via directional `clip-path` / `mask-image` reveals (`ui-mask-reveal`) instead of linear fade-only opacity transitions.
6. Stage focus and dim the rest (Rule 121): Dim inactive chrome (`ui-focus-scrim` + `inert`) whenever an editor, modal, or drawer takes focus.
7. Frequency-of-use motion scaling (Rule 122): Keep high-frequency repeated controls crisp (`<= 100ms` or instant), reserve richer springs for infrequent transitions, and always respect `prefers-reduced-motion`.
8. Fitts's Law sizing and reach (Rule 123): Keep interactive targets `>= 44x44px` (`48x48dp` Android) and place primary CTAs inline next to active work cleanly.
9. Hick's Law progressive disclosure (Rule 124): Cap primary flat toolbar/menu choices (`<= 6` sibling buttons) and move secondary actions into a `"More options"` or `"Advanced"` drawer.
10. Doherty Threshold under 400ms (Rule 125): Acknowledge clicks immediately with optimistic UI state, instant pending skeletons, or client-side compute so interactive loops stay under `400ms`.

## 3. Twenty Zero-Tolerance Anti-AI-Slop Rules (Rules 126-145)

Never ship any of these tells across JSX, HTML, CSS, Compose, or Android XML (verified deterministically by `ai_linter.py`):
- Rule 126: Arrows on every button (`->`, Unicode right arrow, `ArrowRight` inside standard action buttons).
- Rule 127: Little dots separating words in UI copy or chips (`Fast · Local · Open`).
- Rule 128: Overused stacked uppercase tracked eyebrow labels above headings.
- Rule 129: Cream or beige default AI backgrounds (`#f5f0e8`, `#fdfbf7`, `#faf7f2`, `bg-amber-50`).
- Rule 130: One italic word inside a headline (`<h1>Word <em>italic</em></h1>`).
- Rule 131: Sparkle icons (`Sparkles`, `AutoAwesome`, sparkle characters or 4-point star SVGs).
- Rule 132: Wrapping every section or control group in identical `.card` boxes.
- Rule 133: The hype word `quiet` or `quietly` in visible UI strings.
- Rule 134: Decorative `01`, `02`, `03` numbered section badges.
- Rule 135: Pulsing green status dots (`animate-pulse` on green/emerald circles).
- Rule 136: Blurry gradient glow blobs behind heroes (`blur-3xl` glow overlays).
- Rule 137: `Instrument Serif` typography anywhere in styles or font imports.
- Rule 138: Colored left accent borders (`border-l-4`, `border-left: 4px solid ...`).
- Rule 139: Three icon cards in a row (`grid-cols-3` icon-card boilerplate).
- Rule 140: Pill badge stacked directly above a headline.
- Rule 141: Hype use of the word `real` in UI copy (`Built for real craft`).
- Rule 142: Made-up hero metrics (`99.9%`, `10x faster`, `10,000+ users`).
- Rule 143: Choppy two-word AI tagline sentences (`Zero bloat. Pure speed.`).
- Rule 144: Sections fading in on scroll (`IntersectionObserver` / `whileInView` fade-ins).
- Rule 145: Decorative dithering or SVG `feTurbulence` noise overlays on UI surfaces.

## 4. Product Direction, DESIGN.md & Knowledge Lookup

Before coding a screen, write 4 brief lines derived from the app's own domain (`taste-skill` + `unslop` + `impeccable` + `awesome-design-md`):
- World: Tangible domain reference (typography, neutral ramp tint, and material cues). Read project `DESIGN.md` if present, or emit a starter preset via `adt design --design-md <brand>` (`linear.app`, `stripe`, `vercel`, `raycast`, `supabase`, `claude`).
- Primary focus: One rich domain centerpiece (chart, waveform, simulator canvas, or live recipe/flashcard view) surrounded by calm neutrals. Never open with a spreadsheet directory, equal-weight card wall, or empty void stage; design home hubs after top non-tool apps (featured intent hero + live preview + asymmetric shelves, scaled artifacts filling 60-70% of studio space, sculpted tonal elevation, and single-accent discipline; see the [Non-tool GUI reference](../../docs/NON_TOOL_GUI_PATTERNS.md)).
- Tokens & layout: Use 4px spacing increments, tabular figures for telemetry/finance/aerospace numbers, light + dark themes with `>= 4.5:1` WCAG AA contrast, selectable instructional/status text, and wheel-safe numeric inputs.
- Component registries: Run `adt design "<query>" -c components` or set `category: components` in MCP. Review the upstream source, dependencies, keyboard behavior, and reduced-motion support before adopting code.
- Design lookup tools: Run `adt design "<query>"` or MCP `lookup_ui_ux_design` to pull palettes, fonts, `DESIGN.md` presets, and Impeccable steering verbs (`polish`, `bolder`, `quieter`, `typeset`).
- Friction & truthfulness pass: Apply [UNSLOP-ANYTHING.md](UNSLOP-ANYTHING.md) to audit error/empty/offline states, mobile native navigation, copy clarity, and generic 2026 card/token sprawl before visual polish.

## 5. Multi-Viewport Verification Gate

Run `adt ui audit`, capture headless screenshots at `360x780`, `768x1024`, `1280x800`, and `1920x1080` across light and dark themes (`--ctl-min: 46px` CSS / `48dp` Compose), inspect renders for clipped controls, overlaps, dark-mode white leaks, raw `<input type="file">`, fixed-bar scroll clipping, stub `'Connected'` / generic `'output'` names, raw TeX tokens (`\lambda`), or Windows console flashes (Rules 149-152, 154), verify `< 400ms` Doherty latency in `ui_evidence.json`, check `>= 4.5:1` WCAG AA contrast for `--ui-danger` and accent text across every preset, keep modal focus restore + Tab trapping active, and achieve `None. Lint clean.` on `ailint . --level strict --full`.

For Tauri v2 desktop builds, verify `src-tauri/Cargo.toml` sets `default = ["custom-protocol"]` (`custom-protocol = ["tauri/custom-protocol"]`) so release binaries embed `frontendDist` instead of connecting to `devUrl`, assert `!tauri::is_dev()` plus embedded HTML/WASM assets in `--self-test`, launch the compiled release binary interactively via WebView2/WebKit CDP (`http://tauri.localhost` with zero page errors and working IPC), and use kernel locks (`File::try_lock()`) instead of `create_new` lock files.
