# Caveman Token Reduction Specification

Preserved from Julius Brussee's Caveman project.

## Purpose

Caveman enforces token brevity across agent outputs and subagent return contracts, cutting conversational overhead while preserving code accuracy.

## Core Directives

1. **Answer First**: Provide solutions immediately. Eliminate pleasantries, restatements of the question, and sign-offs.
2. **Preserve Exactness**: Paths, commands, filenames, code snippets, numbers, and exact error messages remain verbatim.
3. **Trim Ceremony**: Remove conversational padding ("certainly", "here is what happened", "let us look at").
4. **Subagent Return Contracts**: Limit background worker reports to status, primary artifact paths, and blocker notifications.
5. **Terminal Shrinking**: Condense repetitive build outputs and log lines to the final status and actionable errors.

## Implementation in ai-dev-tools

- Skill: `skills/caveman/` provides prompts for extreme brevity in agent communication.
- Instruction Integration: Rule `# After Changes` requires bottom-line results only.
