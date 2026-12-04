---
name: codebase-context
description: Generate AST symbol maps, directory trees, file slices, context bundles, and token counts when surveying unfamiliar repos.
---

# Codebase Context

Inspect repository structure via targeted maps and slices before loading full files.

## Commands

```bash
adt repo-map [target] --max-lines 300
adt tree [target] --depth 3
adt slice <path> <start_line>-<end_line>
adt context [files...] --diff --symbols --output <file>
adt tokens [target]
adt compress --run -- pytest -q
adt ctx search "query terms" .
adt graph <file_or_directory>
```

## Best Practice

Always locate symbols with `adt repo-map` / `adt search` / `adt ctx search` and read exact line ranges with `adt slice` instead of dumping entire files.

