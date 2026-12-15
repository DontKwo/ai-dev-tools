---
name: threejs-3d
description: Generate self-contained Three.js (r186+) HTML/JS 3D scenes, WebGL/WebGPU TSL experiences, and interactive GLB/STL/OBJ viewers via CloudAI-X/threejs-skills patterns and adt 3d html-viewer. Use when the user asks for an HTML 3D visualization, interactive viewer, WebGL/WebGPU scene, or Three.js app.
---

# Three.js Web 3D & Interactive Viewers

Target `three@0.186` (`WebGLRenderer`, or `WebGPURenderer` with TSL) for zero-bundler standalone HTML and modern bundled apps. Preserved reference material lives in `vendor/threejs-skills/`.

Read [PATTERNS.md](PATTERNS.md) before authoring custom shaders, WebGPU/TSL nodes, post-processing, or model/HDR loaders so you match r186 APIs.

## Fast Viewer Workflow

When inspecting or packaging an existing `.glb`, `.gltf`, `.stl`, or `.obj` model (such as output from `adt 3d sculta`), generate a responsive OrbitControls viewer immediately:

```bash
adt 3d html-viewer --model model.glb --title "Model Preview" --theme dark -o viewer.html
```

Or via MCP `generate_3d_model`: `{"action": "html_viewer", "model_path": "model.glb", "title": "Model Preview", "out": "viewer.html"}`.

## Authoring Custom Standalone HTML 3D Scenes

1. Pin modern ESM import maps (`https://cdn.jsdelivr.net/npm/three@0.186.0/...`). Include `"three/webgpu"` and `"three/tsl"` keys whenever using WebGPU or TSL.
2. Add physical or studio environment lighting (`PMREMGenerator` + `RoomEnvironment`, or `DirectionalLight` + `AmbientLight`) because PBR materials render black without lights.
3. Configure `renderer.outputColorSpace = THREE.SRGBColorSpace` (not `sRGBEncoding`) and `THREE.Timer` (not `THREE.Clock`).
4. Frame loaded assets automatically using `Box3().setFromObject(root)` and handle `resize` cleanly on `window`.
5. Support responsive layout (`360px` to `1920px`), `44px` minimum touch targets on viewer HUD controls, keyboard focus outlines, and resource disposal on teardown.
6. Note for local testing: browsers block `fetch()`/`GLTFLoader` over `file://`; serve folders with `python -m http.server` when loading external `.glb`/`.stl`/`.obj` files.
