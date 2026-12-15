---
name: ask-aitools
description: Workflow router and skill recommender for choosing the right ai-dev-tools workflow and phase transition.
---

# Ask ai-dev-tools

Recommend the right sequence of skills, `aitools` CLI commands, and context-window transitions for what the user wants to accomplish next.

Read [PHASE-BOUNDARIES.md](PHASE-BOUNDARIES.md) when helping the user decide between continuing, `/clear`, `/handoff`, spawning a subagent, or `/compact`.

## Routing workflow

1. Briefly survey relevant symbols/files (`adt repo-map`, `adt slice`, or `adt ctx search`) or git state (`adt compress --run -- git status`) without dumping whole files.
2. Pick the shortest concrete path through the catalog below (delegate multi-file surveys to `research` with compact return contracts).
3. Recommend the single next command/skill and state in one or two sentences why it fits this workflow step.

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
| Open-ended "audit", "improve", "harden" or "is this done" request | `repo-triage` | Fix only what the verdict lists, then `/definition-of-done` |
| Large coupled module or shrinking change velocity | `/improve-codebase-architecture` | `codebase-design` + `grill-user` |
| New repository onboarding | `/setup-ai-dev-tools` | `aitools doctor` |
| Switching harnesses or mid-phase fork | `/handoff` | Fresh session or `/clear` |
| Dense or confusing technical explanation | `/wait-what` | Continue |
| Drafting a copy-paste prompt for another AI | `/prompt` | Paste into fresh session |
| Research, ideation, or broad blanket fixes | `/deep-dive` | Design doc (`adt deep-dive`), then `/implement` |
| Resuming after quota or context cutoff | `/continue` | Inspect files (`adt continue`) and finish plan |

## Specialist model-invoked capabilities

| Area | Skills, CLI commands, and MCP tools |
| :--- | :--- |
| Domain and design | `domain-modeling`, `codebase-design`, `deep-dive` (`adt deep-dive`), `implicit-requirements`, `ui-ux-pro-max` (`adt design` / `lookup_ui_ux_design`), `impeccable`, `react-astryx`, `rust-anything` |
| Visuals and extraction | `diagram-design` (`adt diagram` / `generate_diagram`), `sculta-3d` (`adt 3d sculta` / `generate_3d_model`), `cad-as-code`, `threejs-3d` (`adt 3d html-viewer`), `scrapling` (`adt scrape` / `extract_web_content`), `doc-to-markdown` (`aimd` / `convert_to_markdown`) |
| Verification and UI | `exhaustive-testing`, `smart-test` (`adt test`), `ux-audit` (`adt ui audit` / `ui_lint`), `code-review`, `executing-plans`, `continue` (`adt continue` / `continue_work`) |
| Security and hygiene | `security-audit`, `lint-and-fix` (`adt lint` / `adt fix`), `humanizer` (`adt humanize` / `humanize_text`), `codebase-health` (`aiprune`, `aiboost`, `aivars`, `aispell`), `codebase-context` (`airepo`, `aitree`, `aicontext`), `caveman` (`adt compress --caveman`), `clean-encoding`, `dependency-guard` (`aideps`), `secret-sanitizer` (`aisec`), `ponytail`, `workspace-checkpoint` (`adt checkpoint`), `session-wrap-up` (`adt memory` / `manage_memory`) |
| Agent authoring | `writing-for-agents`, `research` |

## Disambiguating overlapping skills

- `lint-and-fix` vs `code-review`: use `lint-and-fix` (`adt lint` / `adt fix`) for mechanical 115-rule AST/UI compliance; use `code-review` for dual-axis semantic review of spec fidelity and architectural smells across a branch diff.
- `ui-ux-pro-max` vs `impeccable` vs `ux-audit` vs `react-astryx`: pick `react-astryx` when scaffolding React 19 Astryx apps, `ui-ux-pro-max` for tokens/palettes/font pairings, `impeccable` for visual hierarchy critique, and `ux-audit` for interactive accessibility/contrast/responsive verification.
- `diagram-design` vs `sculta-3d` vs `cad-as-code` vs `threejs-3d`: pick `diagram-design` for 2D flow/architecture SVGs; pick `sculta-3d` for fast polyhedral `.stl`/`.obj`/`.step`/`.3mf`/`.glb` models and previews; pick `cad-as-code` for exact NURBS `build123d` `.step`/`.dxf` CAD or `trimesh` repair; pick `threejs-3d` for interactive `three@0.186` WebGL/WebGPU `.html` scenes and viewers.
- `security-audit` vs `secret-sanitizer` vs `dependency-guard`: use `security-audit` for static injection/deserialization/path-traversal review; use `secret-sanitizer` for leaked credentials and `dependency-guard` for undeclared or hallucinated packages.
