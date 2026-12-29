---
name: ask-aitools
description: Automatic skill, CLI, and MCP router that selects the minimal matching workflow without prompting the human.
---

# Automatic Skill & Tool Router

Evaluate every task against the catalog below before writing code, invoking matching skills, CLI tools (`adt`), or MCP tools automatically without waiting for the human to name them.

Read [PHASE-BOUNDARIES.md](PHASE-BOUNDARIES.md) when deciding between continuing, `/clear`, `session-wrap-up`, subagents, or `/compact`.

## Routing Workflow

1. Survey symbols and git state silently (`adt repo-map`, `adt slice`, `adt ctx search`, `adt compress`).
2. Match the active intent to the smallest distinct skill, CLI command, or MCP tool below and read/invoke it immediately.
3. Combine multi-stage tasks across `grill-user -> deep-dive -> implement (tdd) -> lint-and-fix -> code-review -> definition-of-done -> session-wrap-up`.

## Automatic On-Ramps

| Intent | Invoke automatically | CLI / MCP tools |
| :--- | :--- | :--- |
| UI creation, GUI rewrite, styling, or audit | `ui-redesign` | `adt design` / `lookup_ui_ux_design`, `adt ui audit` / `ui_lint` |
| Unresolved scope or architecture choices | `grill-user` | `aigrill` / `grill_user` |
| Multi-step tasks, design docs, and sequential execution | `deep-dive`, `implement` | `adt plan` (`aiplan`) / `manage_plan` |
| Open-ended investigation or cross-cutting plan | `deep-dive` | `adt deep-dive` / `run_deep_dive_survey` |
| Open-ended audit / "what is wrong / is it done" | `repo-triage` | `adt repo-triage` / `repo_triage_run_gates` |
| Bug reproduction or unexpected failure | `diagnosing-bugs` | `aitest` / `smart_test_runner` |
| Feature implementation or cutoff resume | `implement`, `continue`, `tdd` | `adt checkpoint`, `adt continue` / `continue_work` |
| Linting, dead code, encoding, or prose cleanup | `lint-and-fix` | `ailint` / `run_linter`, `aifix`, `aiprune`, `aihumanize`, `aiclean` |
| Performance, startup latency, bundle size, CI | `lint-and-fix`, `rust-anything`, `definition-of-done` | `ailint`, `adt screenshots`, `aibench` |
| Secrets, unsafe code, or dependencies | `security-audit` | `aisec` / `scan_secrets`, `aideps` / `scan_hallucinated_dependencies` |
| Module seams, coupling, glossary, or ADRs | `architecture`, `ponytail` | `aigraph` / `analyze_blast_radius` |
| File-based agent workspace for repeated, checked handoffs | `icm-architect` | `adt repo-map` for existing workspaces |
| Diagrams, 3D CAD, Three.js, scraping, docs | `diagram-design`, `sculta-3d`, `cad-as-code`, `threejs-3d`, `scrapling`, `doc-to-markdown` | `aidiagram`, `ai3d`, `aiscrape`, `aimd` |
| Reverse engineering binaries, APKs, or ASAR bundles | `reverse-engineering` | `adt re` |
| Triage external issues or PRs | `triage` | `gh` CLI |
| Writing instructions, skills, or prompts | `writing-for-agents`, `prompt` | `ailint` |
| End-of-session retrospective or handoff | `session-wrap-up`, `definition-of-done` | `aimemory` / `manage_memory` |
