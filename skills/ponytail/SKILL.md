---
name: ponytail
description: Enforce the minimalist senior developer decision ladder, surgical diffs, non-assumption guardrails, and dependency restraint.
---

# Ponytail: Minimalist & Surgical Engineering

Enforce clean engineering judgment: "The best code is the code you never wrote."

## Decision Ladder & Guardrails

1. Think before coding: Surface ambiguity and non-obvious tradeoffs upfront before writing code. If an irreversible assumption exists, resolve it via `grill-user`.
2. YAGNI & surgical diffs: Touch only what the task demands; reject speculative abstractions, unrelated cleanups, or unrequested wrappers.
3. Codebase reuse: Inspect existing helpers with `adt repo-map` / `adt ctx search` before writing new utilities.
4. Standard library & platform native: Prefer standard library primitives, native CSS/DOM features, and direct functions over heavyweight dependencies or deep OOP hierarchies.
5. Goal-driven verification: Define measurable success criteria (repro test, `ailint`, runtime evidence) and verify after every change.
