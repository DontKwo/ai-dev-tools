---
name: sculta-3d
description: Generate, inspect, render, and export watertight 3D solid and polyhedral models (.stl, .obj, .step, .3mf, .glb, .png, .svg) using wrong-nebula/sculta via adt 3d sculta or sculta-mcp. Use when creating mechanical parts, enclosures, gears, brackets, threads, 3D-printable meshes, or studio previews.
---

# Sculta 3D Modeling

Use Sculta (`wrong-nebula/sculta`) as the primary fast headless engine for watertight solid geometry and multi-format export (`.stl`, `.obj`, analytic B-Rep `.step`, `.3mf`, `.glb`, studio `.png`, and dimensioned `.svg` blueprints).

## Toolchain Resolution

1. Check local runtime readiness first via `adt 3d doctor` (or MCP `generate_3d_model` with `{"action": "doctor"}`).
2. `adt 3d sculta` automatically selects native `sculta` if present on `PATH` (or `SCULTA_BIN`) and falls back to zero-install WASM (`npx -y sculta-3d`).
3. For interactive multi-turn sessions, print ready-to-add MCP snippets via `adt 3d mcp-snippet` (`npx -y -p sculta-3d sculta-mcp` or native `sculta-mcp`).

## Execution Workflow

1. Run `adt 3d spec` (or MCP `generate_3d_model` `{"action": "spec"}`) when exact primitive signatures or selectors are needed; load advanced topics via `--topic deform|curves|uv|remesh|scene`.
2. Declare units first (`units("mm")` for 3D printing and mechanical CAD; default meters for glTF). Coordinates are right-handed Z-up (`.glb` exports convert automatically to Y-up).
3. Batch related parts into one `Sculta-Pipe` script using scalars, `def name(...) = expr`, and `_tmp` prefixed helpers so intermediate cutters do not enter scene exports.
4. Keep strict watertight verification enabled (default `--strict`: `WT=ok NM=0 B=0`). Overlap intentional unions slightly (`0.02`) and oversize through-cutters past target faces to avoid coplanar ambiguity.
5. Pass `--scene` when exporting or rendering multi-part assemblies across `.glb`, `.step`, `.3mf`, `.stl`, `.obj`, `.png`, or `.svg`.
6. Visually verify geometry by emitting `--render preview.png` alongside final CAD/mesh exports, and optionally wrap `.glb`/`.stl`/`.obj` into an interactive Three.js browser page via `adt 3d html-viewer --model out.glb -o viewer.html`.

## CLI & MCP Examples

```bash
adt 3d sculta part.sculta --unit mm --out part.stl --out part.step --render preview.png --draw blueprint.svg
adt 3d sculta --unit mm --scene --out assembly.glb --render assembly.png -s "units(\"mm\")\nbase = box(40, 20, 4, z0=0) | cut(cyl(3, 10))"
adt 3d inspect part.glb
```

- Hand off to `cad-as-code` (`build123d`) for true OpenCASCADE NURBS splines/fillets on freeform curved solids or `.dxf` CAM profiles.
- Hand off to `threejs-3d` for interactive custom `.html` WebGL/WebGPU scenes, shaders, cameras, and web configurators.
