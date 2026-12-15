# Setup Guide: AI Tools Development Environment

This guide explains how to configure any Windows, Linux, or macOS machine with unified rules, developer tooling, automated AST linting, and agent skills across AI assistants (Claude Code, Cursor, Cline, Antigravity, Codex, Windsurf, Copilot, Aider).

---

## What Gets Configured

The setup script configures four integration layers:

1. **AI Assistant Instructions**
   - Directives enforcing terse replies, explicit types, git diff-scoped linting, and uv execution.
   - Dynamic path expansion pointing to this repository.
   - If a target instruction file already exists, choose overwrite, idempotent append, or skip.

2. **Automated Linter and MCP Server**
   - `scripts/ai_linter.py`: 115-rule universal multi-language, UI, and prose validation script.
   - `mcp/server.py`: Standard Model Context Protocol server exposing native developer tools.

3. **Global Terminal Shortcuts**
   - Command wrappers in `bin/` (`ailint`, `aifix`, `airepo`, `aimd`, `aitree`, `aisearch`, `airollback`, etc.) utilizing `uv` when available.

4. **Agent Skills**
   - On-demand workflow runbooks in `skills/` installed across supported AI coding tools (`.gemini/antigravity/skills/` or `.claude/skills/`, `.cursor/skills/`, `.windsurf/skills/`, `.cline/skills/`, `.codex/skills/`).

---

## Installation by Operating System

### 1. Windows (Command Prompt or PowerShell)

1. Clone this repository to your machine:
   ```cmd
   git clone <repo-url> ai-dev-tools
   cd ai-dev-tools
   ```
2. Launch the graphical Setup Assistant or run the CLI configurator:
   ```powershell
   uv run --no-project python scripts\setup_gui.py
   # Or configure all tools without GUI:
   uv run --no-project python scripts\configure.py --tools all --scope global
   ```
3. Follow the on-screen prompts (or add `ai-dev-tools\bin` to your User PATH via `uv tool install .`).

### 2. Linux and macOS (Bash / Terminal)

1. Clone this repository:
   ```bash
   git clone <repo-url> ai-dev-tools
   cd ai-dev-tools
   ```
2. Make `setup.sh` executable and run it:
   ```bash
   chmod +x setup.sh
   ./setup.sh
   ```
3. Follow the interactive prompts.

---

## Direct Python and UV Invocation

```bash
# Configure all supported tools globally
uv run --no-project python scripts/configure.py --tools all --scope global

# Preview configuration changes without writing
uv run --no-project python scripts/configure.py --tools all --dry-run

# Run linter against current project
uv run --no-project python scripts/ai_linter.py . --level strict
```

---

## Verifying Setup

```bash
# Run the automated doctor health check
uv run --no-project python scripts/doctor.py

# Run the test suite
uv run --no-project python -m unittest discover tests

# Verify global terminal shortcuts
ailint --help
```


---

## Related Documentation

- [Project Overview](../README.md)
- [Desktop Installation Guide](INSTALLATION.md)
- [Developer uv Installation Guide](UV_INSTALLATION.md)
- [Developer Guide](DEVELOPMENT.md)
- [Security Policy](../SECURITY.md)
