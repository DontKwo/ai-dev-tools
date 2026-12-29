---
name: continue
description: Resume interrupted work after a context or quota cutoff by checking live disk state, finishing open plan steps, and verifying cleanly.
---

# Continue interrupted work

Quota cut you off mid-task. Re-check the current state of the files, then finish whatever's left from the original plan.

## Trigger conditions

Activate immediately when the user invokes `/continue`, says `continue`, or resumes an interrupted session.

## Mandatory recovery workflow

1. Inspect live workspace state immediately via `adt continue .` (or `aicontinue .`) or MCP `continue_work`, and check active sequential plans via `adt plan --next --context`.
2. Re-read modified, untracked, and pending files on disk (`adt slice` for targeted sections) instead of trusting memory from before the interruption.
3. Reconcile actual file contents against the active plan step markers (`adt plan status`) and complete remaining items sequentially without spawning parallel agents unless requested.
4. Complete every unfinished implementation, registration, sync, and test step without skipping edge cases or sibling defects, updating step markers as each passes.
5. Run the test suite, self-tests, and `ai_linter.py . --level strict` until every check passes cleanly, then run `adt plan finish` to remove the temporary plan.
