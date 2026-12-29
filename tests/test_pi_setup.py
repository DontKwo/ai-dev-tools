"""Pi setup integration tests exercising isolated home directories."""

import json
import os
import shutil
import subprocess
import time
from pathlib import Path

import pytest

from adt.cli.pi import _wrapper, install_pi


def test_profile_setup_scopes_changes_to_pi_and_preserves_preferences(tmp_path: Path) -> None:
    """Repeat setup with custom Pi files and verify other agent profiles by bytes."""
    home = tmp_path / "home"
    agent = home / ".pi" / "agent"
    account = home / ".pi" / "accounts" / "profile"
    second_account = account.with_name("second")
    for directory in (agent, account, second_account):
        directory.mkdir(parents=True)
        (directory / "settings.json").write_text(
            '{"defaultThinkingLevel":"low","theme":"light","extensions":["./custom.ts"]}', encoding="utf-8"
        )
        (directory / "mcp.json").write_text('{"mcpServers":{"custom":{"command":"native"}}}', encoding="utf-8")
        (directory / "keybindings.json").write_text('{"app.clipboard.pasteImage":"ctrl+v","app.exit":"alt+q"}', encoding="utf-8")
    (agent / "APPEND_SYSTEM.md").write_text("My Pi instructions\n", encoding="utf-8")
    outsiders = [home / ".codex" / "config.toml", home / ".gemini" / "settings.json", home / ".claude.json"]
    for path in outsiders:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"User-owned settings")

    install_pi(home, account, profile_only=True)
    install_pi(home, account, profile_only=True)

    assert all(path.read_bytes() == b"User-owned settings" for path in outsiders)
    assert (home / ".pi" / "adt" / "skills" / "continue" / "SKILL.md").is_file()
    extension = home / ".pi" / "adt" / "continue-command.ts"
    assert extension.is_file()
    for directory in (agent, account, second_account):
        config = json.loads((directory / "settings.json").read_text(encoding="utf-8"))
        assert config["defaultThinkingLevel"] == "low"
        assert config["theme"] == "light"
        assert config["quietStartup"] == "header"
        assert config["fullscreenCopyOnSelect"] is False
        assert config["showHardwareCursor"] is True
        assert config["enableSkillCommands"] is True
        assert json.loads((directory / "keybindings.json").read_text(encoding="utf-8")) == {
            "app.clipboard.pasteImage": "ctrl+shift+v", "tui.input.copy": "ctrl+shift+c", "app.message.copy": "ctrl+shift+c",
            "app.exit": "alt+q", "tui.editor.undo": "ctrl+shift+z", "app.suspend": [],
        }
        assert config["skills"] == [str(home / ".pi" / "adt" / "skills")]
        assert config["extensions"] == ["./custom.ts", str(extension)]
        assert set(json.loads((directory / "mcp.json").read_text(encoding="utf-8"))["mcpServers"]) == {"ai-dev-tools", "custom"}
    merged = (agent / "APPEND_SYSTEM.md").read_text(encoding="utf-8")
    assert merged.startswith("My Pi instructions\n")
    assert merged.count("BEGIN AI-DEV-TOOLS PI") == 1


def test_profile_setup_keeps_invalid_config_in_place(tmp_path: Path) -> None:
    """Fail visibly when the existing Pi preferences cannot be parsed."""
    agent = tmp_path / ".pi" / "agent"
    agent.mkdir(parents=True)
    config = agent / "settings.json"
    config.write_text("broken", encoding="utf-8")

    with pytest.raises(ValueError, match="Expecting value"):
        install_pi(tmp_path, agent, profile_only=True)

    assert config.read_text(encoding="utf-8") == "broken"


def test_profile_setup_prunes_stale_temp_adt_paths_and_avoids_shared_collisions(tmp_path: Path) -> None:
    """Prune stale sandbox .pi/adt entries and skip skills already in ~/.agents/skills."""
    home = tmp_path / "home"
    account = home / ".pi" / "accounts" / "profile"
    shared_skill = home / ".agents" / "skills" / "continue"
    shared_skill.mkdir(parents=True)
    (shared_skill / "SKILL.md").write_text("---\nname: continue\ndescription: shared\n---\n", encoding="utf-8")
    account.mkdir(parents=True)
    stale_skill = str(tmp_path / "Temp" / "agent-launcher-agy-O31iBR" / ".pi" / "adt" / "skills")
    stale_ext = str(tmp_path / "Temp" / "agent-launcher-agy-O31iBR" / ".pi" / "adt" / "continue-command.ts")
    (account / "settings.json").write_text(
        json.dumps({"skills": ["./custom-skill", stale_skill], "extensions": ["./custom.ts", stale_ext]}),
        encoding="utf-8",
    )

    install_pi(home, account, profile_only=True)

    config = json.loads((account / "settings.json").read_text(encoding="utf-8"))
    assert stale_skill not in config["skills"]
    assert "./custom-skill" in config["skills"]
    assert str(home / ".pi" / "adt" / "skills") not in config["skills"]
    assert str(home / ".pi" / "adt" / "skills" / "continue") not in config["skills"]
    assert config["extensions"] == ["./custom.ts", str(home / ".pi" / "adt" / "continue-command.ts")]


def test_profile_setup_rejects_sandbox_home(tmp_path: Path) -> None:
    """Refuse to write persistent Pi config when home is an agy sandbox dir."""
    sandbox = tmp_path / "agent-launcher-agy-O31iBR"
    sandbox.mkdir()
    with pytest.raises(ValueError, match="temporary agent-launcher sandbox"):
        install_pi(sandbox, tmp_path / "agent", profile_only=True)


@pytest.mark.skipif(os.name != "nt" or not shutil.which("node"), reason="Requires the Windows batch launcher and Node.js")
def test_windows_wrapper_replacement_during_run_does_not_restart_pi(tmp_path: Path) -> None:
    """The active batch command runs once when setup replaces its wrapper."""
    wrapper = tmp_path / "pi.cmd"
    sentry = tmp_path / "started"
    finish = tmp_path / "finish"
    original = tmp_path / "original.js"
    replacement = tmp_path / "replacement.js"
    original.write_text(
        'const fs = require("node:fs"); fs.writeFileSync(process.argv[4], "started"); '
        'const timer = setInterval(() => { if (fs.existsSync(process.argv[5])) { clearInterval(timer); process.exitCode = 7; } }, 20);',
        encoding="utf-8",
    )
    replacement.write_text("process.exitCode = 42;\n", encoding="utf-8")
    node = shutil.which("node")
    assert node is not None
    _wrapper(wrapper, node, tmp_path, original)
    with subprocess.Popen(["cmd.exe", "/d", "/c", wrapper.name, "-b", sentry.name, finish.name], cwd=tmp_path) as launched:
        try:
            deadline = time.monotonic() + 8
            while not sentry.exists() and launched.poll() is None and time.monotonic() < deadline:
                time.sleep(0.02)
            assert sentry.exists()
            _wrapper(wrapper, node, tmp_path, replacement)
            finish.touch()
            assert launched.wait(timeout=8) == 7
        finally:
            if launched.poll() is None:
                finish.touch()
                launched.wait(timeout=8)

