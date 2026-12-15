---
name: deep-dive
description: Survey codebase, spot friction and silent bugs, and write a full design doc before editing on open research or architecture tasks.
---

# Deep dive

Execute a complete pre-implementation survey and author a design document whenever a prompt requests investigation, ideation, broad refactoring, or root-cause problem finding without narrow file targets.

## Trigger conditions

Activate immediately when a task asks to investigate, brainstorm, propose architecture, fix systemic issues across modules, improve user experience proactively, or solve open-ended defects.
For open-ended audit, improve or "is this done" requests use `repo-triage` first.

## Mandatory workflow

1. Survey the entire problem surface first by running `adt deep-dive scaffold . --topic "<objective>"` (or MCP `run_deep_dive_survey`) and mapping symbols via `adt repo-map` / `adt ctx search`.
2. Inspect targeted slices (`adt slice`) of primary source files, sibling modules, tests, CLI/MCP boundaries, and UI/GUI surfaces before proposing edits; delegate wide multi-file surveys to `research` subagents with compact return contracts (`caveman`).
3. Proactively identify unrequested shortcomings, silent failure paths, edge cases, contrast/layout/a11y friction, and sibling defects across related files.
4. Write a concise design document capturing system inventory, verified `file:line` evidence, failure modes, UX fixes, and an execution plan.
5. Implement every fix cleanly from the design document, write regression tests for each failure mode, and verify with tests and strict linting.
