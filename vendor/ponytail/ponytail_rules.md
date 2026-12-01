# Ponytail: Minimalist Senior Developer Decision Ladder

Preserved from Dietrich Gebert's Ponytail project.

## Philosophy

"The best code is the code you never wrote." Before writing code, AI agents must evaluate solutions against a strict minimalist hierarchy:

1. **YAGNI (You Aren't Gonna Need It)**: Question requirement necessity before writing code.
2. **Reuse**: Identify existing functions, classes, or modules already present in the codebase.
3. **Standard Library**: Solve problems with language runtime built-ins before adding third-party packages.
4. **Platform Native**: Leverage native platform capabilities (e.g. CSS grid, HTML dialogs, OS primitives) over userland libraries.
5. **Direct Expression**: Write clear, un-nested functions without premature abstractions, factory patterns, or proxy wrappers.
6. **Minimal Code**: Author only the exact lines necessary for current behavior.

## Core Evaluation Pillars

- **ponytail-audit**: Scan dependencies, dead wrappers, and boilerplate abstractions to propose deletions.
- **ponytail-debt**: Measure complexity cost and ongoing maintenance overhead of proposed additions.
- **ponytail-gain**: Require measurable user or architectural value before approving new abstractions.
- **ponytail-review**: Reject AI bloat, defensive duplicate validations, and speculative generalization.
