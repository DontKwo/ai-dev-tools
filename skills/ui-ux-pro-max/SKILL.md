---
name: ui-ux-pro-max
description: Guide frontend styling with 194 UI/UX reasoning rules, 80 searchable visual aesthetics, accessible palettes, and font pairings.
---

# UI UX Pro Max

Apply comprehensive interface reasoning rules, aesthetic styles, and accessible token palettes to web and desktop applications.

## Core Capabilities

1. **Aesthetic Styles**:
   - Match interfaces to 80 domain-specific styles (e.g. Developer Tool Dark, Enterprise Clean, Minimal Monochrome, Fintech Precise).
   - Maintain visual consistency across navigation, forms, tables, and settings screens.

2. **Accessible Color Tokens**:
   - Verify WCAG AA 4.5:1 minimum text contrast across all light and dark mode surfaces.
   - Use centralized design tokens for borders, backgrounds, text, and active indicators.

3. **Typography Standards**:
   - Prevent micro-typography below 11px.
   - Pair system sans-serif headers with monospace numbers in data tables.

4. **Data Visualization**:
   - Format charts with clear legend positions, distinct line strokes, and high-contrast tooltip backgrounds.
   - Restrict simultaneous palette colors on graphs to 5 distinct hues.

## Knowledge Lookup Tools

- CLI: `adt design "<query>" [-c styles|colors|typography|ux|impeccable|all] [--json]` (`scripts/ui_ux_search.py`)
- MCP: `lookup_ui_ux_design` (`{"query": "<query>", "category": "all"}`)
