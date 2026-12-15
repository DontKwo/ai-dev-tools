---
name: repo-triage
description: Evidence-based repo audit ending in CONTINUE, TARGETED, DIMINISHING or DONE. Use for open-ended repo-quality requests such as "audit", "what's wrong with this repo", "find and fix problems", "improve this repo", "harden", "clean up", "what else should we do", "is this done", "keep going", "another pass". Not for scoped tasks ("fix this failing test", "add flag X") and not for issue or PR triage.
---

# Repo triage

Open-ended "find what's bad and fix it" requests never converge: every pass produces a new list. This skill ends each audit with one honest verdict: CONTINUE, TARGETED, DIMINISHING or DONE. "Nothing worth doing" and "lots to do" are both legitimate results. Neither is a default. Either one without evidence is a failure.

## Trigger conditions

Use for open-ended repo-quality requests: "audit", "what's wrong with this repo", "find and fix problems", "improve this repo", "harden", "clean up", "what else should we do", "is this done", "keep going", "another pass".

Do not use for scoped tasks ("fix this failing test", "add flag X"). For issue or PR backlogs use `triage`.

Change nothing in the repo until Phase 4 has produced a verdict.

## Phase 0: gates and ledger

1. Identify the repo type and the user's stated goal. If the goal is unclear and the verdict depends on it, ask one question, then continue.
2. Run `adt repo-triage gates --record --round N` (MCP `repo_triage_run_gates`). N is 1 on a new ledger, otherwise the `next_round` that `adt repo-triage status` prints. Gates: tests, strict linter, type check, `doctor.py`, secret scan, dependency scan, build or setup smoke. A failing gate is a finding. A passing gate is health evidence. A skipped gate goes under "not checked".
3. Read `.triage/ledger.json` through `adt repo-triage status`. Never re-report a ledger finding as new. Show what was fixed, wontfix, deferred and reopened since the last round.

## Phase 1: evidence-based discovery

Every finding needs a file and line or a repro command, concrete evidence, who is affected, and a category. Record each one with `adt repo-triage record` (MCP `repo_triage_record`). A hunch without evidence is logged with `--hunch`. Hunches are kept apart and do not count toward any verdict.

Categories:

- correctness
- security
- test-quality: include mutation spot-checks (break one line, confirm a test fails, restore it)
- reliability-ux
- gui-ui: run the interface; never judge it from source alone
- maintainability: only when it causes bugs or friction
- performance: measured only
- docs-dx
- features: only with evidence of user need

Extra lenses when the repo is ai-dev-tools or is configured by it:

- instruction-token footprint, measured with `adt tokens` (`token_budget.py`) before and after
- drift between synced rule files
- linter false-positive and false-negative rates per rule
- fixer safety
- skill trigger precision
- MCP schema quality
- Windows, macOS and Linux parity
- setup idempotency

## Phase 2: scoring

- Severity: P0 breaks users, data or security. P1 real defect. P2 minor friction. P3 cosmetic.
- Confidence: verified (reproduced or shown in code), probable, speculative.
- Cost: S, M or L.
- Ask whether a maintainer would merge the fix. Work with negative expected value is not work.

## Phase 3: audit the audit

1. Run at least two independent passes per round, using different methods (for example pass A reads module by module, pass B runs the product and attacks its behavior).
2. Pass B must not see pass A's list. Give pass B to a fresh-context subagent briefed only with the repo path, the goal, its method and the output of `adt repo-triage status --before-round N`. With no subagent available, run pass B yourself with a different method and close it with `--independent no`.
3. Close each pass: `adt repo-triage record --pass-done --round N --pass A --method "<how you searched>" --independent yes`.
4. Run `adt repo-triage estimate`. It reports the overlap between the passes and a Lincoln-Petersen estimate of total defects with its uncertainty. When it answers "not meaningful" (zero overlap or tiny samples), report that instead of a number.
5. Track yield per round with `adt repo-triage status`. Convergence means yield decaying to zero with only P3s left.

## Phase 4: verdict

Run `adt repo-triage verdict-template --verdict <X>` (MCP `repo_triage_verdict`) and fill in every `<FILL>` field. The command refuses a verdict the ledger does not support.

- CONTINUE: verified P0 or P1 findings exist, or the hidden-defect estimate is large. List the work ordered by value over cost.
- TARGETED: a few specific items are worth doing. List exactly those items, and what is NOT being done and why.
- DIMINISHING: only minor items remain. Give a short optional list and recommend stopping unless the user has a specific goal.
- DONE: gates pass, no verified P0 to P2, yield converged. State plainly: "This repo is in a good state; additional work would add little." List what was checked.

Every verdict states its confidence, the supporting evidence, what was NOT checked, and the estimated token and effort cost against the expected benefit.

After the verdict, fix only what the verdict lists and the user approves. Close each item with `adt repo-triage record --id F-0001 --status fixed --note "<commit or test>"`.

## Hard rules

- DONE and CONTINUE both require evidence.
- Never pick DONE to save effort. Never pad findings to look thorough.
- Never inflate severity.
- Never count one defect twice under different framings. Use `--same-as` when two descriptions are the same defect.
- wontfix and deferred findings stay closed unless there is new evidence (`--new-evidence`).
- Judge against the user's stated goal, not against an ideal repo. If the goal is unclear and the verdict depends on it, ask one question.
- Report uncertainty as it is.
- Do not expand scope: findings unrelated to the current task go into the ledger and the final report, not into fixes.
