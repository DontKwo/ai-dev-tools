---
name: ask-aitools
description: Workflow router and skill recommender for choosing the right ai-dev-tools workflow and phase transition.
---

# Ask ai-dev-tools

Recommend the right sequence of skills, `aitools` CLI commands, and context-window transitions for what the user wants to accomplish next.

Read [PHASE-BOUNDARIES.md](PHASE-BOUNDARIES.md) when helping the user decide between continuing, `/clear`, `/handoff`, spawning a subagent, or `/compact`.

## Routing workflow

1. Read the user's request and inspect any mentioned files or git state briefly if needed.
2. Point to the shortest concrete path through the skill catalog below.
3. Recommend the single next command to invoke and explain in two sentences why it fits this point in the workflow.

## Core delivery flow

```text
grill-user -> prototype -> to-spec -> to-tickets -> implement (drives tdd) -> lint-and-fix -> code-review -> definition-of-done -> session-wrap-up
```

- Start with `grill-user` whenever intent, scope, or architecture has unresolved choices.
- Use `prototype` before `to-spec` when UI flows or logic interactions need hands-on exploration first.
- Run `/to-spec` to freeze settled design choices and test seams.
- Run `/to-tickets` to slice work into vertical tracer-bullet tickets with `Blocked by` edges.
- Run `/implement` to execute tickets via `workspace-checkpoint`, `tdd`, `aitools test`, `aitools lint --level strict`, and `code-review`.
- Run `/definition-of-done` for pre-flight checks, merge danger rating, and PR drafting, then `/session-wrap-up` for environment retro and `memory/` updates.

## On-ramps by situation

| Situation | Recommended entry | Follow-up |
| :--- | :--- | :--- |
| Foggy multi-session epic or unknown constraints | `/wayfinder` | `research` or `prototype`, then `/to-spec` |
| Failing test or unexpected runtime behavior | `diagnosing-bugs` | `tdd` regression test, then `aitools lint` |
| Incoming bug report, PR, or issue backlog | `/triage` | `/implement` (ready-for-agent) or `.out-of-scope/` |
| Large coupled module or shrinking change velocity | `/improve-codebase-architecture` | `codebase-design` + `grill-user` |
| New repository onboarding | `/setup-ai-dev-tools` | `aitools doctor` |
| Switching harnesses or mid-phase fork | `/handoff` | Fresh session or `/clear` |
| Dense or confusing technical explanation | `/wait-what` | Continue |

## Specialist model-invoked capabilities

- **Domain and design**: `domain-modeling` (`GLOSSARY.md` and `docs/adr/`), `codebase-design` (deep modules and seams), `implicit-requirements`, `ui-ux-pro-max` (`adt design` / MCP `lookup_ui_ux_design`), `impeccable` (steering verbs `polish`, `bolder`, `quieter`, `typeset`).
- **Visuals and extraction**: `diagram-design` (`adt diagram` / `aidiagram` / MCP `generate_diagram`), `scrapling` (`adt scrape` / `aiscrape` / MCP `extract_web_content`), `doc-to-markdown` (`aimd` / MCP `convert_to_markdown`).
- **Verification and UI**: `exhaustive-testing`, `smart-test` (`adt test`), `ux-audit` (`adt ui audit` / MCP `ui_lint`), `code-review`, `executing-plans`.
- **Codebase hygiene and context**: `lint-and-fix` (`adt lint` / `adt fix`), `humanizer` (`adt humanize` / MCP `humanize_text`), `codebase-health` (`aiprune`, `aiboost`, `aivars`, `aispell`), `codebase-context` (`airepo`, `aitree`, `aicontext`), `caveman` (`adt compress --caveman`), `clean-encoding`, `dependency-guard` (`aideps`), `secret-sanitizer` (`aisec`), `ponytail` (minimalist decision ladder), `workspace-checkpoint` (`adt checkpoint`), `session-wrap-up` (`adt memory` / MCP `manage_memory`).
- **Agent authoring**: `writing-for-agents`, `research`.
