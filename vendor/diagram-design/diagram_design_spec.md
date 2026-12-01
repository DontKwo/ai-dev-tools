# Diagram Design Architecture Specification

Preserved from Cathryn Lavery's Diagram Design project.

## Purpose

Diagram Design defines 52 self-contained HTML and SVG diagram structures rendered without external runtime libraries or Mermaid syntax limitations.

## Supported Diagram Categories

- **Systems Architecture**: High-level component topologies, data pipelines, layer stacks, and delta views.
- **Sequence and Flows**: Message sequence diagrams, state machines, flowcharts, swimlanes, and steps.
- **Data Models**: Entity-relationship diagrams, schema graphs, trees, nested containers, and Venn diagrams.
- **Project Roadmaps**: Gantt charts, git branch graphs, waterfall schedules, and timelines.
- **Data Distribution**: Scatter plots, radar charts, heatmaps, bar charts, and unit grids.

## Output Principles

1. Each diagram generates as a single self-contained HTML file embedding clean SVG geometry.
2. Styling relies strictly on clean CSS custom properties with light and dark theme support.
3. Node labels and edge connectors avoid clipping artifacts through explicit bounding boxes.
4. Visual design avoids harsh dropshadows, excessive gradients, or distorted connector elbows.

## Implementation in ai-dev-tools

- Skill: `skills/diagram-design/` provides blueprints and token guidelines for agent diagram generation.
