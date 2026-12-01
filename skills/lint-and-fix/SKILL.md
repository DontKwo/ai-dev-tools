---
name: lint-and-fix
description: >-
  Run the 112-rule universal multi-language and multi-framework code quality,
  AST safety, UI quality, custom config rules, and anti-AI writing linter or
  execute deterministic auto-fixers across Python, JS/TS, HTML/CSS, C/C++, Rust,
  Go, Java, Kotlin, Swift, Dart, C#, and more. Use when validating code changes,
  auditing code style, fixing comparison syntax, checking UI stability, or
  verifying linter_custom.yaml rules.
---

# Lint and auto-fix

Execute universal static analysis, multi-framework UI quality verification, custom rule scanning, and mechanical repairs on code, stylesheets, UI markup, and documentation.

## Commands

### 1. Run the linter

Run the 112-rule universal AST, multi-framework UI, custom config (Rule 91), and writing style auditor (`ai-linter` / `ai_linter.py`):

```bash
aitools lint [target] --level strict
```

Options:

- `--level standard`: Enforces anti-AI writing guards, core multi-language safety, math equation formatting, and custom `linter_custom.yaml` rules (Rule 91).
- `--level strict`: Adds term decomposition, banner removal, unit annotations, descriptive naming, stable UI IDs, and cross-framework UI layout/hygiene checks.
- `--level full`: Strict type hints, zero debug prints, dead code checks, and complete cross-framework UI/GUI quality rules (rules 1 to 112).
- `--diff`: Lints only files with git modifications (default in git repositories).
- `--full`: Forces a whole-repository audit.
- `--ui-evidence <path>`: Specifies path to custom `ui_evidence.json` trace.
- `--skip <codes>`: Comma-separated list of rule numbers to skip.
- `--only <codes>`: Run specific rule numbers only.
- `--no-cache`: Re-scan without reusing cached file results.

### 2. Custom repository and personal rules

Initialize or validate `linter_custom.yaml` (gitignored personal or repo-specific `remove`, `replace`, `allowed_vars`, `banned_vars`, `banned_imports` across all languages, and `file_guards` enforced under Rule 91):

```bash
aitools config --init-config
aitools doctor
```

### 3. Multi-framework UI audit (aiui)

Inspect, generate manifests, and audit UI evidence across desktop, mobile, and web frameworks (`web`, `electron`, `tauri`, `pywebview`, `pyqt`, `cpp_gui`, `rust_gui`, `android`, `flutter`, `ios`, `tkinter`, `wxpython`, `kivy`, `textual`, `dotnet`):

```bash
# Initialize test driver template for a framework
aitools ui init --framework web [target]

# Generate static ui_manifest.json
aitools ui manifest [target]

# Summarize runtime ui_evidence.json
aitools ui evidence [target]

# Run combined UI audit
aitools ui audit [target]
```

### 4. Run the auto-fixer

Apply deterministic fixes for safe syntax violations and `linter_custom.yaml` `replace` entries (UI rules require manual fixes):

```bash
aitools fix [target]
```

Options:

- `--dry-run`: Preview suggested replacements without modifying files.
- `--fix-emojis`: Strip emoji characters from code and docstrings.

## Verification

1. Check terminal output for report file paths (`lint_report_<target>.txt`).
2. Fix every reported violation until the terminal outputs `None. Lint clean.`
3. Ensure all unit tests pass after applying auto-fixes.
