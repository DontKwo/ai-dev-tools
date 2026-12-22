---
name: lint-and-fix
description: Run the 155-rule polyglot AST, UI motion/anti-slop, performance/bloat, custom config, encoding, and style linter plus auto-fixers.
---

# Lint and Auto-Fix

Run deterministic static analysis, UI craft verification, dead-code/type hygiene, encoding repair, and text purification across code, stylesheets, UI markup, and docs.

## Commands

### 1. Run the 155-rule linter

```bash
aitools lint [target] --level strict
```

Options:
- `--level safe`: Core runtime crashes, syntax, security (Rules 92-95), and hallucinated imports only.
- `--level standard`: Adds anti-AI writing guards, math formatting, and `linter_custom.yaml` checks (Rule 91).
- `--level strict`: Adds typing, dead code, naming, UI motion/UX laws (Rules 116-125), anti-AI-slop UI checks (Rules 126-145), prompt-pattern guards (Rules 146-155), and repo standards.
- `--level full`: Enforces all 155 rules including module graphs and runtime `ui_evidence.json` audits.
- `--diff` / `--full` / `--skip <codes>` / `--only <codes>` / `--no-cache`.

### 2. Multi-framework UI audit (`aiui`)

Inspect manifests, interactive coverage, target sizing, `< 400ms` Doherty timing, and anti-slop rules across web, desktop, and Android:

```bash
aitools ui manifest [target]
aitools ui evidence [target]
aitools ui audit [target]
```

### 3. Auto-fix, hygiene, encoding, and writing cleanup

- Run deterministic fixes: `aitools fix [target]` (`--dry-run`, `--fix-emojis`).
- Repair mojibake / UTF-8 corruption: `aiclean <target>` (MCP: `clean_mojibake`).
- Prune dead code, boost types, audit variable names, check spelling: `aiprune`, `aiboost`, `aivars`, `aispell`.
- Strip prose AI tells cleanly: `aihumanize <target>` (MCP: `humanize_text`).

## Verification

1. Inspect the generated `lint_report_<target>.txt` path when errors are reported (`ROOT`, `FILES` `F1 = relpath`, `RULES` `code = desc`, `VIOLATIONS` `F1: code@l1,l2`).
2. Fix every reported violation until the output states `None. Lint clean.`.
3. Re-run automated unit and UI tests after fixes.
