# User Guide

This guide covers daily terminal workflows for developers using `ai-dev-tools`.

## Human vs Agent Responsibilities

- **For AI Agents**: Skills (`skills/`) and MCP server tools (`mcp/`) run autonomously. The AI assistant loads skills and calls MCP tools automatically during planning, coding, and debugging. You do not need to invoke them manually.
- **For Developers**: The CLI shortcuts below give you direct control in your terminal to lint, auto-fix, and test changes before committing.

## Everyday Developer Commands

You can use either the unified `adt` CLI dispatcher or individual utility shortcuts.

### 1. Unified CLI (`adt`)

The `adt` command provides a single entry point for all developer commands:
```bash
adt lint                  # Run linter on git diff
adt lint --profile safe   # Run linter with safe profile
adt fix                   # Apply safe auto-fixes
adt test                  # Run tests impacted by changes
adt doctor                # Run diagnostic environment audit
adt init                  # Run interactive configuration wizard
```

### 2. Lint Changes (`ailint` / `adt lint`)
Run the 115-rule AST, UI, repo standards, and style linter. By default, it checks only files modified in git:
```bash
adt lint
```
To run with a specific rule profile:
```bash
adt lint --profile safe       # Essential bug, hallucination, and security checks
adt lint --profile standard   # AST safety and dependencies with relaxed prose checks
adt lint --profile strict     # Full 115-rule enforcement (default)
```
To run a full audit across the entire repository:
```bash
adt lint . --full --level strict
```

### 3. Auto-Fix Common Issues (`aifix` / `adt fix`)
Apply deterministic, safe fixes (such as `== None` to `is None`, curly quote normalization, and emoji removal):
```bash
adt fix
```
Or run directly:
```bash
uv run --no-project python scripts/lint_fixer.py .
```

### 4. Smart Test Runner (`aitest` / `adt test`)
Detect modified files from git diffs and run only the unit test suites impacted by those changes:
```bash
adt test
```
Or run directly:
```bash
uv run --no-project python scripts/smart_test_runner.py
```

### 5. Health Check (`aidoctor` / `adt doctor`)
Check that your tools, environment paths, and instruction files are valid:
```bash
adt doctor
```

## Configuring Profiles and Overrides

Configure profiles and rule toggles in `.aitools.toml`:
```toml
[linter]
profile = "strict"    # Presets: "strict" (default), "standard", "safe"
diff_only = true
disable = [1, 5, 38]  # Disable specific rule codes
enable = []           # Enable specific rule codes

# Define custom named profiles
[linter.profiles.team]
level = "standard"
skip = [1, 5, 38]
```

## Automated CI/CD & Pre-Commit Hooks

### Pre-Commit Hooks
Run automated linter and secret checks before commit via `.pre-commit-config.yaml`:
```yaml
repos:
  - repo: https://github.com/DontKwo/ai-dev-tools
    rev: v0.4.0
    hooks:
      - id: adt-lint
      - id: adt-secrets
```

### GitHub Actions
Verify pull requests and commits using the composite action:
```yaml
# .github/workflows/ai-guardrails.yml
name: AI Guardrails
on: [push, pull_request]

jobs:
  verify:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: DontKwo/ai-dev-tools@main
        with:
          profile: strict
```

## Additional Codebase Utilities

When you need specific diagnostics from the command line:

- `aiprune` (Dead Code Pruner): Identify and clean unused imports and unreferenced functions.
- `aiboost` (Type Booster): Infer parameter and return type hints based on default values and call sites.
- `aideps` (Dependency Guard): Scan for undeclared external imports or hallucinated package names.
- `scripts/clean_encoding.py` (Encoding Cleaner): Repair mojibake and double-encoded UTF-8 sequences.
- `airepo`, `aitree`, `aislice`, `aicompress`, `aictx`, `aigraph`: Generate compact AST symbol trees, directory hierarchies, file slices, compressed CLI/test logs, FTS5 search snippets, and blast-radius impact maps.
- `adt gui` (Setup Assistant GUI): Configure workspaces, discover and edit AI instruction files with live Markdown preview, diff templates and linter rules against defaults, and read plain-English summaries of how your AIs work.
- `aiplan` / `adt plan`: Create temporary sequential plans outside repositories (`adt plan init`), query steps incrementally (`adt plan --next --context --above 2 --below 3`), mark status (`in-progress`, `done`, `tested`, `verified`), and delete finished plans (`adt plan finish`).
- `aiinspect` / `adt inspect`: Discover instruction files by assistant type (`claude`, `antigravity`, `cursor`), diff custom configs against shipped defaults, and display plain-English summaries.

## Power User Reference

- [Developer Manual](DEV_MANUAL.md): Full CLI flags and programmatic APIs for every script.
- [Rule Files Reference](RULE_FILES.md): Supported assistants, root vs global rule files, and synchronization.
- [Agent Skills Guide](SKILLS_GUIDE.md): Autonomous agent skills catalog and execution model.
- [115 Linter Rules Reference](LINTER_RULES.md): Specifications for all 115 linter rules.
- [Setup Guide](SETUP_GUIDE.md): Installation details across operating systems.
- [Frequently Asked Questions](FAQ.md): Common questions, verification levels, and rule suppressions.

## Repo Triage

Use it when you would otherwise ask an agent to "audit" or "improve" a repo. It ends with one verdict instead of another list.

```text
adt repo-triage gates --record --round 1     run tests, linter, type check, secret scan, dependency scan, build
adt repo-triage record ...                   log one finding with evidence (agents do this for you)
adt repo-triage status                       open findings by severity, new findings per round
adt repo-triage estimate                     overlap between two passes and estimated hidden defects
adt repo-triage verdict-template             CONTINUE, TARGETED, DIMINISHING or DONE, with the evidence
```

Agents with the `repo-triage` skill or the MCP tools `repo_triage_run_gates`, `repo_triage_record` and `repo_triage_verdict` run these steps themselves.

Files: `.triage/ledger.json` is the audit memory. Commit it so the next session, machine or cloud agent does not report the same findings again. `.triage/gates.json` (optional) overrides gate commands. `.triage/tmp/` is scratch space and is ignored by the `.gitignore` the tool writes inside `.triage/`.

The hidden-defect number is a Lincoln-Petersen estimate. Passes run by language models are not independent samples, so read it as a lower bound. With zero overlap or fewer than 3 findings in a pass the tool reports "not meaningful".

---

## Related Documentation

- [Project Overview](../README.md)
- [Desktop Installation Guide](INSTALLATION.md)
- [Everyday Quickstart](user/quickstart.md)
- [Frequently Asked Questions](FAQ.md)
- [Developer Guide](DEVELOPMENT.md)
- [Security Policy](../SECURITY.md)
