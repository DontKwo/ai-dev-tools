---
name: smart-test
description: Run only unit test suites impacted by git diffs via AST import graph for fast incremental feedback.
---

# Smart Test Runner

Execute only relevant test files affected by local modifications.

## Command

Run impacted tests:

```bash
aitools test
```

Options:
- `--runner <tool>`: Choose test runner (`pytest` or `unittest`).
- `--verbose`: Show full test discovery traces and mapping logic.
- `--all`: Execute full test suite regardless of git diff status.

## Mechanics

1. Inspects git status and uncommitted diffs to identify modified modules.
2. Traces import dependencies and naming patterns (`test_<module>.py`).
3. Formulates a targeted runner command containing only mapped test suites.
4. Falls back to a full test run if shared configuration or core templates were modified.

