# UI UX Pro Max Reasoning Specification

Preserved from NextLevelBuilder's UI UX Pro Max repository.

## Purpose

UI UX Pro Max delivers structured reasoning rules, 80 searchable visual aesthetics, and token mappings for agentic front-end generation.

## Core Capabilities

- **Style System**: 80 domain-specific visual styles across enterprise, developer tools, fintech, consumer, and creative apps.
- **Palette Engine**: Verified color scales ensuring 4.5:1 WCAG AA compliance across light and dark modes.
- **Typography Pairings**: Curated system and Google font combinations paired by domain archetype.
- **Data Visualization**: Chart guidelines specifying color assignments, grid opacity, and tooltip hierarchy.
- **Motion Standards**: Defined cubic-bezier easing curves for micro-interactions (150ms-250ms) and modal sheets (300ms-400ms).

## Implementation in ai-dev-tools

- Skill: `skills/ui-ux-pro-max/` allows agents to lookup styles, palettes, and components.
- Linter Integration: Style rules feed into universal UI checks (Rules 51-60).
