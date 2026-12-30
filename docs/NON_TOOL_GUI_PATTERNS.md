# Non-tool GUI and UX design reference

This reference distills cross-domain GUI and UX lessons from leading non-tool applications (games, media platforms, editorial publications, consumer finance, and hardware interfaces) into actionable architectural rules for web, desktop, and mobile interfaces.

## Why non-tool benchmarks matter

Utility apps fail aesthetically when they default to spreadsheet-style directories, equal-weight card grids, or stark control boxes around empty dark voids. Top non-tool apps avoid those patterns by treating the interface as a physical stage built around user intent, visual rhythm, and immediate artifact presence.

## Cross-domain benchmarks

| Domain | Reference products | Core architectural lesson |
| :--- | :--- | :--- |
| Consumer media and cinema | Spotify, Apple Music, MUBI, Criterion Channel, Letterboxd | Content owns the canvas, chrome recedes, and home opens with a featured focal stage plus varied editorial shelves. |
| Games and console launchers | Nintendo Switch, SteamOS, PlayStation 5, Hades, Balatro, Monument Valley, Persona 5 | Selecting an item transforms the stage into a live preview with one primary action, and tactile focus makes navigation feel physical. |
| Editorial and publishing | Stripe Press, NYT Games, Readwise Reader, Endel | Hierarchy comes from bold typographic scale contrast, asymmetric module weights, and breathing room without heavy borders. |
| Personal finance, travel, and daily life | Copilot Money, Flighty, Gentler Streak, Things 3, Bear, Crouton, Tiimo | Home answers what to do next in under half a second, and dark themes use sculpted tonal elevation and soft off-white text. |
| Hardware and sound instruments | Teenage Engineering, Nothing OS, Ableton Live, djay | Neutral matte surfaces pair with one high-signal accent color, and real-time visualizers and scaled previews replace empty text boxes. |

## Enforceable craft rules

| Rule | Standard | Requirement |
| :--- | :--- | :--- |
| NT-1 | Intent-first home hub | Open with active intent (a focal resume or drop hero stage, live preview, and curated priority shelves), avoiding multi-column text tables or uniform tile grids. |
| NT-2 | Zero dead viewport voids | Balance visual density across 1280x800 and 1920x1080, scaling previews (images, PDFs, 3D scenes, data trees) to fill their stage cleanly without stranding small artifacts in blank panels. |
| NT-3 | Asymmetric modular rhythm | Vary module footprint by frequency and importance (anchor centerpiece, featured workflow bands, quick-launch dock) to prevent identical repeating boxes. |
| NT-4 | Live first-impression artifacts | Populate workspaces with meaningful interactive preview data or guided visual state on open so users see live output immediately. |
| NT-5 | Sculpted surface elevation | Separate background recess, workspace canvas, and inspector layers through deliberate tonal contrast and subtle depth, reserving grid hairlines for real structure. |
| NT-6 | Typographic scale contrast | Establish clear size and weight jumps between display headings, section labels, readable body prose (45-75ch), and tabular numeric telemetry. |
| NT-7 | Single-accent restraint | Reserve the primary accent color for primary actions, active selections, and focus states so attention lands unambiguously. |
| NT-8 | Artifact-first framing | Dedicate 60-70% of studio space to the primary artifact (document sheet, image canvas, 3D viewport, privacy campaign dossier) with controls in a cohesive inspector. |
| NT-9 | Tactile feedback physics | Deliver crisp press states (`scale(0.98)`), sub-100ms high-frequency transitions, and zero layout shift across interactive triggers. |
| NT-10 | Visual critique loop | Inspect rendered light and dark screenshots at desktop, tablet, and mobile viewports, and gather independent model critique, before declaring any UI complete. |

---

## Related Documentation

- [Project Overview](../README.md)
- [UI Quality Rules](UI_RULES.md)
- [155 Linter Rules Reference](LINTER_RULES.md)
- [Skills Catalog Guide](SKILLS_GUIDE.md)
- [Security Policy](../SECURITY.md)
