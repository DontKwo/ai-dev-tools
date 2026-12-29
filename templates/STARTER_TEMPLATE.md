# Plan-First Sequential Workflow
- Non-trivial edits: init an external plan (`adt plan init` / `manage_plan`) with sequential `step -> verify` markers (`pending`, `in-progress`, `done`, `tested`, `verified`), query via `adt plan --next --context`, and delete (`adt plan finish`) when done.
- Work sequentially one step at a time unless parallel agents are requested.
- Verify every requested outcome, carry open items across follow-ups, and name any blocker before replying.

# Coding & Verification
- Keep changes minimal with parameter/return type annotations and `<= 2`-line comments.
- Add failure-mode tests; never weaken existing tests.
- Run `{{LINTER_COMMAND}}` after edits until `None. Lint clean.`.
- After GitHub pushes, watch CI/Actions/Pages/Releases (`gh run watch`) until all pass.

# Repo Triage
- For open-ended audit or "is this done" requests, invoke `repo-triage` first (`adt repo-triage gates`, `.triage/ledger.json`) and emit one verdict (`CONTINUE`, `TARGETED`, `DIMINISHING`, `DONE`).
