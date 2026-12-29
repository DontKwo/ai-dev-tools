# Agent Skills Guide

This document describes the consolidated 30-skill catalog and automatic execution model in `ai-dev-tools`.

## How Skills Work

Agent skills (`skills/`) are modular procedural runbooks for AI coding assistants (Google Antigravity, Claude Code, Cursor, Windsurf, Cline, and OpenAI Codex).

Future agents automatically evaluate the active skill catalog, CLI launchers, and MCP tools on every task and invoke matches directly without waiting for prompts. Redundant single-tool wrapper skills and overlapping planning skills were consolidated into deep, non-overlapping workflows.

## Autonomous & Workflow Skills Catalog (30 Skills)

| Skill | Companion Files | Purpose |
|:---|:---|:---|
| `architecture` | `DEEPENING.md`, `DESIGN-IT-TWICE.md`, `ADR-FORMAT.md`, `GLOSSARY-FORMAT.md` | Deep-module design, coupling hotspots, glossary sync, and ADRs |
| `ask-aitools` | `PHASE-BOUNDARIES.md` | Automatic skill, CLI, and MCP router |
| `cad-as-code` | None | Author exact OpenCASCADE NURBS CAD models via `build123d` and `trimesh` |
| `code-review` | None | Run parallel standards and spec-fidelity review on branch diffs |
| `continue` | None | Re-check live files (`adt continue`) and finish remaining plan steps |
| `deep-dive` | None | Survey codebase, infer unstated requirements, freeze specs/tickets, and implement |
| `definition-of-done` | None | Pre-flight gates, UI craft verification, and PR summary package |
| `diagnosing-bugs` | None | Run 6-phase empirical repro, probe, sibling-sweep, and regression test loop |
| `diagram-design` | Reference templates | Generate self-contained HTML and SVG diagrams without external deps |
| `doc-to-markdown` | None | Convert PDF, DOCX, XLSX, PPTX, CSV, HTML, and IPYNB to Markdown |
| `grill-user` | None | Walk decision trees in frontier rounds with repository fact-checks |
| `implement` | None | Execute specs or tickets with checkpoints (`adt checkpoint`), TDD, and lint |
| `lint-and-fix` | None | Run 155-rule AST/UI/anti-slop/perf linter, encoding repair, and auto-fixers |
| `ponytail` | None | Minimalist senior engineering ladder, surgical diffs, and dependency restraint |
| `prompt` | None | Draft copy-paste prompts with start/target state and Memory Block |
| `prototype` | None | Build standalone throwaway HTML simulators and UI spikes before coding |
| `repo-triage` | None | Evidence-backed repo audit ending in one verdict (`CONTINUE`, `TARGETED`, `DIMINISHING`, `DONE`) |
| `research` | None | Fresh-context codebase investigation returning concise cited findings |
| `reverse-engineering` | None | Inspect binaries, ASAR/JS bundles, APKs, and firmware with `adt re` and `morluto/rea` |
| `rust-anything` | None | Incrementally migrate hot or brittle modules to Rust with replay gates |
| `scrapling` | None | Extract structured documentation and tables from HTML/web sources |
| `sculta-3d` | None | Generate and inspect watertight `.stl`, `.obj`, `.step`, `.3mf`, `.glb` 3D assets |
| `security-audit` | None | Static injection, credential leak (`aisec`), and dependency (`aideps`) audits |
| `session-wrap-up` | None | 7-lever environment retro, memory updates, and redacted handoffs |
| `setup-ai-dev-tools` | None | Onboard repositories with `linter_custom.yaml`, configs, and rule sync |
| `tdd` | `tests.md`, `mocking.md` | Vertical red-green-refactor cycles, hostile-input UI tests, and `aitest` |
| `threejs-3d` | `PATTERNS.md` | Standalone Three.js r186 WebGL/WebGPU HTML scenes and model viewers |
| `triage` | `AGENT-BRIEF.md`, `OUT-OF-SCOPE.md` | Classify incoming issues and PRs into labels and behavioral Agent Briefs |
| `ui-redesign` | `data/`, `reference/` | Framework selection, full GUI rewrites, 10 motion/UX laws, 20 anti-slop rules, Web+Android+Desktop |
| `writing-for-agents` | `SKILL-MECHANICS.md` | Concise instruction authoring stripped of AI prose tells |

## Skill Structure

Each skill lives under `skills/<skill-name>/` with `SKILL.md` (valid YAML frontmatter matching its directory) and `agents/openai.yaml`.

## Verification

```bash
uv run --no-project python -m unittest tests/test_behavior_layer.py
```

---

## Related Documentation

- [Project Overview](../README.md)
- [Rule Files Reference](RULE_FILES.md)
- [Developer Guide](DEVELOPMENT.md)
- [155 Linter Rules Reference](LINTER_RULES.md)
- [Security Policy](../SECURITY.md)
