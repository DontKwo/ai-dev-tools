---
name: lint-and-fix
description: Run 115-rule polyglot AST, UI, custom config, and style linter or deterministic auto-fixers across Python/JS/TS/web/native codebases.
---

# Lint and auto-fix

Execute universal static analysis, multi-framework UI quality verification, custom rule scanning, and mechanical repairs on code, stylesheets, UI markup, and documentation.

## Commands

### 1. Run the linter

Run the 115-rule universal AST, multi-framework UI, custom config (Rule 91), and writing style auditor (`ai-linter` / `ai_linter.py`):

```bash
aitools lint [target] --level strict
```

Options:

- `--level safe`: Core runtime crashes, syntax, security (Rules 92-95), and hallucinated-package checks only.
- `--profile safe` / `--profile standard` / `--profile strict`: Preset `.aitools.toml` rule profiles via `adt lint --profile <name>` (`--profile safe` runs `--level standard` with styling skips).
- `--level standard`: Adds anti-AI writing guards, math formatting, and custom `linter_custom.yaml` rules (Rule 91).
- `--level strict`: Adds typing, dead imports/duplication, descriptive naming, stable UI IDs, and cross-framework UI static rules.
- `--level full`: Enforces all 115 rules including module-graph checks and runtime `ui_evidence.json` audits.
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
