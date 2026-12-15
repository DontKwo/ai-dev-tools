# Vendor Archive & Preservation Directory

This directory preserves core reference specifications, architecture definitions, and templates from upstream open-source projects adapted by `ai-dev-tools`.

## Offline Preservation Policy

All external tools and methodologies incorporated into `ai-dev-tools` maintain reference snapshots here. If an upstream repository is deleted, made private, or abandoned, the essential logic, templates, schemas, and algorithms remain permanently available and usable offline within this repository.

## Preserved Modules

- `vendor/astryx/`: Meta Astryx React 19 UI component templates, design token architecture, and agent CLI schemas.
- `vendor/caveman/`: Julius Brussee's Caveman token reduction philosophy, ceremony-stripping rules, and compact subagent return contracts.
- `vendor/claude-bughunter/`: Static code security audit checklists and common vulnerability classification patterns.
- `vendor/claude-mem/`: Alex Newman's two-tier memory indexing architecture, episodic observation capture, and local durable persistence patterns.
- `vendor/code-review-graph/`: Tirth Patel's AST code graph schemas, blast-radius impact analysis, and dependency risk scoring algorithms.
- `vendor/context-mode/`: Mert Koseoglu's sandboxed tool execution and SQLite FTS5 documentation search patterns.
- `vendor/diagram-design/`: Cathryn Lavery's 52 branded self-contained HTML and SVG diagram architectures.
- `vendor/humanizer/`: Blader's Wikipedia-grounded anti-AI writing purifier, structural tell removal, and natural voice patterns.
- `vendor/impeccable/`: Paul Bakaus's Impeccable design vocabulary, steering verbs (`polish`, `bolder`, `quieter`, `critique`), and anti-AI-slop rubric.
- `vendor/ponytail/`: Dietrich Gebert's minimalist senior developer decision ladder, YAGNI reviews, and debt reduction patterns.
- `vendor/rtk/`: RTK command-line output compression rules and token-reduction filter specifications.
- `vendor/rust-anything/`: Erkam Yaman's incremental language-to-Rust migration harness, behavior recording, and replay gate patterns.
- `vendor/scrapling/`: D4Vinci's Scrapling adaptive HTML parsing, DOM selection, and structured content extraction patterns.
- `vendor/superpowers/`: Jesse Vincent's agentic software development methodology, TDD discipline, plan execution, and verification gates.
- `vendor/threejs-skills/`: CloudAI-X's Three.js r186, WebGPU/TSL, asset pipeline, and React Three Fiber reference skills (`CloudAI-X/threejs-skills`, MIT).
- `vendor/ui-ux-pro-max/`: NextLevelBuilder's 194 UI/UX reasoning rules, 80 searchable visual aesthetics, and design system token schemas.

## Optional External Tool Integrations (Not Vendored)

- `wrong-nebula/sculta` (`sculta-3d`, GPL-3.0-or-later): Invoked strictly as an external subprocess/MCP server (`npx -y sculta-3d` or `sculta` binary) for polyhedral CAD, `.stl`, `.obj`, `.step`, `.3mf`, `.glb`, `.png`, and `.svg` generation without copying GPL source into this MIT repository.
- `gumyr/build123d` & `pzfreo/build123d-mcp` (Apache-2.0): Invoked optionally via `uv run --with build123d` or `uv tool run --python 3.12 build123d-mcp@latest` for OpenCASCADE NURBS CAD and `.step`/`.dxf` exports.

See [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md) for full licensing information and original author attributions.
