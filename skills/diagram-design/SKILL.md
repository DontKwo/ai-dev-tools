---
name: diagram-design
description: Generate branded, self-contained HTML and SVG diagrams across 5 structured types (flow, sequence, quadrant, timeline, architecture) without Mermaid errors or external dependencies.
---

# Diagram Design: Clean Architecture & Flow Diagrams

Render professional diagrams as single self-contained SVG or HTML files, avoiding Mermaid syntax errors and external runtime dependencies.

## Supported Generator Types

- `flow`: Component pipelines, workflow graphs, and decision flows (`nodes`, `edges`).
- `sequence`: Interaction timelines and message exchanges (`actors`, `messages`).
- `architecture`: Layered system boundaries and service stacks (`layers`).
- `quadrant`: Effort-vs-impact and priority matrices (`quadrants`).
- `timeline`: Phased roadmaps and milestone progressions (`events`).

## Quality Standards

1. Generate standard self-contained HTML (`--html`) or standalone SVG vectors.
2. Define theme colors cleanly with readable light/dark contrast.
3. Keep node labels concise so boxes do not clip text.
4. Use `--list-types` to verify supported schemas before scripting output.

## Automation

- CLI: `adt diagram <flow|sequence|quadrant|timeline|architecture> --title "<title>" [--data <json_or_path>] [--html] [-o out.html]`
- MCP: `generate_diagram` (`{"type": "architecture", "title": "...", "html": true}`)
