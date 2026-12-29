"""Reverse-engineering toolchain bridge, artifact magic-byte identifier, and REA launcher."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from typing import Any

from adt.utils import IS_WINDOWS, configure_utf8_stdio

configure_utf8_stdio()

_CREATION_FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0) if IS_WINDOWS else 0
_PRINTABLE_ASCII_RE = re.compile(rb"[\x20-\x7e]{5,}")

_MAGIC_SIGNATURES: tuple[tuple[bytes, str], ...] = (
    (b"\x7fELF", "ELF executable/shared object"),
    (b"MZ", "PE/COFF Windows executable or DLL"),
    (b"\xfe\xed\xfa\xce", "Mach-O 32-bit binary"),
    (b"\xce\xfa\xed\xfe", "Mach-O 32-bit reverse-endian binary"),
    (b"\xfe\xed\xfa\xcf", "Mach-O 64-bit binary"),
    (b"\xcf\xfa\xed\xfe", "Mach-O 64-bit reverse-endian binary"),
    (b"\xca\xfe\xba\xbe", "Mach-O Universal Fat binary or Java Class"),
    (b"\x00asm", "WebAssembly (WASM) module"),
    (b"dex\n", "Android Dalvik Executable (DEX)"),
    (b"dey\n", "Android Optimized DEX"),
    (b"PK\x03\x04", "ZIP archive (APK/JAR/VSIX/DOCX/Wheel)"),
    (b"SQLite format 3\x00", "SQLite 3 database"),
    (b"%PDF-", "PDF document"),
)


def find_rea_command() -> list[str] | None:
    """Resolve native `rea` CLI or zero-install `npx -y rea-agents@latest` command."""
    env_bin = os.environ.get("REA_BIN", "").strip()
    if env_bin:
        env_path = Path(env_bin).expanduser()
        if env_path.is_file():
            return [str(env_path)]
    for candidate in ("rea", "rea-agents"):
        found = shutil.which(candidate)
        if found:
            return [found]
    npx_bin = shutil.which("npx")
    if npx_bin:
        return [npx_bin, "-y", "rea-agents@latest"]
    return None


def probe_re_toolchains() -> dict[str, Any]:
    """Detect available reverse-engineering engines and CLI tools without network calls."""
    rea_cmd = find_rea_command()
    tool_names = (
        "rea",
        "rea-agents",
        "npx",
        "node",
        "ghidra",
        "analyzeHeadless",
        "rizin",
        "radare2",
        "r2",
        "frida",
        "jadx",
        "apktool",
        "objdump",
        "llvm-objdump",
        "strings",
        "yara",
        "binwalk",
        "ilspycmd",
    )
    binaries = {name: shutil.which(name) for name in tool_names}
    return {
        "rea_ready": rea_cmd is not None,
        "rea_command": rea_cmd or [],
        "binaries": {k: (str(v) if v else None) for k, v in binaries.items()},
    }


def build_rea_mcp_snippet() -> dict[str, Any]:
    """Return copy-ready MCP configuration snippet for morluto/rea."""
    native_rea = shutil.which("rea")
    entry = (
        {"command": native_rea, "args": ["mcp"]}
        if native_rea
        else {"command": "npx", "args": ["-y", "rea-agents@latest", "mcp"]}
    )
    return {"mcpServers": {"rea": entry}}


def identify_artifact(target: Path, max_strings: int = 12) -> dict[str, Any]:
    """Identify binary or package format from magic bytes and extract sample ASCII strings."""
    resolved = target.expanduser().resolve()
    if not resolved.exists():
        raise FileNotFoundError(f"Target not found: {resolved}")
    if resolved.is_dir():
        pkg_json = resolved / "package.json"
        return {
            "path": str(resolved),
            "kind": "directory",
            "format": "JavaScript/Node package directory" if pkg_json.is_file() else "Directory",
            "size_bytes": 0,
            "sample_strings": [],
        }

    size_bytes = resolved.stat().st_size
    with resolved.open("rb") as fh:
        header = fh.read(65536)

    fmt = "Unknown binary or text artifact"
    if resolved.suffix.lower() == ".asar":
        fmt = "Electron ASAR archive"
    else:
        for magic, label in _MAGIC_SIGNATURES:
            if header.startswith(magic):
                fmt = label
                break

    if fmt == "ZIP archive (APK/JAR/VSIX/DOCX/Wheel)":
        ext_map = {".apk": "Android APK", ".jar": "Java JAR", ".vsix": "VS Code Extension (VSIX)", ".whl": "Python Wheel"}
        fmt = ext_map.get(resolved.suffix.lower(), fmt)

    sample_strings: list[str] = []
    if max_strings > 0:
        for match in _PRINTABLE_ASCII_RE.finditer(header):
            text = match.group(0).decode("ascii", errors="ignore").strip()
            if text and text not in sample_strings:
                sample_strings.append(text[:120])
            if len(sample_strings) >= max_strings:
                break

    return {
        "path": str(resolved),
        "kind": "file",
        "format": fmt,
        "size_bytes": size_bytes,
        "sample_strings": sample_strings,
    }


def run_rea_js_analysis(target: Path, output_json: Path | None = None) -> int:
    """Invoke rea-agents JS/ASAR analyzer safely without shell execution."""
    rea_cmd = find_rea_command()
    if not rea_cmd:
        sys.stderr.write("REA toolchain unavailable: install Node.js/npx or 'rea' CLI first.\n")
        return 1
    resolved = target.expanduser().resolve()
    if not resolved.exists():
        sys.stderr.write(f"Target not found: {resolved}\n")
        return 1

    cmd = [*rea_cmd, "analyze-javascript-application", str(resolved), "--detail", "complete", "--json"]
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=180,
        creationflags=_CREATION_FLAGS,
        check=False,
    )
    if output_json is not None and proc.stdout:
        output_json.parent.mkdir(parents=True, exist_ok=True)
        output_json.write_text(proc.stdout, encoding="utf-8")
        sys.stdout.write(f"Wrote REA JS evidence to {output_json}\n")
    elif proc.stdout:
        sys.stdout.write(proc.stdout)
    if proc.stderr:
        sys.stderr.write(proc.stderr)
    return int(proc.returncode)


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for reverse-engineering inspection and REA integration."""
    parser = argparse.ArgumentParser(description="Reverse-engineering artifact inspector and REA bridge.")
    sub = parser.add_subparsers(dest="cmd")

    doc_p = sub.add_parser("doctor", help="Check installed RE binaries and REA availability")
    doc_p.add_argument("--json", action="store_true", help="Emit JSON report")

    sub.add_parser("mcp-snippet", help="Print copy-ready MCP config for morluto/rea")

    id_p = sub.add_parser("identify", help="Identify artifact format via magic bytes and preview strings")
    id_p.add_argument("target", type=Path, help="Path to binary, archive, or package directory")
    id_p.add_argument("--max-strings", type=int, default=12)
    id_p.add_argument("--json", action="store_true", help="Emit JSON output")

    js_p = sub.add_parser("analyze-js", help="Analyze ASAR or JavaScript tree via rea-agents")
    js_p.add_argument("target", type=Path, help="Path to ASAR file or extracted JS directory")
    js_p.add_argument("-o", "--output", type=Path, default=None, help="Optional JSON evidence output path")

    args = parser.parse_args(argv)
    if args.cmd == "doctor":
        report = probe_re_toolchains()
        if args.json:
            sys.stdout.write(json.dumps(report, indent=2) + "\n")
        else:
            sys.stdout.write(f"REA ready: {'yes' if report['rea_ready'] else 'no'}\n")
            found = [f"{k}={v}" for k, v in report["binaries"].items() if v]
            sys.stdout.write("Detected tools: " + (", ".join(found) if found else "none") + "\n")
        return 0
    if args.cmd == "mcp-snippet":
        sys.stdout.write(json.dumps(build_rea_mcp_snippet(), indent=2) + "\n")
        return 0
    if args.cmd == "identify":
        try:
            info = identify_artifact(args.target, max_strings=args.max_strings)
        except FileNotFoundError as err:
            sys.stderr.write(f"Error: {err}\n")
            return 1
        if args.json:
            sys.stdout.write(json.dumps(info, indent=2) + "\n")
        else:
            sys.stdout.write(f"Path: {info['path']}\nFormat: {info['format']}\nSize: {info['size_bytes']} bytes\n")
            if info["sample_strings"]:
                sys.stdout.write("Sample strings:\n")
                for s in info["sample_strings"]:
                    sys.stdout.write(f"  - {s}\n")
        return 0
    if args.cmd == "analyze-js":
        return run_rea_js_analysis(args.target, output_json=args.output)

    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
