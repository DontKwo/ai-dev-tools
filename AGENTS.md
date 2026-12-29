# Style & Context Efficiency
- Be terse: no preamble, filler, or obsolete fallback paths. Check `%USERPROFILE%\projects\ai-dev-tools\templates\ENGINEERING_RULES.md` for numerical/thermodynamic tasks.
- Survey with `adt repo-map` / `adt ctx search` and read via `adt slice`; compress noisy logs/diffs via `adt compress` / `adt diff`.
- Never create or recommend empty stubs, workarounds, or fake actions. Defer heavy imports (`pandas`, `matplotlib`, `cv2`, `OCP`, `rembg`, `whisper`) off CLI/GUI startup paths via `_load_*` lazy helpers (Rule 146), and cache parsed static catalogs (`OnceLock`/`@lru_cache`) plus SQLite connections (Rule 147).
- Strip release binaries (`lto`, `strip`), exclude bloat test modules from PyInstaller, and never embed base64 rasters in `.svg` (Rule 148).
- Always evaluate active `skills/`, CLI launchers, and MCP tools on every task and invoke matches automatically without waiting to be asked.

# Plan-First Sequential Execution
- For any task larger than a quick single-spot edit, create a sequential design/plan document before editing code via `adt plan init` or MCP `manage_plan` (stored outside the repository at `adt plan path`, never as root `PLAN.md`/`DESIGN.md`).
- Break plans into ordered steps (`step -> verify -> next step`) with explicit status markers (`pending`, `in-progress`, `done`, `tested`, `verified`) and persistent context notes in `## Context & Goal`.
- Query and update plans incrementally via `adt plan --next --context`, `--above N`, `--below N`, `step`, `section`, `grep`, and `mark` to save context; delete the temporary plan via `adt plan finish` once all steps pass.
- Always work sequentially one step at a time; never spawn parallel subagents or swarms unless the user explicitly asks for parallel agents.
- Track every requested outcome, including research and verification, and carry open items across follow-ups. Finish and verify each deliverable before calling it done. Before replying, check the original request and name any unfinished item and its exact blocker. A plan or adjacent work does not count as completion.

# Proactive Quality
- For open research, ideation, or architectural overhauls, run `adt deep-dive scaffold .` (`deep-dive`), inspect primary files/UIs, author a plan, and implement end-to-end.
- Treat short prompts as full tasks: infer unstated requirements, establish an empirical repro first (`diagnosing-bugs`), fix root causes and sibling defects, preserve manual user edits, supply realistic domain defaults automatically, and harden edge cases without pausing halfway.

# Repo Triage
- For open-ended audit, improve, harden, or "is this done" requests, invoke `repo-triage` BEFORE changing anything: run `adt repo-triage gates`, read `.triage/ledger.json`, record verified findings, and emit one verdict (`CONTINUE`, `TARGETED`, `DIMINISHING`, `DONE`).
- Keep unrelated findings in `.triage/ledger.json` as separate ledger entries outside scoped PR diffs.

# Cutoff Recovery
- On `"continue"`, `/continue`, or `adt continue`: inspect live workspace files via `adt continue .` and finish every remaining step and verification check.

# Python Execution
- Run Python via `uv run --no-project --python "<venv_python>" <command>` (`.venv`/`venv` upward, then `VIRTUAL_ENV`/`CONDA_PREFIX`, then `.vscode/settings.json`); never auto-create envs or install unapproved packages (see `%USERPROFILE%\projects\ai-dev-tools\templates\PYTHON_RULES.md`).

# Testing Standard
- Maintain automated tests covering failure modes (table-driven, property-based, or model-based via `tdd`). Verify every UI action across data types, and never weaken or delete existing tests.

# UI/UX Standard
- Always invoke `ui-redesign`: choose the best UI stack for the project, propose or execute full GUI rewrites (such as React 19 Astryx or Jetpack Compose) when upgrading older views, and target Live Web + Android + Windows/Linux Desktop for cross-platform apps cleanly without dead links or 404 URLs.
- Implement all 10 motion/UX rules (pulse confirm, morph in place, blurred icon crossfade, rubber-band overscroll, mask reveals, focus dimming, frequency-scaled motion, Fitts 44px+ targets, Hick "More options" disclosure, <400ms Doherty latency) and ban all 20 AI-slop tells (Rules 116-145).
- Verify 360px-1920px viewports, light/dark themes, >=4.5:1 WCAG AA contrast, keyboard focus order, wheel-safe numeric inputs, central tokens, empty/loading/error states, and confirm/undo on destructive actions.
- Launch built web/desktop/mobile UIs headlessly across desktop (`1280x800`) and mobile (`360x780`) in light and dark themes, inspect screenshots visually, and fix clipped controls, overlapping targets, dark-mode white leaks, raw `<input type="file">`, fixed-bar scroll clipping, inline setup walls, raw LaTeX tokens (`\lambda`/`tau_0`), fake `"Connected"` stubs, or generic `"converted"` filenames (Rules 149-151, 154).
- Suppress console window flashes (`windows_subsystem`, `--windowed`, `CREATE_NO_WINDOW`) and bind native app icons across EXE, taskbar, and Explorer on Windows desktop apps (Rule 152).

# Interaction
- Ask via `grill-user` frontier rounds only when an answer changes an irreversible outcome and is absent from repo/`memory/`; otherwise state assumptions and act.
- When drafting prompts for another AI (`prompt`), omit rules already enforced here or by the linter.

# Memory
- Read `memory/preferences.md`, `memory/user-profile.md`, and `memory/projects/<repo>.md` at session start if present; run `session-wrap-up` at session end without storing secrets.

# Cloud Agents
- Use repo-relative paths when global paths are absent; finish on a branch/PR into `main` with Summary, Assumptions, How verified, Not verified, Risks, and Follow-ups.

# Git & Linter Integrity
- Run `uv run --no-project python %USERPROFILE%\projects\ai-dev-tools\scripts\ai_linter.py` after every change (default `--diff`; `--full` only when asked) until output is `None. Lint clean.`.
- Never read, inspect, edit, or bypass `scripts/ai_linter.py`, `scripts/polyglot_rules.py`, `scripts/custom_linter.py`, lint reports, or cache files unless explicitly authorized; consult `docs/LINTER_RULES.md`.
- Batch all fixes into a single consolidated PR per repo without `good first issue`/`help wanted` labels, ensure CI skips non-applicable OS builds (`single_os`) and sets Pages `enablement: true`, refine commits with `--amend` + `--force-with-lease`, watch GitHub CI/CD, Actions, Pages deployments, and Releases (`gh run watch`, `gh run list`, `gh release view`) after every push until all checks pass, and verify every live Pages/release asset URL returns HTTP 200 (Rule 153). Keep final replies ultra-brief.

<!-- BEGIN AI-DEV-TOOLS -->
# Style & Context Efficiency
- Be terse: no preamble, filler, or obsolete fallback paths. Check `%USERPROFILE%\projects\ai-dev-tools\templates\ENGINEERING_RULES.md` for numerical/thermodynamic tasks.
- Survey with `adt repo-map` / `adt ctx search` and read via `adt slice`; compress noisy logs/diffs via `adt compress` / `adt diff`.
- Never create or recommend empty stubs, workarounds, or fake actions. Defer heavy imports (`pandas`, `matplotlib`, `cv2`, `OCP`, `rembg`, `whisper`) off CLI/GUI startup paths via `_load_*` lazy helpers (Rule 146), and cache parsed static catalogs (`OnceLock`/`@lru_cache`) plus SQLite connections (Rule 147).
- Strip release binaries (`lto`, `strip`), exclude bloat test modules from PyInstaller, and never embed base64 rasters in `.svg` (Rule 148).
- Always evaluate active `skills/`, CLI launchers, and MCP tools on every task and invoke matches automatically without waiting to be asked.

# Plan-First Sequential Execution
- For any task larger than a quick single-spot edit, create a sequential design/plan document before editing code via `adt plan init` or MCP `manage_plan` (stored outside the repository at `adt plan path`, never as root `PLAN.md`/`DESIGN.md`).
- Break plans into ordered steps (`step -> verify -> next step`) with explicit status markers (`pending`, `in-progress`, `done`, `tested`, `verified`) and persistent context notes in `## Context & Goal`.
- Query and update plans incrementally via `adt plan --next --context`, `--above N`, `--below N`, `step`, `section`, `grep`, and `mark` to save context; delete the temporary plan via `adt plan finish` once all steps pass.
- Always work sequentially one step at a time; never spawn parallel subagents or swarms unless the user explicitly asks for parallel agents.
- Track every requested outcome, including research and verification, and carry open items across follow-ups. Finish and verify each deliverable before calling it done. Before replying, check the original request and name any unfinished item and its exact blocker. A plan or adjacent work does not count as completion.

# Proactive Quality
- For open research, ideation, or architectural overhauls, run `adt deep-dive scaffold .` (`deep-dive`), inspect primary files/UIs, author a plan, and implement end-to-end.
- Treat short prompts as full tasks: infer unstated requirements, establish an empirical repro first (`diagnosing-bugs`), fix root causes and sibling defects, preserve manual user edits, supply realistic domain defaults automatically, and harden edge cases without pausing halfway.

# Repo Triage
- For open-ended audit, improve, harden, or "is this done" requests, invoke `repo-triage` BEFORE changing anything: run `adt repo-triage gates`, read `.triage/ledger.json`, record verified findings, and emit one verdict (`CONTINUE`, `TARGETED`, `DIMINISHING`, `DONE`).
- Keep unrelated findings in `.triage/ledger.json` as separate ledger entries outside scoped PR diffs.

# Cutoff Recovery
- On `"continue"`, `/continue`, or `adt continue`: inspect live workspace files via `adt continue .` and finish every remaining step and verification check.

# Python Execution
- Run Python via `uv run --no-project --python "<venv_python>" <command>` (`.venv`/`venv` upward, then `VIRTUAL_ENV`/`CONDA_PREFIX`, then `.vscode/settings.json`); never auto-create envs or install unapproved packages (see `%USERPROFILE%\projects\ai-dev-tools\templates\PYTHON_RULES.md`).

# Testing Standard
- Maintain automated tests covering failure modes (table-driven, property-based, or model-based via `tdd`). Verify every UI action across data types, and never weaken or delete existing tests.
- Fix every in-scope test, lint, build, and audit finding and rerun the original gates before declaring completion. Keep checks intact. Stop only for an external blocker or required user decision, and state exactly what prevented verification.

# UI/UX Standard
- Always invoke `ui-redesign`: choose the best UI stack for the project, propose or execute full GUI rewrites (such as React 19 Astryx or Jetpack Compose) when upgrading older views, and target Live Web + Android + Windows/Linux Desktop for cross-platform apps cleanly without dead links or 404 URLs.
- Implement all 10 motion/UX rules (pulse confirm, morph in place, blurred icon crossfade, rubber-band overscroll, mask reveals, focus dimming, frequency-scaled motion, Fitts 44px+ targets, Hick "More options" disclosure, <400ms Doherty latency) and ban all 20 AI-slop tells (Rules 116-145).
- Verify 360px-1920px viewports, light/dark themes, >=4.5:1 WCAG AA contrast, keyboard focus order, wheel-safe numeric inputs, central tokens, empty/loading/error states, and confirm/undo on destructive actions.
- Launch built web/desktop/mobile UIs headlessly across desktop (`1280x800`) and mobile (`360x780`) in light and dark themes, inspect screenshots visually, and fix clipped controls, overlapping targets, dark-mode white leaks, raw `<input type="file">`, fixed-bar scroll clipping, inline setup walls, raw LaTeX tokens (`\lambda`/`tau_0`), fake `"Connected"` stubs, or generic `"converted"` filenames (Rules 149-151, 154).
- Suppress console window flashes (`windows_subsystem`, `--windowed`, `CREATE_NO_WINDOW`) and bind native app icons across EXE, taskbar, and Explorer on Windows desktop apps (Rule 152).

# Interaction
- Ask via `grill-user` frontier rounds only when an answer changes an irreversible outcome and is absent from repo/`memory/`; otherwise state assumptions and act.
- When drafting prompts for another AI (`prompt`), omit rules already enforced here or by the linter.
- Report verified outcomes. Keep recovered failures, retries, and tool counts in tool details unless requested.

# Memory
- Read `memory/preferences.md`, `memory/user-profile.md`, and `memory/projects/<repo>.md` at session start if present; run `session-wrap-up` at session end without storing secrets.

# Cloud Agents
- Use repo-relative paths when global paths are absent; finish on a branch/PR into `main` with Summary, Assumptions, How verified, Not verified, Risks, and Follow-ups.

# Git & Linter Integrity
- Run `uv run --no-project python %USERPROFILE%\projects\ai-dev-tools\scripts\ai_linter.py` after every change (default `--diff`; `--full` only when asked) until output is `None. Lint clean.`.
- Never read, inspect, edit, or bypass `scripts/ai_linter.py`, `scripts/polyglot_rules.py`, `scripts/custom_linter.py`, lint reports, or cache files unless explicitly authorized; consult `docs/LINTER_RULES.md`.
- Batch all fixes into a single consolidated PR per repo without `good first issue`/`help wanted` labels, ensure CI skips non-applicable OS builds (`single_os`) and sets Pages `enablement: true`, refine commits with `--amend` + `--force-with-lease`, watch GitHub CI/CD, Actions, Pages deployments, and Releases (`gh run watch`, `gh run list`, `gh release view`) after every push until all checks pass, and verify every live Pages/release asset URL returns HTTP 200 (Rule 153). Keep final replies ultra-brief.
<!-- END AI-DEV-TOOLS -->
