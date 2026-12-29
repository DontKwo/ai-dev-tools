---
name: implement
description: Execute an approved spec or ticket end-to-end with workspace checkpoints, TDD cycles, strict linting, and code review.
---

# Implement Spec or Ticket

Drive an approved specification, phased plan, or ordered ticket list to merge-ready code cleanly and deterministically.

## Execution Sequence

1. Pre-flight inspection: Ensure an external sequential plan exists (`adt plan init` or `adt plan --next --context`), read targeted slices (`adt slice`), and inspect `GLOSSARY.md` if present. Compute blast radius (`adt graph <target>`) and save a checkpoint via `adt checkpoint save "pre-implement"` (or `manage_checkpoints`) before multi-file edits.
2. Sequential slice execution: Work one step at a time (`adt plan mark <N> in-progress` -> implement -> verify -> `done`/`tested`/`verified`) without spawning parallel agents unless explicitly asked.
3. Verify checkpoints: Confirm failing tests, green code, and strict lint gates between every slice continuously.
4. Vertical TDD loop: Implement each slice with [tdd](../tdd/SKILL.md) (red test at public seam, minimal green code, refactor + sibling sweep) and compress noisy test logs with `adt compress`.
5. Architecture and UI check: Keep interfaces deep (`architecture`), evaluate full GUI rewrites when cleaner, and run [ui-redesign](../ui-redesign/SKILL.md) on every UI screen.
6. Static and security verification: Run `aitools lint . --level strict`, `aitools secrets --diff`, and `aitools deps`.
7. Code review, CI watch, and plan cleanup: Run [code-review](../code-review/SKILL.md) on `git diff main...HEAD`, resolve every blocker, run [definition-of-done](../definition-of-done/SKILL.md), watch GitHub CI/Actions/Releases after push, and run `adt plan finish` to delete the temporary plan.
