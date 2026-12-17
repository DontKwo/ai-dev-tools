---
name: tdd
description: Vertical red-green-refactor TDD cycles, hostile-input exhaustive UI/model testing, and diff-scoped test selection.
---

# Test-Driven & Exhaustive Development

Build features and bug fixes in thin vertical slices using red-green-refactor cycles plus exhaustive hostile-input and state-sequence testing anchored on public behavior.

Load [tests.md](tests.md) when designing assertions and [mocking.md](mocking.md) before adding any stub, fake, or mock.

## Core Principles

- Vertical slices first: Deliver one end-to-end behavior per cycle (schema -> logic -> caller/UI output) instead of horizontal batching.
- Test public seams: Exercise exported functions, CLI commands, API handlers, or real UI interactions via public input drivers.
- Failure-mode & exhaustive coverage: Generate table-driven, property-based, empty/invalid, boundary, and stateful multi-step interaction cases; discover interactive controls and verify invariants after every step.
- Smart incremental feedback: Run `aitools test` (`smart_test_runner`) to run diff-impacted unit suites rapidly during edits, then run full test suites and UI evidence matrices before finishing.

## Cycle

1. Identify the public seam and expected observable outcome.
2. Red: Write one failing regression or slice test and confirm it fails for the right reason.
3. Green: Implement the minimal clean production code to pass.
4. Refactor & sweep: Remove duplication, check sibling code paths, verify `< 400ms` UI timing and zero skipped assertions, and run `aitools lint --diff --level strict`.
