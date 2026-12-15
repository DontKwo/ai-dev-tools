<p align="center">
  <img src="assets/logo.png" width="96" alt="ai-dev-tools logo">
</p>
<h1 align="center">ai-dev-tools</h1>
<p align="center"><b>Guardrails for AI coding agents: shared rules, strict linter, audits that end.</b></p>

<p align="center">
  <a href="https://github.com/DontKwo/ai-dev-tools/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/DontKwo/ai-dev-tools?style=flat-square"></a>
  <a href="https://github.com/DontKwo/ai-dev-tools/actions/workflows/ci.yml"><img alt="CI" src="https://img.shields.io/github/actions/workflow/status/DontKwo/ai-dev-tools/ci.yml?branch=main&style=flat-square"></a>
  <a href="LICENSE"><img alt="License" src="https://img.shields.io/github/license/DontKwo/ai-dev-tools?style=flat-square"></a>
  <img alt="Platforms" src="https://img.shields.io/badge/platforms-Windows%20%7C%20macOS%20%7C%20Linux-informational?style=flat-square">
</p>

<p align="center">
  <a href="#download"><b>Download</b></a> ·
  <a href="#screenshots">Screenshots</a> ·
  <a href="#quickstart">Quickstart</a> ·
  <a href="#how-it-compares">How it compares</a> ·
  <a href="#documentation">Documentation</a> ·
  <a href="#safety--disclaimers">Safety</a>
</p>

<p align="center">
  <img src="assets/screenshots/hero.png" alt="Terminal: adt lint lists rule violations in an AI-written Python file, one per line" width="900">
</p>

## Why

AI coding agents read different instruction files, drift from rules mid-task, and leave behind untyped functions, swallowed exceptions, dead code, shims, and filler prose. `adt` writes one rule set to every agent you use, enforces it with a deterministic 115-rule linter, exposes 44 MCP tools plus 51 agent skills across 42 launchers, and ends open-ended audits through Repo Triage.

| Area | What `adt` ships |
| :--- | :--- |
| Multi-agent sync | Syncs one rule source and 51 agent skills to 8 tools (Claude Code, Cursor, Codex, Copilot, Cline, Windsurf, Aider, Antigravity) |
| Deterministic lint | 115-rule AST, UI, secret, and prose linter runnable from the CLI or pre-commit hooks |
| Repo Triage | Tracks findings ledger and stopping estimate to return one verdict (`CONTINUE`, `TARGETED`, `DIMINISHING`, `DONE`) |
| Context tools | 44 MCP tools for AST symbol maps, line slicing, diff/test compression, and dependency checks |
| Windows parity | `.cmd` twins for all 42 launchers and cross-platform scripts verified across Windows, macOS, and Linux |

## Download

Requires [uv](https://docs.astral.sh/uv/getting-started/installation/) and Python 3.11+ (`uv` downloads Python automatically when absent).

| Method | Command |
| :--- | :--- |
| uv (recommended) | `uv tool install git+https://github.com/DontKwo/ai-dev-tools` |
| pipx | `pipx install git+https://github.com/DontKwo/ai-dev-tools` |

Check with `adt --help` and update with `uv tool upgrade ai-dev-tools`. Install as an isolated tool (separate from shared environments) so top-level `scripts` and `mcp` modules stay isolated.

## Screenshots

<p align="center">
  <img src="assets/screenshots/01_main.png" alt="adt setup GUI showing detected agent targets and planned rule file actions" width="840">
</p>

## Quickstart

1. Preview planned rule and skill sync without writes: `adt detect --diff`
2. Apply rules for detected agents in your repository: `adt apply --detect`
3. Lint changed or all project files: `adt lint .`
4. Run full environment diagnostics or open-ended triage: `adt doctor` / `adt repo-triage status`

Existing rule files keep `.bak` backups on overwrite and restore cleanly via `adt uninstall`.

## How it compares

| Tool | Multi-agent sync | Deterministic lint + AI-slop rules | Context MCP tools | Audit convergence (`Repo Triage`) |
| :--- | :--- | :--- | :--- | :--- |
| **`ai-dev-tools` (`adt`)** | 8 agents from 1 template | 115 rules across code, UI, prose | 44 tools built in | Ledger + stopping heuristic |
| Raw `ruff` / `eslint` | None | Code syntax/style only | None | None |
| Hand-maintained `.cursorrules` | Manual copy per tool | None | None | None |

Planned next: [Gemini CLI native sync (#5)](https://github.com/DontKwo/ai-dev-tools/issues/5), [Zed and Kiro adapters (#6)](https://github.com/DontKwo/ai-dev-tools/issues/6), [SARIF 2.1.0 lint output (#7)](https://github.com/DontKwo/ai-dev-tools/issues/7), and [PyPI `adt-cli` namespace migration (#14)](https://github.com/DontKwo/ai-dev-tools/issues/14).

Everything I build here is vibe-coded with AI coding agents, and I test that it all works.

## Documentation

### User Documentation
- [User Guide](docs/USER_GUIDE.md) · [Installation](docs/INSTALLATION.md) · [uv Guide](docs/UV_INSTALLATION.md) · [Skills Guide](docs/SKILLS_GUIDE.md) · [Linter Rules](docs/LINTER_RULES.md) · [Rule Files](docs/RULE_FILES.md)

### Developer Documentation
- [Architecture](docs/ARCHITECTURE.md) · [Development](docs/DEVELOPMENT.md) · [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [Code of Conduct](CODE_OF_CONDUCT.md)

### Legal & Security Policies
- [Security Policy](SECURITY.md) · [Third-Party Notices](THIRD_PARTY_NOTICES.md) · [MIT License](LICENSE)

## Safety & Disclaimers

- **Local execution & network**: No telemetry or automatic update phone-home. Network requests occur only when you invoke `adt licenses`, `adt links`, or `adt scrape`.
- **Command execution scope**: MCP tools `ctx_execute` and `smart_test_runner` run with your local user permissions; enable the MCP server only for trusted agents.
- **License & credit**: MIT License ([LICENSE](LICENSE)). Free and open source; credit to [DontKwo](https://github.com/DontKwo) when reusing or redistributing is appreciated.
