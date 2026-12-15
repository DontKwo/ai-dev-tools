# Contributing to ai-dev-tools

Thanks for taking the time. Bug reports, fixes, docs and translations are all welcome.

## Ground rules

- Open an issue before a large change so we can agree on the approach.
- One logical change per pull request.
- Add or update tests for behavior you change. Do not delete or weaken existing tests.
- Keep the style of the surrounding code. Functions carry type annotations.

## Set up, test and run

```bash
git clone https://github.com/DontKwo/ai-dev-tools.git
cd ai-dev-tools
uv --version  # install uv from https://docs.astral.sh/uv/ if missing
```

Test, lint, and check links:

```bash
uv run --no-project python -m unittest discover -s tests -t .
uv run --no-project python scripts/ai_linter.py . --level strict --full
uv run --no-project python scripts/link_checker.py .
```

Run from source:

```bash
uv run --no-project python scripts/cli.py --help
uv run --no-project python scripts/setup_gui.py
```

The [Developer Guide](docs/DEVELOPMENT.md) has additional contributor workflows.

## Adding a command, MCP tool or skill

Several tests pin exact counts so that docs cannot drift. When you add one, update:
- `tests/test_mcp_server.py` and `tests/test_packaging_cleanroom.py` (MCP tool count, entry point count)
- `tests/test_shell_and_hooks_posix.py` (launcher count; every launcher needs a `.cmd` twin)
- `.claude-plugin/plugin.json` (skill list) and the counts in `README.md`

## Pull requests

1. Fork, then branch from `main` (`fix/short-name` or `feat/short-name`).
2. Make the change and run the tests and the linter described in the Developer Guide.
3. Open a PR and fill in the template. CI must pass.

## Reporting security issues

Do not open a public issue. See the [Security Policy](SECURITY.md).

## Code of conduct

This project follows the [Contributor Covenant](CODE_OF_CONDUCT.md).

## Related Documentation

- [Project Overview](README.md)
- [Developer Guide](docs/DEVELOPMENT.md)
