---
name: executing-plans
description: Execute structured multi-step plans with strict verification gates, checkpoint rollbacks, and explicit blocker escalation.
---

# Executing Plans: Rigorous Step-by-Step Delivery

Execute approved development plans with disciplined verification checkpoints, vertical slices, and rollback safety.

## Execution Rules

1. **Sequential Progression**:
   - Work through tasks strictly in plan order. Do not skip steps or batch unrelated changes.
   - Mark current tasks clearly as in-progress.

2. **Automated Verification Gate**:
   - Run unit tests and the mandatory linter after each task slice.
   - Do not move to the next task if current tests or linter checks fail.

3. **Checkpoint Safety**:
   - Create a checkpoint before destructive refactoring or complex interface changes.
   - Roll back immediately if an unrecoverable regression occurs.

4. **Blocker Escalation**:
   - If an unexpected architectural conflict arises, halt execution and report the root cause.
   - Propose 2-3 concrete options before modifying out-of-scope files.

## Automation

- CLI: `adt checkpoint create .` before risky edits; `adt continue . --plan "..."` after cutoffs
- MCP: `manage_checkpoints`, `continue_work`, `run_linter`
