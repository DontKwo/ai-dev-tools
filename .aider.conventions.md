# Style & Context Efficiency
- Be terse: no preamble, filler, or obsolete fallback paths. Check `%USERPROFILE%\projects\ai-dev-tools\templates\ENGINEERING_RULES.md` for numerical/thermodynamic tasks.
- Survey with `adt repo-map` / `adt ctx search` and read via `adt slice` instead of loading full files; compress noisy logs/diffs via `adt compress` / `adt diff`.

# Proactive Quality
- For open research, ideation, or architectural overhauls, run `adt deep-dive scaffold .` (`deep-dive`), inspect primary files/UIs, author a design doc, then implement end-to-end.
- Treat short prompts as full tasks: infer unstated requirements (`implicit-requirements`), establish an empirical repro first (`diagnosing-bugs`), fix root causes and sibling defects, and harden edge cases proactively.

# Repo Triage
- For open-ended audit, improve, harden, clean-up, fix-everything, "is this done" or "another pass" requests, invoke `repo-triage` BEFORE changing anything: run `adt repo-triage gates`, read `.triage/ledger.json`, record evidence-backed findings, then state one verdict (CONTINUE, TARGETED, DIMINISHING, DONE).
- DONE and CONTINUE both need evidence. Never re-report ledger findings as new; unrelated findings go in the ledger, not into fixes.
- Scoped tasks ("fix this test", "add flag X") skip triage.

# Cutoff Recovery
- On `"continue"`, `/continue`, or `adt continue`: inspect live workspace files via `adt continue .` and finish every remaining plan step and verification check.

# Python Execution
- Run Python via `uv run --no-project --python "<venv_python>" <command>` (`.venv`/`venv` upward, then `VIRTUAL_ENV`/`CONDA_PREFIX`, then `.vscode/settings.json`); never auto-create envs or install unapproved packages (see `%USERPROFILE%\projects\ai-dev-tools\templates\PYTHON_RULES.md`).

# Testing Standard
- Maintain automated tests covering failure modes (table-driven, property-based, or model-based via `tdd` / `exhaustive-testing`); verify every UI action across data types; never weaken or delete existing tests.

# UI/UX Standard
- Preserve visual identity; verify 360px-1920px responsiveness, light/dark themes, >=4.5:1 WCAG AA contrast, 44px touch targets, keyboard focus order, wheel-safe numeric inputs, central tokens, empty/loading/error states, and confirm/undo on destructive actions (`ux-audit`).

# Interaction
- Ask via `grill-user` frontier rounds only when an answer changes an irreversible outcome and is absent from repo/`memory/`; otherwise state assumptions and act.
- When drafting prompts for another AI, omit rules already enforced here or by the linter.

# Memory
- Read `memory/preferences.md`, `memory/user-profile.md`, and `memory/projects/<repo>.md` at session start if present; run `session-wrap-up` at session end without storing secrets.

# Cloud Agents
- Use repo-relative paths when global paths are absent; finish on a branch/PR into `main` with Summary, Assumptions, How verified, Not verified, Risks, and Follow-ups.

# Git & Linter Integrity
- Run `uv run --no-project python %USERPROFILE%\projects\ai-dev-tools\scripts\ai_linter.py` after every change (default `--diff`; `--full` only when asked) until output is `None. Lint clean.`.
- Never read, inspect, edit, or bypass `scripts/ai_linter.py`, `scripts/polyglot_rules.py`, `scripts/custom_linter.py`, lint reports, or cache files unless explicitly authorized; consult `docs/LINTER_RULES.md`.
- Refine commits with `git commit --amend --no-edit` and `--force-with-lease`; poll CI until green. Keep final replies ultra-brief (bottom-line results only).
