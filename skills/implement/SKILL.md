---
name: implement
description: Execute an approved spec or ticket end-to-end with workspace checkpoints, TDD cycles, strict linting, and code review.
---

# Implement Spec or Ticket

Drive an approved specification, phased plan, or ordered ticket list to merge-ready code cleanly and deterministically.

## Execution Sequence

1. Pre-flight inspection: Read the spec/ticket, target slices (`adt slice`), and `GLOSSARY.md` if present. Compute blast radius (`adt graph <target>`) and save a checkpoint via `adt checkpoint save "pre-implement"` (or `manage_checkpoints`) before multi-file edits.
2. Slice into tracer bullets: Break large changes into minimal vertical, independently verifiable slices with explicit `Blocked by` dependencies.
3. Verify checkpoints: Confirm failing tests, green code, and strict lint gates between every slice continuously.
4. Vertical TDD loop: Implement each slice with [tdd](../tdd/SKILL.md) (red test at public seam, minimal green code, refactor + sibling sweep) and compress noisy test logs with `adt compress`.
5. Architecture and UI check: Keep interfaces deep (`architecture`), evaluate full GUI rewrites when cleaner, and run [ui-redesign](../ui-redesign/SKILL.md) on every UI screen.
6. Static and security verification: Run `aitools lint . --level strict`, `aitools secrets --diff`, and `aitools deps`.
7. Code review and delivery: Run [code-review](../code-review/SKILL.md) on `git diff main...HEAD`, resolve every blocker, then run [definition-of-done](../definition-of-done/SKILL.md).
