---
name: prompt
description: Draft a copy-paste-ready prompt for another AI instance with starting/target states and Memory Block without executing edits.
disable-model-invocation: true
---

# Prompt: Copy-Paste Prompt Architect

Draft a single, self-contained, copy-paste-ready prompt for another AI instance, along with vendor-agnostic model tier and reasoning effort guidance.

## Hard Boundary

Never edit files, run state-changing commands, or execute the target task when authoring a prompt. Inspect only minimal repo files (`adt repo-map`, `adt slice`, `git status`) to ground exact file paths, entrypoints, and constraints.

## Drafting Rules

1. Output one copy-paste-ready prompt inside a fenced Markdown block (` ```md `) with zero preamble before it.
2. Pack work into the fewest possible prompts (default: one end-to-end prompt; split only across irreversible human checkpoints).
3. Omit rules already enforced by `AGENTS.md`, user global rules, or `ai_linter.py`.
4. Include an explicit Starting State -> Target State contract, unlocked/locked file boundaries, a compact Memory Block of settled stack/design choices (`prompt-master` patterns), and verifiable acceptance gates.
5. Honor `memory/preferences.md` (short requests, proactive bug/UI/edge-case auditing, exhaustive multi-input testing).

## Output Format

1. The fenced copy-paste prompt.
2. A compact **Execution Settings** block directly below (`Model Tier`, `Reasoning Effort`, `Session & Mode`, and one-line `Rationale`).
