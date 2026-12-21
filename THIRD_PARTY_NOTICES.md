# Third-Party Notices

`AI-Dev-Tools` is released under the [MIT License](LICENSE). Standalone executables, developer tooling, and preserved vendor specifications incorporate open-source components under their respective upstream licenses:

| Component | Upstream Author / Project | License | Usage |
| :--- | :--- | :--- | :--- |
| Python Standard Library & Runtime | Python Software Foundation | PSF License Agreement | Desktop setup backend and CLI execution engine |
| PyInstaller | PyInstaller Development Team | GPL-2.0-or-later with Bootloader Exception | Standalone desktop executable packaging |
| Microsoft Edge / Chromium WebView | Microsoft Corporation | Respective Vendor Terms | Desktop GUI window presentation |
| `ruff` (optional developer CLI) | Astral Software Inc. | MIT License | Supplemental static syntax checks |
| Impeccable | Paul Bakaus (`pbakaus/impeccable`) | Apache-2.0 | Design steering vocabulary and anti-slop rubric (`skills/ui-redesign/`) |
| Taste Skill | Leonxlnx (`Leonxlnx/taste-skill`) | MIT License | Art direction, plain UI copy, and responsive taste critique (`skills/ui-redesign/`) |
| Unslop | Damir Sokolovsky / [@heydamir](https://x.com/heydamir) (`heydamir/unslop`) | CC-BY-4.0 | Redline UI anti-slop rubric and multi-pass surface audit (`skills/ui-redesign/`) |
| Prompt Master | `nidhinjs/prompt-master` | MIT License | Start/target-state framing and Memory Block patterns (`skills/prompt/`) |
| UI UX Pro Max | NextLevelBuilder (`nextlevelbuilder/ui-ux-pro-max-skill`) | MIT License | 194 UI/UX reasoning rules and 80 design styles (`skills/ui-redesign/`) |
| Ponytail | Dietrich Gebert (`DietrichGebert/ponytail`) | MIT License | Minimalist developer decision ladder and YAGNI review |
| Humanizer | Blader (`blader/humanizer`) | MIT License | Anti-AI writing purification and structural tell removal |
| Scrapling | D4Vinci (`D4Vinci/Scrapling`) | BSD-3-Clause | Adaptive DOM parsing and structured extraction patterns |
| Diagram Design | Cathryn Lavery (`cathrynlavery/diagram-design`) | MIT License | 52 branded self-contained HTML and SVG diagram structures |
| Caveman | Julius Brussee (`JuliusBrussee/caveman`) | Apache-2.0 ([NOTICE](docs/notices/CAVEMAN_NOTICE)) | Token reduction directives (`src/adt/context/token_compressor.py`) |
| Superpowers | Jesse Vincent (`obra/superpowers`) | MIT License | Agentic workflow skills (`diagnosing-bugs`, `implement`, `writing-for-agents`) |
| Claude-Mem | Alex Newman (`thedotmack/claude-mem`) | Apache-2.0 ([NOTICE](docs/notices/CLAUDE_MEM_NOTICE)) | Two-tier memory and session observation (`src/adt/context/memory_tool.py`, `src/adt/context/context_mode.py`, `skills/session-wrap-up/`, `skills/continue/`) |
| Astryx | Meta Astryx Project | MIT License | React 19 UI component templates and design tokens |
| RTK | RTK Project (`rtk`) | MIT License | Terminal output token compression and log filtering |
| Code Review Graph | Tirth Patel (`code-review-graph`) | MIT License | AST code graph schemas and risk scoring algorithms |
| Context Mode | Mert Koseoglu (`context-mode`) | MIT License | Bounded subprocess output control and SQLite FTS5 search patterns |
| Rust Anything | Erkam Yaman (`rust-anything`) | MIT License | Incremental migration harness and replay gate patterns |
| Three.js Skills | CloudAI-X (`CloudAI-X/threejs-skills`) | MIT License | Three.js r186, WebGPU/TSL, glTF asset pipeline, and React Three Fiber reference skills |
| Planning & Architecture Skills | Matt Pocock (`mattpocock/skills`) | MIT License | Workflow and planning skills (`ask-aitools`, `deep-dive`, `grill-user`, `improve-codebase-architecture`, `tdd`, `to-spec`, `to-tickets`, `triage`, `repo-triage`) |

## Optional External Tools (Not Bundled)

These tools remain separate upstream installations invoked only via user CLI/MCP configuration when present:

| Tool | Upstream Author / Project | License | Role |
| :--- | :--- | :--- | :--- |
| Sculta (`sculta-3d`) | `wrong-nebula/sculta` | GPL-3.0-or-later | External CLI/WASM/MCP engine for watertight `.stl`, `.obj`, `.step`, `.3mf`, `.glb`, `.png`, `.svg` |
| `build123d` / `build123d-mcp` | `gumyr/build123d`, `pzfreo/build123d-mcp` | Apache-2.0 | External OpenCASCADE Python CAD and MCP server via `uv` |

## Related Documentation

- [Project Overview](README.md)
- [MIT License](LICENSE)
- [Security Policy](SECURITY.md)
- [Developer Guide](docs/DEVELOPMENT.md)
