# Frequently Asked Questions (FAQ)

## What are the different lint levels?

The linter (`ai_linter.py`) supports three distinct verification levels:
- **`--level standard`**: Focuses on anti-AI writing guards, core multi-language AST/syntax safety, and basic equation formatting.
- **`--level strict`** *(Default)*: Includes all `standard` checks and adds term decomposition, banner removal, unit annotations, descriptive naming checks (Rule 38), and cross-framework UI layout/hygiene rules.
- **`--level full`**: Includes everything in `strict` and adds strict type hints enforcement, zero-prints policy, dead code removal, and complete cross-framework UI/GUI rules. This level is highly opinionated and typically run only when requested by the user.

*Note: Verification levels are distinct from the scan scope. For example, `--full` scans the whole repository, while `--diff` (the default) scans only git-changed files.*

## How do AST and polyglot rules work?

The linter utilizes Python's `ast` module alongside `scripts/polyglot_rules.py` and multi-framework UI adapters to inspect Python, JavaScript/TypeScript, CSS/SCSS/HTML/Vue/Svelte, C/C++, Rust, Go, Java, Kotlin, Swift, Dart, C#, PHP, Ruby, Lua, SQL, and Shell files. This allows the linter to identify variable declarations, function signatures, bare catch blocks, unchained errors, circular imports, and UI hazards across ecosystems.

## How do I suppress a rule?

We use a strict suppression policy. You should only suppress a check if the code is genuinely correct as-is and cannot be refactored to comply with the rules.

To suppress checks:
- **Inline suppression**: End a line with `# noqa`, `// noqa`, `/* noqa */`, `<!-- noqa -->`, or `-- noqa` to suppress all checks on that line, or specify codes like `# noqa: 11, 25` or `// noqa: 11, 25`.
- **Multi-line comments exemption**: Place `# long-comment-ok` (or `// long-comment-ok` / `/* long-comment-ok */`) on or directly above a multi-line comment block to exempt it from the 2-line comment limit (Rule 17).

You can audit all suppressions in your codebase by running the linter with the `--noqa` flag.


---

## Related Documentation

- [Project Overview](../README.md)
- [User Guide](USER_GUIDE.md)
- [Desktop Installation Guide](INSTALLATION.md)
- [115 Linter Rules Reference](LINTER_RULES.md)
- [Security Policy](../SECURITY.md)
