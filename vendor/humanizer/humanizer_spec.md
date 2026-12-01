# Humanizer Anti-AI Writing Specification

Preserved from Blader's Humanizer project.

## Purpose

Humanizer identifies and eliminates structural AI writing patterns based on Wikipedia's Signs of AI Writing guidelines.

## Targeted Patterns

1. **Staging**: Sentences signaling significance instead of presenting concrete facts.
2. **Negative Parallelisms**: "Not X, but Y" or "not just X, it is Y" constructions.
3. **Forced Triads**: Grouping adjectives, clauses, or examples into artificial three-part lists.
4. **Em-Dash Overuse**: Inserting pairs of dashes for parenthetical thought instead of using periods or commas.
5. **Inflated Vocabulary**: Words like pivotal, delve, testament, tapestry, robust, boasts, and seamlessly.
6. **Copulative Avoidance**: Phrases like "serves as", "stands as", or "acts as" replacing direct verbs.
7. **Bold Lead Labels**: Prefixing every list item with unnecessary bold words.
8. **Leftover Chat Wrappers**: Opening with "Certainly!" or closing with conversational summaries.

## Implementation in ai-dev-tools

- Skill: `skills/humanizer/` rewrites prose to read naturally without altering facts.
- Linter Integration: Rules 1, 2, 5, and 91 enforce these patterns across codebases and documentation.
