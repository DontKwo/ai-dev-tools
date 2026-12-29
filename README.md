<p align="center">
  <img src="assets/logo.png" width="96" alt="ai-dev-tools logo">
</p>
<h1 align="center">ai-dev-tools</h1>
<p align="center"><b>Guardrails for AI coding agents: shared rules, strict linter, audits that end.</b></p>

<p align="center">
  <a href="https://github.com/DontKwo/ai-dev-tools/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/DontKwo/ai-dev-tools?style=flat-square"></a>
  <a href="https://github.com/DontKwo/ai-dev-tools/actions/workflows/ci.yml"><img alt="CI" src="https://img.shields.io/github/actions/workflow/status/DontKwo/ai-dev-tools/ci.yml?branch=main&style=flat-square"></a>
  <a href="LICENSE"><img alt="License" src="https://img.shields.io/github/license/DontKwo/ai-dev-tools?style=flat-square"></a>
  <img alt="Platforms" src="https://img.shields.io/badge/platforms-Windows%20%7C%20macOS%20%7C%20Linux%20%7C%20Android%20%7C%20Web-informational?style=flat-square">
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

AI coding agents read different instruction files, drift from rules mid-task, and leave behind untyped functions, swallowed exceptions, dead code, shims, and filler prose. `adt` writes one rule set to every agent you use, enforces it with a deterministic 155-rule linter, exposes 45 MCP tools plus 31 agent skills across 44 launchers, and ends open-ended audits through Repo Triage.

| Area | What `adt` ships |
| :--- | :--- |
| Multi-agent sync | Syncs one rule source and 31 agent skills to 11 tools (Claude Code, Cursor, Codex, Copilot, Gemini CLI, Cline, Windsurf, Aider, Zed, Kiro, Antigravity) |
| Deterministic lint | 155-rule AST, UI craft/visual, startup perf, secret, and prose linter runnable from CLI, hooks, or `--format sarif` |
| Repo Triage | Tracks findings ledger and stopping estimate to return one verdict (`CONTINUE`, `TARGETED`, `DIMINISHING`, `DONE`) |
| Context tools | 45 MCP tools (`--profile core` 13 tools / ~1,450 tokens, `--profile context` 13 tools / ~1,600 tokens, `--profile all` ~5,150 tokens) |
| Windows parity | `.cmd` twins for all 44 launchers and cross-platform scripts verified across Windows, macOS, and Linux |

## Download

Open the browser studio directly or install the native CLI/desktop app locally:

| Target | Download or Command |
| :--- | :--- |
| Live Web App | [dontkwo.github.io/ai-dev-tools](https://dontkwo.github.io/ai-dev-tools/) (offline client UI) |
| Windows Desktop | [`ai-dev-tools-Windows.exe`](https://github.com/DontKwo/ai-dev-tools/releases/latest/download/ai-dev-tools-Windows.exe) |
| Linux Desktop | [`ai-dev-tools-Linux.tar.gz`](https://github.com/DontKwo/ai-dev-tools/releases/latest/download/ai-dev-tools-Linux.tar.gz) |
| Android APK | [`ai-dev-tools-Android.apk`](https://github.com/DontKwo/ai-dev-tools/releases/latest/download/ai-dev-tools-Android.apk) ([Install Guide](docs/APK_INSTALLATION.md)) |
| Release Archive | [All Releases](https://github.com/DontKwo/ai-dev-tools/releases/latest) |
| uv CLI (Python 3.11+) | `uv tool install git+https://github.com/DontKwo/ai-dev-tools` |
| pipx CLI | `pipx install git+https://github.com/DontKwo/ai-dev-tools` |

Check with `adt --help` and update with `uv tool upgrade adt-cli`. Wheels ship only the canonical `adt` namespace with top-level `scripts` and `mcp` excluded.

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
| **`ai-dev-tools` (`adt`)** | 11 agents from 1 template | 155 rules across code, UI craft, prose | 45 tools (`core`/`context` profiles) | Ledger + stopping heuristic |
| Raw `ruff` / `eslint` | None | Code syntax/style only | None | None |
| Hand-maintained `.cursorrules` | Manual copy per tool | None | None | None |

Architecture updates shipped in v0.5.0: [PyPI `adt-cli` namespace (#14)](https://github.com/DontKwo/ai-dev-tools/issues/14) and [canonical `adt` package layout (#15)](https://github.com/DontKwo/ai-dev-tools/issues/15).

Everything I build here is vibe-coded with AI coding agents, and I test that it all works.

## Documentation

- [Pi setup and benchmark](docs/PI_WORKFLOW.md)

### User Documentation
- [User Guide](docs/USER_GUIDE.md) · [Installation](docs/INSTALLATION.md) · [Android APK Guide](docs/APK_INSTALLATION.md) · [uv Guide](docs/UV_INSTALLATION.md) · [Skills Guide](docs/SKILLS_GUIDE.md) · [Linter Rules](docs/LINTER_RULES.md) · [Rule Files](docs/RULE_FILES.md)

### Developer Documentation
- [Architecture](docs/ARCHITECTURE.md) · [Development](docs/DEVELOPMENT.md) · [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [Code of Conduct](CODE_OF_CONDUCT.md)

### Legal & Security Policies
- [Security Policy](SECURITY.md) · [Third-Party Notices](THIRD_PARTY_NOTICES.md) · [MIT License](LICENSE)

## Safety & Disclaimers

- **Local execution & network**: No telemetry or automatic update phone-home. Network requests occur only when you invoke `adt licenses`, `adt links`, or `adt scrape`.
- **Command execution scope**: MCP tools `ctx_execute` and `smart_test_runner` run with your local user permissions; enable the MCP server only for trusted agents.
- **License & credit**: MIT License ([LICENSE](LICENSE)). Free and open source; credit to [DontKwo](https://github.com/DontKwo) when reusing or redistributing is appreciated.
