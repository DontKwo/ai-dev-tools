# Installation Guide

> **Notice on Standalone Setup Binaries**: Pre-built PyInstaller setup executables (`adt-setup-*.exe`, `.zip`, `.tar.gz`) are omitted from new releases. Installing from PyPI/Git with [`uv`](https://docs.astral.sh/uv/) or running directly from a clone gives you signed release wheels/source archives, SHA-256 checksums, and zero SmartScreen or Gatekeeper bypass prompts.

Install `ai-dev-tools` on Windows, macOS, or Linux in under a minute.

---

## Platform Installation Instructions

### Windows

1. Install [`uv`](UV_INSTALLATION.md) (or Python 3.11+).
2. Install the CLI tools globally from the latest release source or local clone:
   ```powershell
   uv tool install git+https://github.com/DontKwo/ai-dev-tools
   ```
3. Or clone and run directly without modifying your system environment:
   ```powershell
   git clone https://github.com/DontKwo/ai-dev-tools.git
   cd ai-dev-tools
   uv run --no-project python scripts\setup_gui.py
   ```
4. Headless CLI alternative: `uv run --no-project python scripts\configure.py --tools all --scope global`.

### macOS

1. Install [`uv`](UV_INSTALLATION.md) (or Python 3.11+).
2. Install globally with `uv`:
   ```bash
   uv tool install git+https://github.com/DontKwo/ai-dev-tools
   ```
3. Or run from a local clone:
   ```bash
   git clone https://github.com/DontKwo/ai-dev-tools.git
   cd ai-dev-tools
   chmod +x setup.sh && ./setup.sh
   ```

### Linux

1. Install [`uv`](UV_INSTALLATION.md) (or Python 3.11+).
2. Install globally with `uv`:
   ```bash
   uv tool install git+https://github.com/DontKwo/ai-dev-tools
   ```
3. Or run from a local clone:
   ```bash
   git clone https://github.com/DontKwo/ai-dev-tools.git
   cd ai-dev-tools
   chmod +x setup.sh && ./setup.sh
   ```

---

## Verifying Release Artifacts & Checksums

Versioned `v*` releases publish Python source archives (`.tar.gz`), wheels (`.whl`), an SPDX SBOM, `SHA256SUMS.txt`, and GitHub build provenance attestations:

```bash
sha256sum -c SHA256SUMS.txt
gh attestation verify dist/*.whl --owner DontKwo
```

Only download releases from [DontKwo/ai-dev-tools Releases](https://github.com/DontKwo/ai-dev-tools/releases/latest). Inspect third-party forks before trusting instructions or code.

---

## Related Documentation

- [Project Overview](../README.md)
- [User Guide](USER_GUIDE.md)
- [Everyday Quickstart](user/quickstart.md)
- [Developer uv Installation Guide](UV_INSTALLATION.md)
- [Developer Guide](DEVELOPMENT.md)
- [Security Policy](../SECURITY.md)
- [MIT License](../LICENSE)
