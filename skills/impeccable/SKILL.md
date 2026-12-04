---
name: impeccable
description: Apply the Impeccable design vocabulary and steering verbs to eliminate AI interface slop and elevate UI craft.
---

# Impeccable: Agent Design Steering Vocabulary

Elevate frontend interfaces above generic AI defaults using targeted design verbs and aesthetic rubrics.

## Design Verbs

- `polish`: Fine-tune font sizes, letter spacing, padding increments, and hover transitions.
- `bolder`: Create a clear visual hierarchy with high-contrast accent points and deliberate scale.
- `quieter`: Tone down competing secondary actions, reduce background noise, and eliminate visual clutter.
- `typeset`: Correct font choices, set readable line heights (1.4-1.6 for body copy), and balance heading weights.
- `layout`: Align components strictly to 4px or 8px grid intervals.
- `delight`: Add responsive feedback, hover depth, and keyboard navigation indicators.
- `animate`: Use subtle 150ms-250ms cubic-bezier transitions for state changes.
- `craft-floor`: Maintain WCAG AA 4.5:1 text contrast and minimum 44px clickable target boundaries.

## Anti-AI Slop Checklist

1. Replace cream or beige default backgrounds with deliberate brand palette tokens.
2. Eliminate thin italic serif headlines paired with pill-shaped buttons.
3. Replace generic cards surrounded by faint grey borders with varied spatial grouping.
4. Ensure every interactive button displays clear hover, focus-visible, and active states.

## Knowledge Lookup Tools

- CLI: `adt design "<verb_or_topic>" -c impeccable` (`scripts/ui_ux_search.py`)
- MCP: `lookup_ui_ux_design` (`{"query": "<verb_or_topic>", "category": "impeccable"}`)
