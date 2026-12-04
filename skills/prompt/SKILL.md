---
name: prompt
description: Draft a copy-paste-ready prompt for another AI instance without executing or editing anything, plus model tier and effort recommendations.
disable-model-invocation: true
---

# Prompt: Copy-Paste Prompt Architect

Draft a single, self-contained, copy-paste-ready prompt for another AI instance, along with vendor-agnostic model tier and reasoning effort guidance.

## Hard Boundary

This skill is strictly read-only. Never edit files, write files, run state-changing commands, or execute the task being requested. Inspect only minimal repo files (`adt repo-map`, `adt slice`, `git status`) when needed to ground exact file paths, entrypoints, or constraints.

## Drafting Rules

1. Output one copy-paste-ready prompt inside a fenced Markdown block (` ```md `) with zero preamble before it.
2. Pack all work into the fewest possible prompts (default: a single end-to-end prompt; split only if an irreversible human decision sits in the middle).
3. Omit rules already enforced by `AGENTS.md`, user global rules, or `ai_linter.py` (style, brevity, typing, generic TDD/UI checklists, `uv run`, git amend/CI polling).
4. Ground the prompt in concrete repository facts: exact goals, subsystem paths, invariants/parity constraints, and measurable verification gates.
5. Respect the user's preferences from `memory/preferences.md` when present (short requests, proactive bug/UI/UX/edge-case auditing, exhaustive multi-input testing).

## Output Format

1. The fenced copy-paste prompt.
2. Immediately below, a compact **Execution Settings** block:
   - Model Tier: `Low` (trivial/single-file), `Medium` (scoped feature/fix), or `High` (cross-cutting architecture, deep audits, subtle security/concurrency). Never name specific vendor model versions.
   - Reasoning Effort: `Low`, `Medium`, `High`, or `Max`.
   - Session & Mode: `Fresh session` or `Current session`, plus `Direct execute` or `Plan + Execute` (and optional slash command such as `/plan`, `/grill-me`, `/boost`, or `/goal` if warranted).
   - Rationale: One short sentence explaining the tier and effort choice.
