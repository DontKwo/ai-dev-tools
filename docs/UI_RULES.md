# UI Quality Rules Reference

Multi-framework UI quality rules extending ai_linter.py across web, desktop, mobile, native C++/Rust, and terminal frameworks.
Covers static source analysis, runtime interaction evidence, and layout verification.

## Baseline Status (Phase 0)

- Unit test suite: 403 tests passing (0 failures, 0 errors).
- Strict linter baseline: clean on existing repository diff.
- Rule numbering: rules 1 through 45 preserved; UI rules assign codes 46 through 79.

## Deviations from Original Spec

1. Python 3.11+ / standard library tomllib used for parsing .uilint.toml when available; fallback parser provided for environments without tomllib.
2. Rule 47 in diff mode emits a project-level notice when UI source files are modified but ui_evidence.json is absent, rather than flooding diff output.
3. Tree-sitter is optional; regex and AST tokenizers provide complete coverage when native grammar wheels are not installed.
4. Auto-fixers are omitted for UI rules per specification instruction.

## Architecture

The UI validation pipeline operates across three tiers:

1. Static Layer: Toolkit adapters inspect source code and markup to extract declared controls, screens, tooltips, and layout hazards into ui_manifest.json. Read-only elements (`readOnly`, `aria-readonly="true"`, `type="hidden"`) are excluded from interactive control extraction.
2. Runtime Layer: Framework-specific drivers execute real user inputs, record interaction traces with trusted flags, and output ui_evidence.json.
3. Join Layer: The AI linter compares manifest expectations against runtime evidence, enforcing coverage, combination depth, and layout integrity.

## Runtime Evidence Contract (`ui_evidence.json`)

| Field | Scope | Requirement |
| :--- | :--- | :--- |
| `control_id` | Interaction | Exact static `data-testid` or prefix matching `.dyn_<line>` from `adt ui manifest` |
| `input_kind` | Interaction | `"mouse"` or `"keyboard"` |
| `trusted` | Interaction | `true` (synthesized via real Playwright/driver input, never `dispatchEvent`/`force: true`) |
| `control_state` | Interaction | `"enabled"` or `"disabled"` (both required for controls with `can_disable: true`) |
| `test_node_id` | Interaction | Fully qualified test identifier (`path::test_name`) |
| `sequence_number` | Interaction | Monotonic integer sequence index |
| `screen_state_id` | Interaction | State identifier (`"default"`, `"v2_dom"`, `"disabled"`) |
| `source_hash` | Interaction | 16-char hash from `adt ui manifest` when defined for the control |
| `latency_samples` | Array | `{ "control_id", "latency_ms" }` measured via `requestAnimationFrame` DOM settle delta (`< 100 ms` Rule 71, `< 400 ms` Rule 125) |


## Non-tool craft and spatial hub standards

Interfaces across desktop, web, and mobile must reject spreadsheet-style directories, equal-weight card grids, and empty dark void stages:

| Principle | Requirement |
| :--- | :--- |
| Intent-first home hub | Lead with a focal active or drop hero stage and live preview paired with asymmetric priority shelves, avoiding undifferentiated text tables or uniform tile grids (see [Non-tool GUI reference](NON_TOOL_GUI_PATTERNS.md)). |
| Zero dead viewport voids | Scale primary artifacts (canvases, sheets, 3D scenes, dossiers) to command 60-70% of the stage and fill viewports harmoniously across 1280x800 and 1920x1080. |
| Sculpted tonal depth | Use deliberate surface elevation steps, confident typographic scale contrast, tactile press physics, and one restrained accent reserved for primary actions and active state. |
| Independent visual critique | Review rendered dark and light screenshots across desktop, tablet, and mobile viewports before completion. |

---

## Related Documentation

- [Project Overview](../README.md)
- [Non-tool GUI reference](NON_TOOL_GUI_PATTERNS.md)
- [115 Linter Rules Reference](LINTER_RULES.md)
- [Developer Guide](DEVELOPMENT.md)
- [Security Policy](../SECURITY.md)
