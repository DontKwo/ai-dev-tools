# Changelog

All notable changes are listed here. Format: Keep a Changelog. Versions follow SemVer.

## [0.5.0] - 2026-12-21

### Changed
- Migrated all Python modules into canonical `src/adt/` package (`adt-cli`), eliminating top-level `scripts` and `mcp` package pollution in shared Python environments.
- Split monolithic modules (`adt.mcp.server`, `adt.triage.repo_triage`, `adt.sync.apply_config`, `adt.linter.engine`) into cohesive single-purpose subpackages under `< 600` lines.
- Refactored Web and Desktop Studio onto `@dontkwo/astryx-ui` (React 19 + `@stylexjs/stylex`), adding shared `packages/tauri-host` and `.github/workflows/reusable-*.yml` workflows.
- Aligned tagged release versions dynamically with `adt.__version__` and upgraded Pages deployment to `upload-pages-artifact@v4`.

## [0.4.0] - 2026-12-09

### Added
- Repo Triage: `repo-triage` skill, `adt repo-triage` (`aitriage`) with `gates`, `record`, `status`, `estimate` and `verdict-template`, and MCP tools `repo_triage_run_gates`, `repo_triage_record`, `repo_triage_verdict`.
- Always-on rule: open-ended audit requests go through Repo Triage before any change.
- `adt doctor` reports Repo Triage status under `[12] Repo Triage`.
- `uv tool install` path with all templates, skills and launchers packaged.
- `adt lint` prints violations to the terminal; `--format github` emits pull request annotations, `--format json` emits JSON.
- `continue`, `deep-dive`, `prompt`, `cad-as-code`, `sculta-3d`, and `threejs-3d` skills; `adt deep-dive`, `adt continue`, and `adt 3d`.
- Release assets now include a wheel, an sdist, `SHA256SUMS.txt`, an SPDX SBOM, and build provenance attestations.

### Changed
- Python 3.11 or newer is required. There are no runtime dependencies (`tomli` dropped).
- Releases are published from version tags only.
- `adt doctor` skips interactive prompts when stdin is absent, defaults to No, and exits 1 when a stale config is left unrepaired.
- pre-commit hooks run the installed `ailint` and `aisec` commands via `language: python`.
- The `deep-dive` rule excludes blanket-fix requests; those go to Repo Triage.

### Fixed
- `adt doctor` crashed with `EOFError` when run without a terminal.
- The secret scanner flagged HTTPS URLs that contain `@` in the path.
- MCP registration pointed at a missing file when installed from a wheel.
- The setup GUI kept showing an old plan after a failed preview and now requires confirmation before overwrite.

### Security
- `ctx_execute` now documents explicitly that it runs the command you give it with your permissions.

## [0.2.4] - 2026-12-01

Last release built from the auto-tagging workflow. See the GitHub release page for the commit range.
