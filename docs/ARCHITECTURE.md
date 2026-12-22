# System Architecture

This document summarizes the canonical architecture of `ai-dev-tools` (`adt-cli` v0.5.0), including its unified CLI, Astryx React 19 + StyleX Studio UI, 155-rule AST/repository linter, MCP server, shared `@dontkwo/astryx-ui` components, shared `packages/tauri-host` Rust bridge, and agent skills system.

## Core Layers

1. **User Entrypoints ([CLI](../src/adt/cli/main.py), [Setup Studio](../src/adt/tools/setup_gui.py), `bin/adt`)**:
   - The setup assistant runs a local loopback HTTP server paired with a single-file Astryx React 19 + StyleX frontend bundle, supporting `--self-test` and headless screenshot capture.
   - The CLI dispatches all `adt` subcommands cleanly (`lint`, `fix`, `test`, `standardize`, `status-all`, `screenshots`, `crop-icons`, `git-hooks`, `links`, `doctor`, `repo-triage`) across 42 console script entrypoints.
2. **Configuration & Sync Engine (`src/adt/sync/`, [Template Rules](../templates/INSTRUCTIONS_TEMPLATE.md))**:
   - Compiles shared rules and skills into managed instruction blocks with automatic `.bak` backups and `.adt-state.json` manifests for reversible uninstalls.
   - Repo blueprints (`templates/repo_blueprint/`) and reusable workflows (`.github/workflows/reusable-*.yml`) keep `LICENSE`, `SECURITY.md`, Astryx theme tokens, and CI pipelines synchronized across repositories via `adt sync --check`.
3. **155-Rule Verification Engine (`src/adt/linter/`, [Link Checker](../src/adt/tools/link_checker.py))**:
   - Combines multi-language AST checks (Rules 1-45, 91-100, 113-115), universal UI craft and runtime evidence audits (Rules 46-90, 116-155), and cross-repository standards (Rules 101-112).
4. **Token-Reduction, MCP & Code Graph Layer (`src/adt/mcp/`, `src/adt/context/`, `src/adt/triage/`)**:
   - Serves 44 MCP tools over stdio (`core`, `context`, and `all` profiles), compresses verbose outputs, indexes repositories in SQLite FTS5, and drives Repo Triage to convergence.
5. **Shared Portfolio Packages (`packages/astryx-ui/`, `packages/tauri-host/`)**:
   - `@dontkwo/astryx-ui` exports canonical StyleX primitives (`AppShell`, `SplitPaneLayout`, `ToolbarWithDisclosure`, `ErrorBanner`, `MaskRevealDialog`, `ThemeToggle`, `RubberBandScroll`) synchronized with `templates/ui_craft/themeTokens.css`.
   - `packages/tauri-host` provides shared desktop port allocation and Windows `CREATE_NO_WINDOW` subprocess execution helpers for Tauri apps.

## Data Loss Protection

Every workspace write checks existing targets:
- `append`: replaces only content between managed begin and end markers.
- `overwrite`: creates a collision-safe `.bak` backup before replacing atomically via temporary files.
- `skip`: leaves pre-existing files untouched.

## Related Documentation

- [Project Overview](../README.md)
- [Developer Guide](DEVELOPMENT.md)
- [Detailed Architecture Notes](developer/architecture.md)
- [Extending AI-Dev-Tools](developer/extending.md)
- [155 Linter Rules Reference](LINTER_RULES.md)
- [Security Policy](../SECURITY.md)
