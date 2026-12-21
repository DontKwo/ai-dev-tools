"""Tests for scripts/model3d_tool.py, bin/ai3d wrappers, and CLI registration."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

from adt.tools import model3d_tool  # noqa: E402
from adt.cli.main import COMMAND_ALIASES, COMMAND_MAP  # noqa: E402


class TestModel3DTool(unittest.TestCase):
    """Test suite for unified 3D modeling, CAD, and Three.js viewer bridge."""

    def test_cli_registration_and_wrappers_exist(self) -> None:
        self.assertEqual(COMMAND_MAP.get("3d"), "adt.tools.model3d_tool")
        self.assertEqual(COMMAND_ALIASES.get("sculta"), "3d")
        self.assertEqual(COMMAND_ALIASES.get("cad"), "3d")
        self.assertEqual(COMMAND_ALIASES.get("stl"), "3d")
        self.assertEqual(COMMAND_ALIASES.get("threejs"), "3d")
        self.assertTrue((REPO_ROOT / "bin" / "adt").is_file())
        self.assertTrue((REPO_ROOT / "bin" / "adt.cmd").is_file())

    def test_normalize_sculta_source_strips_bom_and_crlf(self) -> None:
        raw = '\ufeffunits("mm")\r\npart = box(10, 10, 5)\r\n'
        cleaned = model3d_tool.normalize_sculta_source(raw)
        self.assertFalse(cleaned.startswith("\ufeff"))
        self.assertNotIn("\r\n", cleaned)
        self.assertIn('units("mm")\npart = box(10, 10, 5)\n', cleaned)

    def test_find_sculta_command_precedence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            fake_bin = Path(tmp_dir) / "sculta"
            fake_bin.write_text("", encoding="utf-8")
            with patch.dict("os.environ", {"SCULTA_BIN": str(fake_bin)}):
                self.assertEqual(model3d_tool.find_sculta_command(), [str(fake_bin)])

        with patch.dict("os.environ", {"SCULTA_BIN": ""}), patch("adt.tools.model3d_tool.shutil.which", side_effect=lambda name: "/usr/bin/sculta" if name == "sculta" else None
        ):
            self.assertEqual(model3d_tool.find_sculta_command(), ["/usr/bin/sculta"])

        with patch.dict("os.environ", {"SCULTA_BIN": ""}), patch("adt.tools.model3d_tool.shutil.which", side_effect=lambda name: "/usr/bin/npx" if name == "npx" else None
        ):
            self.assertEqual(model3d_tool.find_sculta_command(), ["/usr/bin/npx", "-y", "sculta-3d"])

    def test_generate_threejs_viewer_html_for_glb_stl_obj_and_default(self) -> None:
        glb_html = model3d_tool.generate_threejs_viewer_html(
            model_path="models\\flange.glb",
            title='Part <A & B>',
            theme="dark",
        )
        self.assertIn("<!DOCTYPE html>", glb_html)
        self.assertIn("Part &lt;A &amp; B&gt;", glb_html)
        self.assertIn("GLTFLoader.js", glb_html)
        self.assertIn('"models/flange.glb"', glb_html)
        self.assertIn("THREE.Timer", glb_html)
        self.assertIn("THREE.SRGBColorSpace", glb_html)
        self.assertIn("min-height: 44px", glb_html)

        stl_html = model3d_tool.generate_threejs_viewer_html(model_path="part.stl", theme="light")
        self.assertIn("STLLoader.js", stl_html)
        self.assertIn("#f8fafc", stl_html)

        obj_html = model3d_tool.generate_threejs_viewer_html(model_path="part.obj")
        self.assertIn("OBJLoader.js", obj_html)

        default_html = model3d_tool.generate_threejs_viewer_html()
        self.assertIn("BoxGeometry(1, 1, 1)", default_html)

    def test_mcp_snippets_structure(self) -> None:
        with patch("adt.tools.model3d_tool.shutil.which", return_value=None):
            snippets = model3d_tool.build_mcp_snippets()
        self.assertIn("mcpServers", snippets)
        self.assertIn("sculta", snippets["mcpServers"])
        self.assertIn("build123d-mcp", snippets["mcpServers"])
        self.assertEqual(snippets["mcpServers"]["sculta"]["command"], "npx")

    def test_doctor_and_viewer_cli_execution(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            out_html = Path(tmp_dir) / "viewer.html"
            rc = model3d_tool.main(["html-viewer", "--model", "bracket.stl", "--title", "Bracket", "-o", str(out_html)])
            self.assertEqual(rc, 0)
            self.assertTrue(out_html.is_file())
            self.assertIn("STLLoader", out_html.read_text(encoding="utf-8"))

        res = subprocess.run(
            [sys.executable, "-m", "adt.tools.model3d_tool", "doctor", "--json"],
            env={**__import__("os").environ, "PYTHONPATH": str(REPO_ROOT / "src")},
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(res.returncode, 0)
        parsed = json.loads(res.stdout)
        self.assertIn("sculta_ready", parsed)
        self.assertIn("threejs_html_ready", parsed)
        self.assertTrue(parsed["threejs_html_ready"])

    def test_sculta_eval_missing_binary_and_missing_file_errors(self) -> None:
        with patch("adt.tools.model3d_tool.find_sculta_command", return_value=None):
            self.assertEqual(model3d_tool.main(["sculta", "-s", "a = box(1, 1, 1)"]), 1)
        with patch("adt.tools.model3d_tool.find_sculta_command", return_value=["sculta"]):
            self.assertEqual(model3d_tool.main(["sculta", "nonexistent_missing_script.sculta"]), 1)

    def test_sculta_eval_multiple_outputs_dispatches_per_out(self) -> None:
        fake_res = subprocess.CompletedProcess(args=[], returncode=0)
        with patch("adt.tools.model3d_tool.find_sculta_command", return_value=["sculta"]), patch("adt.tools.model3d_tool.subprocess.run", return_value=fake_res
        ) as mock_run:
            rc = model3d_tool.main(
                ["sculta", "-s", "a = box(1,1,1)", "--out", "a.stl", "--out", "a.step", "--render", "a.png"]
            )
        self.assertEqual(rc, 0)
        self.assertEqual(mock_run.call_count, 2)
        first_cmd = mock_run.call_args_list[0][0][0]
        second_cmd = mock_run.call_args_list[1][0][0]
        self.assertIn("a.stl", first_cmd)
        self.assertIn("a.png", first_cmd)
        self.assertIn("a.step", second_cmd)


if __name__ == "__main__":
    unittest.main()
