---
name: architecture
description: Design deep cohesive modules, audit coupling seams, maintain canonical glossary vocabulary, and author ADRs across refactors.
---

# Architecture & Domain Modeling

Structure repositories around deep modules with simple interfaces, clear change seams, consistent domain vocabulary, and recorded architectural decisions.

## Reference Guides

- Load [DEEPENING.md](DEEPENING.md) before refactoring coupled classes or shallow wrappers.
- Load [DESIGN-IT-TWICE.md](DESIGN-IT-TWICE.md) when comparing multiple interface designs.
- Load [GLOSSARY-FORMAT.md](GLOSSARY-FORMAT.md) and [ADR-FORMAT.md](ADR-FORMAT.md) when updating `GLOSSARY.md` or `docs/adr/`.

## Workflow

1. Survey symbol boundaries and dependency hotspots with `adt repo-map` and `adt graph <target>`.
2. Evaluate module depth: collapse pass-through layers and tiny fragments into deep, well-encapsulated modules hiding implementation details behind clean seams.
3. Align identifiers with `GLOSSARY.md` and mirror `_Avoid:_` terms into `linter_custom.yaml`.
4. Propose non-trivial folder or module reorganizations explicitly to the user before executing moves.
5. Verify architectural changes with unit tests and `adt lint --level strict`.
