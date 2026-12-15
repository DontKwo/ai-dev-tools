# Three.js r186 API Corrections & Viewer Patterns

## Standalone ES Module Import Maps

WebGL standalone `.html`:
```html
<script type="importmap">
{
  "imports": {
    "three": "https://cdn.jsdelivr.net/npm/three@0.186.0/build/three.module.js",
    "three/addons/": "https://cdn.jsdelivr.net/npm/three@0.186.0/examples/jsm/"
  }
}
</script>
```

WebGPU + TSL standalone `.html` (`three/webgpu` is mandatory because `three.tsl.js` imports it):
```html
<script type="importmap">
{
  "imports": {
    "three": "https://cdn.jsdelivr.net/npm/three@0.186.0/build/three.webgpu.js",
    "three/webgpu": "https://cdn.jsdelivr.net/npm/three@0.186.0/build/three.webgpu.js",
    "three/tsl": "https://cdn.jsdelivr.net/npm/three@0.186.0/build/three.tsl.js",
    "three/addons/": "https://cdn.jsdelivr.net/npm/three@0.186.0/examples/jsm/"
  }
}
</script>
```

## Removed & Replaced APIs in r186

| Outdated Pattern | r186+ Replacement | Reason |
| :--- | :--- | :--- |
| `RGBELoader` | `HDRLoader` (`examples/jsm/loaders/HDRLoader.js`) | Renamed in current Three.js |
| `THREE.Clock` | `THREE.Timer` (`timer.connect(document); timer.update();`) | Accurate clamped delta and tab-visibility pause |
| `renderer.outputEncoding = sRGBEncoding` | `renderer.outputColorSpace = THREE.SRGBColorSpace` | Encoding constants replaced by ColorManagement API |
| `texture.encoding = sRGBEncoding` | `texture.colorSpace = THREE.SRGBColorSpace` | ColorManagement API |
| `WebGL1Renderer` / WebGL 1 fallbacks | `WebGLRenderer` (WebGL 2 required) | WebGL 1 support removed |
| `PostProcessing` (WebGPU) | `RenderPipeline` | Updated WebGPU post-processing pipeline |

## Asset Disposal Checklist

Always dispose dynamically replaced geometries, materials, textures, PMREM targets, `OrbitControls`, and stop `renderer.setAnimationLoop(null)` inside `beforeunload` or React cleanup hooks to prevent WebGL context leaks.
