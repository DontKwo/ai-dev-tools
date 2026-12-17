---
name: writing-for-agents
description: Author concise, scannable, human-sounding AGENTS.md instructions, SKILL.md workflows, and docs purged of AI writing tells.
---

# Writing for Coding Agents & Humans

Keep documentation, instructions, and skill definitions direct, scannable, and completely free of AI structural tells.

Read [SKILL-MECHANICS.md](SKILL-MECHANICS.md) when designing skill YAML frontmatter, invocation modes (`disable-model-invocation`), or folder layouts.

## Core Authoring & Anti-Slop Principles

- Pointers over copies: Point to canonical docs (`docs/DEV_MANUAL.md`) instead of repeating long prose inside `AGENTS.md` (`<= 120` lines).
- Plain direct grammar: Start bullets with concrete imperatives (`Run`, `Check`, `Avoid`), remove em dashes completely, avoid `"not just X, but Y"` parallelisms, avoid `"serves as"` copulatives, and ban hype adjectives.
- Vary sentence and bullet rhythm: Replace long runs of `- **Label**: ...` bullets, forced triads, and staged openers with plain lists or tables.
- Technical clarity: Prefer concrete domain terms and short active sentences over unexplained jargon.
- Style linter check: Run `aitools lint . --level strict` (`aihumanize` / `humanize_text` for prose sweeps) and confirm `None. Lint clean.`.
