# Claude-Mem Architecture Specification

Preserved from Alex Newman's Claude-Mem project.

## Purpose

Claude-Mem outlines an architecture for agentic memory persistence across independent developer sessions.

## Two-Tier Memory Model

1. **High-Level Index**: Loaded at the start of a session containing active project constraints, preferences, and locked architectural choices.
2. **Deep Episodic Retrieval**: Queried on-demand when specific historical context or past debugging solutions are required.

## Offline Architecture in ai-dev-tools

- Rather than requiring a background Node daemon or commercial cloud subscription, `ai-dev-tools` applies this two-tier memory model through:
  - File-based durable memory: `memory/preferences.md`, `memory/user-profile.md`, and `memory/projects/<repo>.md`.
  - Context search: `scripts/context_mode.py` and `scripts/fast_search.py` using SQLite FTS5.
  - Retrospective consolidation: The `session-wrap-up` skill updates memory as a separate git commit.
