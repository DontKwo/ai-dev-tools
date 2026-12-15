"""Unified 3D modeling, CAD (STL/OBJ/STEP/3MF/GLB), and Three.js HTML viewer bridge."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from typing import Any

if __package__ in (None, ""):
    _pkg_parent = str(Path(__file__).resolve().parent.parent)
    if _pkg_parent not in sys.path:
        sys.path.insert(0, _pkg_parent)

from scripts.model3d_viewer_theme import (  # noqa: 12
    DEFAULT_THREE_VERSION,
    VIEWER_EXTS,
    generate_threejs_viewer_html,
)

SUPPORTED_SCULTA_OUT = (".glb", ".stl", ".obj", ".step", ".stp", ".3mf", ".blend")


def normalize_sculta_source(source: str) -> str:
    """Strip any leading UTF-8 BOM and normalize line endings for Sculta scripts."""
    return source.lstrip("\ufeff").replace("\r\n", "\n")


def find_sculta_command() -> list[str] | None:
    """Resolve native `sculta` binary or zero-install `npx -y sculta-3d` command."""
    env_bin = os.environ.get("SCULTA_BIN", "").strip()
    if env_bin:
        env_path = Path(env_bin).expanduser()
        if env_path.is_file():
            return [str(env_path)]
    native = shutil.which("sculta")
    if native:
        return [native]
    npx_bin = shutil.which("npx")
    if npx_bin:
        return [npx_bin, "-y", "sculta-3d"]
    return None


def probe_toolchains() -> dict[str, Any]:
    """Detect available 3D, CAD, and WebGL toolchains on the current machine."""
    sculta_cmd = find_sculta_command()
    bins = {
        "sculta": shutil.which("sculta") or os.environ.get("SCULTA_BIN", "").strip() or None,
        "npx": shutil.which("npx"),
        "node": shutil.which("node"),
        "cargo": shutil.which("cargo"),
        "uv": shutil.which("uv"),
        "openscad": shutil.which("openscad"),
        "blender": shutil.which("blender"),
    }
    return {
        "sculta_ready": sculta_cmd is not None,
        "sculta_command": sculta_cmd or [],
        "build123d_ready": bool(bins["uv"]),
        "threejs_html_ready": True,
        "binaries": {k: (str(v) if v else None) for k, v in bins.items()},
        "formats": {
            "sculta": ["stl", "obj", "step", "3mf", "glb", "png", "svg", "blend"],
            "build123d": ["step", "stl", "dxf", "svg", "glb"],
            "threejs_html": ["html"],
        },
    }


def build_mcp_snippets() -> dict[str, Any]:
    """Return copy-ready MCP configuration snippets for external 3D/CAD MCP servers."""
    native_mcp = shutil.which("sculta-mcp")
    sculta_entry = (
        {"command": native_mcp, "args": []}
        if native_mcp
        else {"command": "npx", "args": ["-y", "-p", "sculta-3d", "sculta-mcp"]}
    )
    return {
        "mcpServers": {
            "sculta": sculta_entry,
            "build123d-mcp": {
                "command": "uv",
                "args": ["tool", "run", "--python", "3.12", "build123d-mcp@latest"],
            },
        },
        "claude_cli": [
            "claude mcp add sculta -- npx -y -p sculta-3d sculta-mcp",
            "claude mcp add build123d-mcp -- uv tool run --python 3.12 build123d-mcp@latest",
        ],
    }


def _run_sculta_eval(args: argparse.Namespace) -> int:
    sculta_cmd = find_sculta_command()
    if sculta_cmd is None:
        sys.stderr.write("Error: Neither 'sculta' nor 'npx' was found on PATH.\n")
        return 1

    if args.script:
        raw_source = args.script
    elif args.input_file:
        src_path = Path(args.input_file)
        if not src_path.is_file():
            sys.stderr.write(f"Error: Sculta script file not found: {src_path}\n")
            return 1
        raw_source = src_path.read_text(encoding="utf-8")
    elif not sys.stdin.isatty():
        raw_source = sys.stdin.read()
    else:
        sys.stderr.write("Error: Provide an input .sculta path, --script, or piped stdin.\n")
        return 1

    clean_source = normalize_sculta_source(raw_source)
    if not clean_source.strip():
        sys.stderr.write("Error: Empty Sculta-Pipe script.\n")
        return 1

    base_cmd = list(sculta_cmd) + ["eval"]
    base_cmd.append("--no-strict" if args.no_strict else "--strict")
    if args.scene:
        base_cmd.append("--scene")
    if args.unit:
        base_cmd.extend(["--unit", args.unit])
    if args.view:
        base_cmd.extend(["--view", args.view])

    outs = list(args.out or [])
    runs: list[list[str]] = []
    first_extras: list[str] = []
    if args.critique:
        first_extras.append("--critique")
    if args.render:
        first_extras.extend(["--render", args.render])
    if args.draw:
        first_extras.extend(["--draw", args.draw])
    if outs:
        first_extras.extend(["--out", outs[0]])
    runs.append(list(base_cmd) + first_extras)

    # Sculta CLI only writes the final --out per invocation, so run one pass per extra target.
    for extra_out in outs[1:]:
        runs.append(list(base_cmd) + ["--out", extra_out])

    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_script = Path(tmp_dir) / "model.sculta"
        tmp_script.write_text(clean_source, encoding="utf-8")
        for run_cmd in runs:
            res = subprocess.run(run_cmd + [str(tmp_script)], check=False)
            if res.returncode != 0:
                return res.returncode
        return 0


def _run_sculta_passthrough(subcmd: str, extra_args: list[str]) -> int:
    sculta_cmd = find_sculta_command()
    if sculta_cmd is None:
        sys.stderr.write("Error: Neither 'sculta' nor 'npx' was found on PATH.\n")
        return 1
    res = subprocess.run(list(sculta_cmd) + [subcmd] + extra_args, check=False)
    return res.returncode


def _handle_doctor(args: argparse.Namespace) -> int:
    report = probe_toolchains()
    if args.json:
        print(json.dumps(report, indent=2))
        return 0
    print("3D / CAD Toolchain Diagnostics:")
    print(f"  Sculta ready     : {report['sculta_ready']} ({' '.join(report['sculta_command']) or 'missing'})")
    print(f"  build123d ready  : {report['build123d_ready']} (via uv)")
    print(f"  Three.js viewer  : {report['threejs_html_ready']} (three@{DEFAULT_THREE_VERSION})")
    for name, path in report["binaries"].items():
        print(f"  {name:16} : {path or 'not found'}")
    return 0


def _handle_viewer(args: argparse.Namespace) -> int:
    html_text = generate_threejs_viewer_html(
        model_path=args.model or "",
        title=args.title or "3D Model Viewer",
        theme=args.theme,
    )
    if args.output:
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(html_text, encoding="utf-8")
        print(f"[OK] Wrote Three.js viewer HTML to: {out_path}")
    else:
        print(html_text)
    return 0


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for `adt 3d` / `ai3d`."""
    parser = argparse.ArgumentParser(description="Unified 3D/CAD and Three.js HTML helper.")
    sub = parser.add_subparsers(dest="subcommand")

    p_doc = sub.add_parser("doctor", help="Check available 3D, CAD, and WebGL toolchains")
    p_doc.add_argument("--json", action="store_true", help="Emit JSON report")

    p_sculta = sub.add_parser("sculta", help="Evaluate Sculta-Pipe script into STL/OBJ/STEP/GLB/PNG/SVG")
    p_sculta.add_argument("input_file", nargs="?", default=None, help="Input .sculta file path")
    p_sculta.add_argument("-s", "--script", default=None, help="Inline Sculta-Pipe script")
    p_sculta.add_argument("--out", action="append", default=[], help="Output path (.stl, .obj, .step, .3mf, .glb, .blend)")
    p_sculta.add_argument("--render", default=None, help="Render studio preview PNG path")
    p_sculta.add_argument("--draw", default=None, help="Draw dimensioned SVG blueprint path")
    p_sculta.add_argument("--view", default=None, help="View angle (quad, iso, front, back, left, right, top)")
    p_sculta.add_argument("--unit", default=None, help="Model unit (mm, cm, m, in)")
    p_sculta.add_argument("--scene", action="store_true", help="Export all non-private parts")
    p_sculta.add_argument("--critique", action="store_true", help="Run geometric craftsmanship lint")
    p_sculta.add_argument("--no-strict", action="store_true", help="Disable strict watertight verification")

    p_spec = sub.add_parser("spec", help="Print Sculta-Pipe language reference")
    p_spec.add_argument("--topic", default=None, help="Optional topic (deform, curves, uv, remesh, scene)")
    p_spec.add_argument("--gbnf", action="store_true", help="Print GBNF constrained-decoding grammar")

    p_insp = sub.add_parser("inspect", help="Inspect mesh invariants and CAD features (.glb, .stl, .obj)")
    p_insp.add_argument("mesh_path", help="Mesh path to inspect")

    p_view = sub.add_parser("html-viewer", help="Generate self-contained Three.js OrbitControls HTML viewer")
    p_view.add_argument("--model", default="", help="Model path (.glb, .gltf, .stl, .obj)")
    p_view.add_argument("--title", default="3D Model Viewer", help="Page heading and window title")
    p_view.add_argument("--theme", choices=["dark", "light"], default="dark", help="Color theme")
    p_view.add_argument("-o", "--output", default=None, help="Output HTML file path")

    p_mcp = sub.add_parser("mcp-snippet", help="Print MCP config snippets for sculta-mcp and build123d-mcp")
    p_mcp.add_argument("--json", action="store_true", help="Emit raw JSON object")

    args = parser.parse_args(argv)
    if args.subcommand == "doctor":
        return _handle_doctor(args)
    if args.subcommand == "sculta":
        return _run_sculta_eval(args)
    if args.subcommand == "spec":
        extra: list[str] = []
        if args.topic:
            extra.extend(["--topic", args.topic])
        if args.gbnf:
            extra.append("--gbnf")
        return _run_sculta_passthrough("spec", extra)
    if args.subcommand == "inspect":
        return _run_sculta_passthrough("inspect", [args.mesh_path])
    if args.subcommand == "html-viewer":
        return _handle_viewer(args)
    if args.subcommand == "mcp-snippet":
        print(json.dumps(build_mcp_snippets(), indent=2))
        return 0

    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
