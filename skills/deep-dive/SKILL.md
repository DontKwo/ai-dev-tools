---
name: deep-dive
description: Survey codebase, spot friction and unstated requirements, author an actionable spec with vertical tickets, and implement cleanly.
---

# Deep Dive & Spec Architecture

Execute a pre-implementation survey, freeze unambiguous specs and vertical slices, infer implicit quality requirements, and implement end to end.

## Trigger Conditions

Activate immediately when a prompt asks to investigate, brainstorm, propose architecture, fix systemic issues across modules, improve UX proactively, or tackle an open-ended objective (for open-ended "audit / is this done" requests, run `repo-triage` first).

## Mandatory Workflow

1. Survey first: Run `adt deep-dive scaffold . --topic "<objective>"` (or MCP `run_deep_dive_survey`) and map entrypoints with `adt repo-map` / `adt ctx search`.
2. Inspect targeted slices (`adt slice`) across primary modules, sibling callers, tests, and UI surfaces. Resolve architectural unknowns with `grill-user` before coding.
3. Infer implicit requirements: Surface failure modes, error handling, input bounds, persistence guarantees, `< 400ms` latency, multi-platform delivery, and UI rewrite opportunities upfront.
4. Freeze spec & vertical tracer-bullet tickets: Record crisp acceptance criteria, public test seams, and ordered sequential steps (`step -> verify`) in an external temporary plan via `adt deep-dive scaffold . --to-plan` or `adt plan init` (never inside repo roots, keeping Rule 101 clean).
5. Implement & verify sequentially: Query the active step via `adt plan --next --context`, update markers (`in-progress`, `done`, `tested`, `verified`), work one step at a time without spawning parallel agents unless requested, drive each slice via `implement` + `tdd` + `ui-redesign`, finish with `None. Lint clean.`, and run `adt plan finish` to delete the temporary plan.
