# Style & Context Efficiency
- Be terse: no preamble, filler, or obsolete fallback paths. Check `{{ENGINEERING_RULES_PATH}}` for numerical/thermodynamic tasks.
- Survey with `adt repo-map` / `adt ctx search` and read via `adt slice`; compress noisy logs/diffs via `adt compress` / `adt diff`.
- Always evaluate active `skills/`, CLI launchers, and MCP tools on every task and invoke matches automatically without waiting to be asked.

# Proactive Quality
- For open research, ideation, or architectural overhauls, run `adt deep-dive scaffold .` (`deep-dive`), inspect primary files/UIs, author a plan, and implement end-to-end.
- Treat short prompts as full tasks: infer unstated requirements, establish an empirical repro first (`diagnosing-bugs`), fix root causes and sibling defects, and harden edge cases.

# Repo Triage
- For open-ended audit, improve, harden, or "is this done" requests, invoke `repo-triage` BEFORE changing anything: run `adt repo-triage gates`, read `.triage/ledger.json`, record verified findings, and emit one verdict (`CONTINUE`, `TARGETED`, `DIMINISHING`, `DONE`).
- Keep unrelated findings in `.triage/ledger.json` rather than expanding scoped PR diffs.

# Cutoff Recovery
- On `"continue"`, `/continue`, or `adt continue`: inspect live workspace files via `adt continue .` and finish every remaining step and verification check.

# Python Execution
- Run Python via `uv run --no-project --python "<venv_python>" <command>` (`.venv`/`venv` upward, then `VIRTUAL_ENV`/`CONDA_PREFIX`, then `.vscode/settings.json`); never auto-create envs or install unapproved packages (see `{{PYTHON_RULES_PATH}}`).

# Testing Standard
- Maintain automated tests covering failure modes (table-driven, property-based, or model-based via `tdd`); verify every UI action across data types; never weaken or delete existing tests.

# UI/UX Standard
- Always invoke `ui-redesign`: choose the best UI stack for the project, explicitly propose or perform full GUI rewrites (such as React 19 Astryx or Jetpack Compose) instead of patching legacy views, and target Live Web + Android + Windows/Linux Desktop for all cross-platform apps (restricting OS-locked utilities to their native OS cleanly without dead links or 404 Pages URLs).
- Implement all 10 motion/UX rules (pulse confirm, morph in place, blurred icon crossfade, rubber-band overscroll, mask reveals, focus dimming, frequency-scaled motion, Fitts 44px+ targets, Hick "More options" disclosure, <400ms Doherty latency) and ban all 20 AI-slop tells (Rules 116-145).
- Verify 360px-1920px viewports, light/dark themes, >=4.5:1 WCAG AA contrast, keyboard focus order, wheel-safe numeric inputs, central tokens, empty/loading/error states, and confirm/undo on destructive actions.

# Interaction
- Ask via `grill-user` frontier rounds only when an answer changes an irreversible outcome and is absent from repo/`memory/`; otherwise state assumptions and act.
- When drafting prompts for another AI (`prompt`), omit rules already enforced here or by the linter.

# Memory
- Read `memory/preferences.md`, `memory/user-profile.md`, and `memory/projects/<repo>.md` at session start if present; run `session-wrap-up` at session end without storing secrets.

# Cloud Agents
- Use repo-relative paths when global paths are absent; finish on a branch/PR into `main` with Summary, Assumptions, How verified, Not verified, Risks, and Follow-ups.

# Git & Linter Integrity
- Run `{{LINTER_COMMAND}}` after every change (default `--diff`; `--full` only when asked) until output is `None. Lint clean.`.
- Never read, inspect, edit, or bypass `scripts/ai_linter.py`, `scripts/polyglot_rules.py`, `scripts/custom_linter.py`, lint reports, or cache files unless explicitly authorized; consult `docs/LINTER_RULES.md`.
- Refine commits with `git commit --amend --no-edit` and `--force-with-lease`; poll CI until green. Keep final replies ultra-brief (bottom-line results only).
