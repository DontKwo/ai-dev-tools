---
name: session-wrap-up
description: Run a 7-lever environment retrospective, consolidate durable memory updates, or package a clean redacted session handoff.
---

# Session Wrap-Up & Handoff

Turn session friction into permanent tooling guardrails, record durable repository knowledge in `memory/`, or package a concise handoff Markdown file when switching contexts.

## Part 1: Seven-Lever Retrospective

Review surprises, retries, or corrections across seven levers:
1. Navigation: Add entrypoint pointers to `AGENTS.md` or update `GLOSSARY.md`.
2. Automated checks: Add deterministic rules to `linter_custom.yaml` or hooks (`aihook`).
3. Coding standards: Enforce banned symbols or patterns in config so checks stay automated across sessions.
4. Global instructions: Tighten stale or unclear rules in `AGENTS.md` (within 120 lines).
5. Tool economy: Route searches and diffs through `aitools` commands (`airepo`, `aitest`, `aisearch`, `aicompress`).
6. No-op rules: Prune redundant rules via [writing-for-agents](../writing-for-agents/SKILL.md).
7. Information access: Document missing commands or MCP tools cleanly.

## Part 2: Memory Consolidation

Update `memory/{preferences,user-profile,decisions,lessons-learned}.md` or `memory/projects/<repo>.md` using plain `- YYYY-MM-DD: <text>` entries, zero secrets, and zero private paths; commit separately from code changes when applicable.

## Part 3: Clean Handoff (When Switching Sessions)

Write a concise handoff summary in OS temp/scratch storage containing only goal, locked decisions, open questions, current git state, verified test commands, and exact file pointers (`git diff --stat`), stripping all secrets or tokens.
