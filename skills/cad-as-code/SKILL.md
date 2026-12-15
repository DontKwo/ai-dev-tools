---
name: cad-as-code
description: Author exact OpenCASCADE NURBS CAD models (.step, .dxf, .stl, .svg) with build123d / build123d-mcp, inspect or convert meshes with trimesh, and route polyhedral vs NURBS CAD tasks. Use when requests require exact fillets on curved B-Rep solids, DXF laser/CNC profiles, engineering assemblies, or mesh repair.
---

# Parametric CAD as Code

Choose the lightest deterministic engine that matches the geometry and target format:

| Requirement | Preferred Engine | Output Formats |
| :--- | :--- | :--- |
| Fast primitives, booleans, gears, enclosures, prints, studio previews | `sculta-3d` (`adt 3d sculta`) | `.stl`, `.obj`, `.step`, `.3mf`, `.glb`, `.png`, `.svg` |
| Exact NURBS fillets/chamfers, 3D sweeps/lofts, `.dxf` CNC, Python math CAD | `build123d` / `build123d-mcp` via `uv` | `.step`, `.stl`, `.dxf`, `.svg`, `.glb` |
| Arbitrary mesh loading, slicing, manifold checks, format conversion | `trimesh` + `manifold3d` via `uv` | `.stl`, `.obj`, `.ply`, `.glb`, `.3mf` |
| Existing `.scad` projects | `openscad` CLI (if installed) | `.stl`, `.3mf`, `.csg`, `.png` |

## Build123d Workflow (`uv` Zero-Bloat Execution)

Avoid adding heavy OpenCASCADE packages to target repository dependencies unless the project is itself a Python CAD package. Run standalone scripts ephemerally with `uv`:

```bash
uv run --no-project --python 3.12 --with build123d python model.py
```

For multi-step interactive modeling with inspection renders, configure `build123d-mcp`:

```bash
uv tool run --python 3.12 build123d-mcp@latest
```

Run `adt 3d mcp-snippet` to print ready-to-paste client configs.

## Engineering Rules

1. Define parametric dimensions and tolerance clearances (`clearance = 0.2`) in millimeters at the top of the script.
2. Check B-Rep validity (`part.is_valid`) before exporting `.step` (`export_step`) and control linear/angular deflection when exporting `.stl` (`export_stl(..., tolerance=0.01)`).
3. Inspect watertightness and bounding dimensions before finishing (`adt 3d inspect out.stl` or `trimesh.load(...).is_watertight`).
4. Never fabricate external `.step`/`.stl` dimensions when interfacing with existing files: measure loaded bounding boxes programmatically first.
