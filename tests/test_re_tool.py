"""Tests for reverse-engineering artifact identification and REA toolchain bridge."""

from __future__ import annotations

import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from adt.tools.re_tool import (
    build_rea_mcp_snippet,
    identify_artifact,
    main,
    probe_re_toolchains,
)


class TestReTool(unittest.TestCase):
    """Verify binary format identification, MCP snippets, and CLI subcommands."""

    def test_identify_artifact_formats(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            cases: list[tuple[str, bytes, str]] = [
                ("sample.elf", b"\x7fELF\x02\x01\x01\x00hello_symbol\x00", "ELF executable/shared object"),
                ("sample.exe", b"MZ\x90\x00This program cannot be run", "PE/COFF Windows executable or DLL"),
                ("module.wasm", b"\x00asm\x01\x00\x00\x00exported_fn", "WebAssembly (WASM) module"),
                ("app.apk", b"PK\x03\x04AndroidManifest.xml", "Android APK"),
                ("bundle.asar", b"\x04\x00\x00\x00{\"files\":{}}", "Electron ASAR archive"),
            ]
            for filename, payload, expected_fmt in cases:
                target = root / filename
                target.write_bytes(payload)
                info = identify_artifact(target)
                self.assertEqual(info["format"], expected_fmt)
                self.assertEqual(info["kind"], "file")
                self.assertEqual(info["size_bytes"], len(payload))

            pkg_dir = root / "app_pkg"
            pkg_dir.mkdir()
            (pkg_dir / "package.json").write_text('{"name":"demo"}', encoding="utf-8")
            dir_info = identify_artifact(pkg_dir)
            self.assertEqual(dir_info["kind"], "directory")
            self.assertIn("JavaScript/Node", dir_info["format"])

            with self.assertRaises(FileNotFoundError):
                identify_artifact(root / "missing.bin")

    def test_probe_and_mcp_snippet(self) -> None:
        probe = probe_re_toolchains()
        self.assertIn("rea_ready", probe)
        self.assertIn("binaries", probe)
        snippet = build_rea_mcp_snippet()
        self.assertIn("mcpServers", snippet)
        self.assertIn("rea", snippet["mcpServers"])

    def test_cli_doctor_and_mcp_snippet(self) -> None:
        buf = io.StringIO()
        with patch("sys.stdout", buf):
            rc = main(["doctor", "--json"])
        self.assertEqual(rc, 0)
        parsed = json.loads(buf.getvalue())
        self.assertIn("rea_ready", parsed)

        buf2 = io.StringIO()
        with patch("sys.stdout", buf2):
            rc2 = main(["mcp-snippet"])
        self.assertEqual(rc2, 0)
        parsed2 = json.loads(buf2.getvalue())
        self.assertIn("rea", parsed2["mcpServers"])


if __name__ == "__main__":
    unittest.main()
