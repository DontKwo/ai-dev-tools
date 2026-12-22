"""Central theme tokens and standalone Three.js HTML viewer generator."""

from __future__ import annotations

import html
import json
from pathlib import Path

VIEWER_EXTS = (".glb", ".gltf", ".stl", ".obj")
DEFAULT_THREE_VERSION = "0.186.0"

VIEWER_THEME_TOKENS: dict[str, dict[str, str]] = {
    "dark": {
        "bg": "#0f172a",
        "fg": "#f8fafc",
        "panel": "rgba(15,23,42,0.88)",
        "border": "#334155",
        "accent": "#0284c7",
    },
    "light": {
        "bg": "#f8fafc",
        "fg": "#0f172a",
        "panel": "rgba(255,255,255,0.92)",
        "border": "#cbd5e1",
        "accent": "#0284c7",
    },
}


def _loader_snippet(ext: str) -> str:
    """Return Three.js loader imports and model-mounting snippet for extension."""
    if ext in (".glb", ".gltf"):
        return (
            'import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";\n'
            "const loader = new GLTFLoader();\n"
            "const gltf = await loader.loadAsync(MODEL_PATH);\n"
            "const root = gltf.scene;\n"
        )
    if ext == ".stl":
        return (
            'import { STLLoader } from "three/addons/loaders/STLLoader.js";\n'
            "const geometry = await new STLLoader().loadAsync(MODEL_PATH);\n"
            "geometry.computeVertexNormals();\n"
            "const mat = new THREE.MeshStandardMaterial({ color: 0x60a5fa, metalness: 0.35, roughness: 0.42 });\n"
            "const root = new THREE.Mesh(geometry, mat);\n"
        )
    return (
        'import { OBJLoader } from "three/addons/loaders/OBJLoader.js";\n'
        "const root = await new OBJLoader().loadAsync(MODEL_PATH);\n"
    )


def generate_threejs_viewer_html(
    model_path: str = "",
    title: str = "3D Model Viewer",
    theme: str = "dark",
    three_version: str = DEFAULT_THREE_VERSION,
) -> str:
    """Build a self-contained single-file Three.js viewer HTML document."""
    safe_title = html.escape(title)
    palette = VIEWER_THEME_TOKENS["light" if theme.lower() == "light" else "dark"]
    clean_model = model_path.replace("\\", "/").strip()
    ext = Path(clean_model).suffix.lower() if clean_model else ""
    if clean_model and ext in VIEWER_EXTS:
        model_js_decl = f"const MODEL_PATH = {json.dumps(clean_model)};\n{_loader_snippet(ext)}"
        default_mesh_block = ""
    else:
        model_js_decl = ""
        default_mesh_block = (
            "const root = new THREE.Mesh(\n"
            "  new THREE.BoxGeometry(1, 1, 1),\n"
            "  new THREE.MeshStandardMaterial({ color: 0x38bdf8, metalness: 0.4, roughness: 0.35 }),\n"
            ");\n"
        )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{safe_title}</title>
  <style>
    :root {{ --bg: {palette['bg']}; --fg: {palette['fg']}; --panel: {palette['panel']}; --border: {palette['border']}; --accent: {palette['accent']}; }}
    * {{ box-sizing: border-box; }}
    html, body {{ margin: 0; width: 100%; height: 100%; overflow: hidden; background: var(--bg); color: var(--fg); font-family: system-ui, -apple-system, sans-serif; }}
    #viewport {{ width: 100%; height: 100%; display: block; }}
    .hud {{ position: fixed; top: 12px; left: 12px; right: 12px; display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px; pointer-events: none; z-index: 10; }}
    .panel {{ pointer-events: auto; display: flex; flex-wrap: wrap; align-items: center; gap: 8px; padding: 8px 12px; border-radius: 10px; background: var(--panel); border: 1px solid var(--border); backdrop-filter: blur(8px); }}
    .title {{ font-size: 14px; font-weight: 600; margin: 0; }}
    button {{ min-height: 44px; min-width: 44px; padding: 0 14px; border-radius: 8px; border: 1px solid var(--border); background: var(--bg); color: var(--fg); font-size: 13px; font-weight: 500; cursor: pointer; }}
    button:hover {{ border-color: var(--accent); }}
    button:focus-visible {{ outline: 2px solid var(--accent); outline-offset: 2px; }}
    @media (max-width: 480px) {{ .hud {{ top: 8px; left: 8px; right: 8px; }} .panel {{ width: 100%; justify-content: space-between; }} }}
  </style>
  <script type="importmap">
  {{
    "imports": {{
      "three": "https://cdn.jsdelivr.net/npm/three@{three_version}/build/three.module.js",
      "three/addons/": "https://cdn.jsdelivr.net/npm/three@{three_version}/examples/jsm/"
    }}
  }}
  </script>
</head>
<body>
  <div class="hud">
    <div class="panel"><h1 class="title">{safe_title}</h1></div>
    <div class="panel" role="toolbar" aria-label="3D Viewport Controls">
      <button type="button" id="reset-btn" aria-label="Reset camera view">Reset View</button>
      <button type="button" id="wire-btn" aria-label="Toggle wireframe mode">Wireframe</button>
      <button type="button" id="grid-btn" aria-label="Toggle floor grid">Grid</button>
    </div>
  </div>
  <canvas id="viewport" aria-label="{safe_title} canvas"></canvas>
  <script type="module">
    import * as THREE from "three";
    import {{ OrbitControls }} from "three/addons/controls/OrbitControls.js";
    import {{ RoomEnvironment }} from "three/addons/environments/RoomEnvironment.js";
{model_js_decl}
    const canvas = document.getElementById("viewport");
    const renderer = new THREE.WebGLRenderer({{ canvas, antialias: true }});
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setSize(window.innerWidth, window.innerHeight);
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    renderer.toneMapping = THREE.ACESFilmicToneMapping;

    const scene = new THREE.Scene();
    scene.background = new THREE.Color("{palette['bg']}");
    const pmrem = new THREE.PMREMGenerator(renderer);
    const envTarget = pmrem.fromScene(new RoomEnvironment(), 0.04);
    scene.environment = envTarget.texture;

    const camera = new THREE.PerspectiveCamera(45, window.innerWidth / window.innerHeight, 0.01, 5000);
    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;

    const dirLight = new THREE.DirectionalLight(0xffffff, 2.2);
    dirLight.position.set(5, 8, 6);
    scene.add(dirLight, new THREE.AmbientLight(0xffffff, 0.5));

    const grid = new THREE.GridHelper(10, 20, 0x64748b, 0x334155);
    scene.add(grid);

    {default_mesh_block}
    const box = new THREE.Box3().setFromObject(root);
    const size = box.getSize(new THREE.Vector3());
    const center = box.getCenter(new THREE.Vector3());
    root.position.sub(center);
    scene.add(root);

    const maxDim = Math.max(size.x, size.y, size.z, 0.001);
    const fitDist = maxDim * 1.85;
    function frameCamera() {{
      camera.position.set(fitDist, fitDist * 0.75, fitDist);
      camera.near = Math.max(maxDim * 0.001, 0.001);
      camera.far = Math.max(maxDim * 200, 100);
      camera.updateProjectionMatrix();
      controls.target.set(0, 0, 0);
      controls.update();
    }}
    frameCamera();
    grid.position.y = -size.y * 0.5;

    let wireOn = false;
    document.getElementById("reset-btn").addEventListener("click", frameCamera);
    document.getElementById("grid-btn").addEventListener("click", () => {{ grid.visible = !grid.visible; }});
    document.getElementById("wire-btn").addEventListener("click", () => {{
      wireOn = !wireOn;
      root.traverse((obj) => {{
        if (obj.isMesh && obj.material) {{
          const mats = Array.isArray(obj.material) ? obj.material : [obj.material];
          mats.forEach((m) => {{ m.wireframe = wireOn; }});
        }}
      }});
    }});

    const timer = new THREE.Timer();
    timer.connect(document);
    renderer.setAnimationLoop(() => {{
      timer.update();
      controls.update();
      renderer.render(scene, camera);
    }});

    window.addEventListener("resize", () => {{
      camera.aspect = window.innerWidth / window.innerHeight;
      camera.updateProjectionMatrix();
      renderer.setSize(window.innerWidth, window.innerHeight);
    }});
    window.addEventListener("beforeunload", () => {{
      renderer.setAnimationLoop(null);
      envTarget.dispose();
      pmrem.dispose();
      controls.dispose();
      renderer.dispose();
    }});
  </script>
</body>
</html>
"""
