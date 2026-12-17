# Coding Standards
- Keep changes minimal, readable, and strictly scoped; avoid speculative abstractions and dead code.
- Add explicit parameter and return type annotations on functions; keep comments short (<= 2 lines).

# Testing & Verification
- Add automated tests covering failure modes and edge cases; never weaken or remove existing tests.
- Run `{{LINTER_COMMAND}}` after every change until output is `None. Lint clean.`.

# Repo Triage
- For open-ended audit, improve, harden, clean-up, fix-everything, "is this done" or "another pass" requests, invoke `repo-triage` BEFORE changing anything: run `adt repo-triage gates`, read `.triage/ledger.json`, record evidence-backed findings, then state one verdict (CONTINUE, TARGETED, DIMINISHING, DONE).
- DONE and CONTINUE both need evidence. Never re-report ledger findings as new; unrelated findings go in the ledger, not into fixes.
- Scoped tasks ("fix this test", "add flag X") skip triage.
