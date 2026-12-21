"""Clean-room external wheel build, installation, and entrypoint independence tests."""

from __future__ import annotations

import sys

import json
import os
import shutil
import subprocess
import tempfile
import tomllib
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))


class TestPackagingCleanroom(unittest.TestCase):
    """Verify wheel packaging and all 40 entrypoints + MCP server from outside the repo."""

    venv_dir: Path
    bin_dir: Path
    venv_python: Path
    tmp_root: tempfile.TemporaryDirectory[str]
    work_dir: Path

    @classmethod
    def setUpClass(cls) -> None:
        if not shutil.which("uv"):
            raise unittest.SkipTest("uv CLI is required for clean-room wheel build test")
        cls.tmp_root = tempfile.TemporaryDirectory(prefix="adt-cleanroom-")
        base = Path(cls.tmp_root.name)
        dist_dir = base / "dist"
        cls.venv_dir = base / "venv"
        cls.work_dir = base / "unrelated_cwd"
        cls.work_dir.mkdir(parents=True, exist_ok=True)

        build_res = subprocess.run(
            ["uv", "build", "--wheel", "--out-dir", str(dist_dir), str(REPO_ROOT)],
            cwd=str(base),
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        if build_res.returncode != 0:
            cls.tmp_root.cleanup()
            raise AssertionError(f"uv build --wheel failed:\n{build_res.stdout}\n{build_res.stderr}")

        wheels = list(dist_dir.glob("*.whl"))
        if not wheels:
            cls.tmp_root.cleanup()
            raise AssertionError("No wheel produced by uv build --wheel")
        wheel_path = wheels[0]

        venv_res = subprocess.run(
            ["uv", "venv", "--no-project", str(cls.venv_dir)],
            cwd=str(base),
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        if venv_res.returncode != 0:
            cls.tmp_root.cleanup()
            raise AssertionError(f"uv venv failed:\n{venv_res.stdout}\n{venv_res.stderr}")

        cls.bin_dir = cls.venv_dir / ("Scripts" if os.name == "nt" else "bin")
        cls.venv_python = cls.bin_dir / ("python.exe" if os.name == "nt" else "python")

        install_res = subprocess.run(
            ["uv", "pip", "install", "--python", str(cls.venv_python), "--no-deps", str(wheel_path)],
            cwd=str(base),
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        if install_res.returncode != 0:
            cls.tmp_root.cleanup()
            raise AssertionError(f"uv pip install wheel failed:\n{install_res.stdout}\n{install_res.stderr}")

    @classmethod
    def tearDownClass(cls) -> None:
        if hasattr(cls, "tmp_root"):
            cls.tmp_root.cleanup()

    def _clean_env(self) -> dict[str, str]:
        env = dict(os.environ)
        env.pop("PYTHONPATH", None)
        env.pop("AI_DEV_TOOLS_TARGET_ROOT", None)
        env["VIRTUAL_ENV"] = str(self.venv_dir)
        env["PATH"] = f"{self.bin_dir}{os.pathsep}{env.get('PATH', '')}"
        return env

    def _resolve_console_exe(self, name: str) -> Path:
        if os.name == "nt":
            cand = self.bin_dir / f"{name}.exe"
            if cand.is_file():
                return cand
        return self.bin_dir / name

    def test_all_40_entrypoints_help_from_unrelated_cwd(self) -> None:
        """Every [project.scripts] entrypoint must run --help cleanly outside the repo."""
        pyproject = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        script_names = sorted(pyproject["project"]["scripts"].keys())
        self.assertEqual(len(script_names), 42)

        env = self._clean_env()
        for name in script_names:
            exe = self._resolve_console_exe(name)
            self.assertTrue(exe.is_file(), f"Missing installed script entrypoint: {exe}")
            res = subprocess.run(
                [str(exe), "--help"],
                cwd=str(self.work_dir),
                env=env,
                capture_output=True,
                text=True,
                timeout=20,
                check=False,
            )
            self.assertEqual(
                res.returncode,
                0,
                f"Entrypoint {name} --help failed (rc={res.returncode}):\n{res.stdout}\n{res.stderr}",
            )

    def test_installed_resources_and_commands_from_unrelated_cwd(self) -> None:
        """Installed scripts must locate templates, configs, assets, and skills without repo cwd."""
        env = self._clean_env()

        # 1. Setup GUI self-test (loads HTML, CSS, assets, configs)
        adt_exe = self._resolve_console_exe("adt")
        gui_res = subprocess.run(
            [str(adt_exe), "gui", "--self-test"],
            cwd=str(self.work_dir),
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        self.assertEqual(gui_res.returncode, 0, f"adt gui --self-test failed:\n{gui_res.stdout}\n{gui_res.stderr}")

        # 2. Skills discovery (loads skills/ from installed share/ai-dev-tools/skills)
        aiskills_exe = self._resolve_console_exe("aiskills")
        skills_res = subprocess.run(
            [str(aiskills_exe), "list"],
            cwd=str(self.work_dir),
            env=env,
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
        self.assertEqual(skills_res.returncode, 0, skills_res.stderr)
        self.assertIn("Available Skills", skills_res.stdout)
        self.assertIn("tdd", skills_res.stdout)

        # 3. UI/UX design search (loads skills/ui-ux-pro-max/data & impeccable/reference)
        aidesign_exe = self._resolve_console_exe("aidesign")
        design_res = subprocess.run(
            [str(aidesign_exe), "dark"],
            cwd=str(self.work_dir),
            env=env,
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
        self.assertEqual(design_res.returncode, 0, design_res.stderr)
        self.assertIn("design matches", design_res.stdout)
        self.assertIn("Impeccable Steering Verbs", design_res.stdout)

        # 4. Apply config dry-run against a standalone temp workspace (loads templates/ and configs/)
        sample_ws = self.work_dir / "sample_project"
        sample_ws.mkdir(exist_ok=True)
        (sample_ws / ".cursor").mkdir(exist_ok=True)
        apply_res = subprocess.run(
            [str(adt_exe), "apply", "--detect", "--dry-run", "--workspace", str(sample_ws)],
            cwd=str(self.work_dir),
            env=env,
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
        self.assertEqual(apply_res.returncode, 0, f"adt apply failed:\n{apply_res.stdout}\n{apply_res.stderr}")

        # 5. Linter against an external clean file
        sample_py = sample_ws / "hello.py"
        sample_py.write_text('"""Sample module."""\n\ndef add_nums(first: int, second: int) -> int:\n    return first + second\n', encoding="utf-8")
        ailint_exe = self._resolve_console_exe("ailint")
        lint_res = subprocess.run(
            [str(ailint_exe), str(sample_py), "--level", "strict"],
            cwd=str(self.work_dir),
            env=env,
            capture_output=True,
            text=True,
            timeout=25,
            check=False,
        )
        self.assertEqual(lint_res.returncode, 0, f"ailint failed:\n{lint_res.stdout}\n{lint_res.stderr}")
        self.assertIn("None. Lint clean.", lint_res.stdout)

    def test_mcp_server_cleanroom_from_unrelated_cwd(self) -> None:
        """adt.mcp must respond cleanly and legacy `scripts`/`mcp` must stay isolated from site-packages."""
        env = self._clean_env()
        sample_dir = self.work_dir / "mcp_ws"
        sample_dir.mkdir(exist_ok=True)
        (sample_dir / "clean.py").write_text('"""Clean."""\n\ndef ok_fn(count: int) -> int:\n    return count + 1\n', encoding="utf-8")

        iso_res = subprocess.run(
            [str(self.venv_python), "-c", "import importlib.util; assert importlib.util.find_spec('scripts') is None and importlib.util.find_spec('mcp') is None"],
            cwd=str(self.work_dir),
            env=env,
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        self.assertEqual(iso_res.returncode, 0, f"Top-level namespace pollution detected:\n{iso_res.stderr}")

        requests = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "get_codebase_tree", "arguments": {"target": str(sample_dir)}},
            },
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {"name": "run_linter", "arguments": {"target": str(sample_dir), "level": "strict"}},
            },
        ]
        stdin_payload = "\n".join(json.dumps(r) for r in requests) + "\n"
        res = subprocess.run(
            [str(self.venv_python), "-m", "adt.mcp"],
            cwd=str(self.work_dir),
            env=env,
            input=stdin_payload,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        self.assertEqual(res.returncode, 0, f"adt.mcp failed:\n{res.stdout}\n{res.stderr}")
        responses = [json.loads(line) for line in res.stdout.splitlines() if line.strip()]
        self.assertEqual(len(responses), 4, f"Unexpected MCP output:\n{res.stdout}")
        self.assertEqual(responses[0]["result"]["serverInfo"]["name"], "ai-dev-tools-mcp")
        self.assertEqual(len(responses[1]["result"]["tools"]), 44)
        self.assertIn("clean.py", responses[2]["result"]["content"][0]["text"])
        self.assertIn("None. Lint clean.", responses[3]["result"]["content"][0]["text"])


if __name__ == "__main__":
    unittest.main()
