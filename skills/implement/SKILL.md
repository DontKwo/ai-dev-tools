---
name: implement
description: Execute an approved spec or ticket end-to-end with checkpoints, TDD cycles, strict linting, and dual-axis review.
---

# Implement spec or ticket

Drive an approved specification or ordered ticket list to merge-ready code cleanly and deterministically.

## Execution sequence

1. **Pre-flight inspection**: Read the spec/ticket, target slices (`adt slice`), and `GLOSSARY.md` if present. Compute blast radius (`adt graph <target>`) and save a checkpoint before multi-file edits:
   ```bash
   aitools checkpoint save "pre-implement"
   ```
2. **Parallelize independent tickets (optional)**: When a spec defines multiple independent tickets with zero `Blocked by` overlap, run parallel worktrees (`git worktree`) or subagents returning only status, changed paths, and test outcomes (`caveman`).
3. **Vertical TDD loop**: Implement each slice using [tdd](../tdd/SKILL.md) (red test at public seam -> minimal green implementation -> refactor + sibling sweep). Run impacted tests via `aitools test` and compress verbose logs via `adt compress`.
4. **Domain and design check**: Keep interfaces deep (see `codebase-design`) and update `GLOSSARY.md` / `docs/adr/` if structural choices lock in.
5. **Static and runtime verification**:
   ```bash
   aitools lint . --level strict
   aitools secrets --diff
   aitools deps
   ```
6. **Code review**: Run [code-review](../code-review/SKILL.md) against `adt diff` / `git diff main...HEAD` and resolve every **Blocker** before finishing.
7. **Hand off to finish**: Recommend running `/definition-of-done` before opening the pull request.
