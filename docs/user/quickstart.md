# Quickstart Guide for Everyday Users

Get started with AI-Dev-Tools in 3 simple steps without writing code or running terminal commands.

## Step 1: Install as an Isolated Tool

Install `ai-dev-tools` with [`uv`](https://docs.astral.sh/uv/getting-started/installation/) (or `pipx`):

```bash
uv tool install git+https://github.com/DontKwo/ai-dev-tools
```

Check your installation with `adt --help` or review platform details in [Installation Guide](../INSTALLATION.md).

## Step 2: Open the Setup Assistant

1. Run `adt gui` (or `adt detect --diff` followed by `adt apply --detect` from the CLI).
2. The setup assistant window opens displaying your current project folder.
3. Select which AI assistants you use:
   - Claude Code (`CLAUDE.md`)
   - Cursor IDE (`.cursorrules`)
   - Google Antigravity (`AGENTS.md`)
   - Cline / Roo Code (`.clinerules`)
   - GitHub Copilot (`.github/copilot-instructions.md`)
   - Windsurf, Aider, or OpenAI Codex

## Step 3: Click "Apply Changes"

1. Optional: Click **Preview Changes & Safety Check** to review what files will be created.
2. Click **Apply Changes**.
3. A confirmation dialog confirms that your assistants are configured.

You are done. Your AI tools will now adhere to clean coding standards, AST verification, and safety checks.

---

## Related Documentation

- [Project Overview](../../README.md)
- [Desktop Installation Guide](../INSTALLATION.md)
- [YAML Configuration Guide](../power-users/yaml-guide.md)
- [CLI Reference](../power-users/cli-reference.md)
- [Rule Profiles](../power-users/profiles.md)
- [Developer Architecture](../developer/architecture.md)
