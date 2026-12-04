---
name: humanizer
description: Purify AI writing and documentation by stripping structural tells, negative parallelisms, staged openers, forced triads, em dashes, and fluff adjectives.
---

# Humanizer: Anti-AI Writing Purifier

Rewrite AI-generated prose so it sounds like a human practitioner wrote it, while preserving all underlying technical facts.

## Structural Tells to Eliminate

1. **Staged Openers**:
   - Strip sentences that announce importance instead of stating facts.
   - Bad: "For modern web architecture, caching remains essential."
   - Good: "The cache reduces database load."

2. **Negative Contrasts**:
   - Avoid counterposing negative assertions against affirmative claims.
   - Bad: "The framework excludes external wrappers while supplying core runners."
   - Good: "The framework supplies core runners."

3. **Forced Triads**:
   - Do not force lists into artificial groups of three adjectives or nouns.
   - State the exact count of items required.

4. **Em-Dash Proliferation**:
   - Remove pairs of em-dashes used for parenthetical commentary.
   - Use clean periods, commas, or separate sentences instead.

5. **Copulative Avoidance**:
   - Do not replace direct verbs with "serves as", "stands as", or "acts as".
   - Use direct verbs: "is", "provides", "runs", "validates".

6. **Fluff Vocabulary**:
   - Remove stock AI adjectives: pivotal, delve, testament, tapestry, robust, boasts, seamlessly, transformative.

7. **Bold Lead Labels**:
   - Avoid bolding the first two words of every bullet point in a list unless defining terms in a dictionary.

## Automation

- CLI: `adt humanize <path> [--fix]` (`scripts/humanizer_tool.py`)
- MCP: `humanize_text` (`{"target": "<path>", "fix": false}`)
