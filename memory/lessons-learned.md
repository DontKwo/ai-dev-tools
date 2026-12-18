# Lessons Learned

- 2026-12-17: On Windows 11 local shells, PowerShell 5.1 does not support && or || command chaining; quote paths containing spaces and run Python via uv run --no-project.
- 2026-12-17: Desktop local-server wrappers binding random loopback ports break browser origin storage across restarts; bind deterministic loopback ports with fallback lists or persist state to files, and enforce strict Host and Origin checks without wildcard CORS.
- 2026-12-17: Test suites and source launches must isolate home and settings paths via environment variables so real user profiles are never overwritten.
- 2026-12-17: Desktop self-test flags must verify runtime dependencies end to end (GTK/WebKit typelibs on Linux, Whisper/ML runtimes, frontend dist assets) rather than stubbing exit code 0.
- 2026-12-17: Rebuild embedded dist/ bundles and verify count claims directly from code scripts before releasing.
- 2026-12-18: Chromium subpixel rounding on 44px controls triggers intermittent <44px touch-target test flakes, so size interactive targets to at least 46px in CSS (`--ctl-min: 46px`).
- 2026-12-18: `actions/configure-pages@v5` requires `enablement: true` or first-time GitHub Pages deployments fail with 404.
- 2026-12-18: Release jobs conditioned solely on tag refs leave `/releases/latest` stale after `main` merges, and PyInstaller Windows GUIs require `--windowed`, `--icon`, and `CREATE_NO_WINDOW` on child CLI calls to prevent console window flashes.
