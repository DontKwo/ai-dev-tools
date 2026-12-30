"""Shared utility functions for scripts."""
from __future__ import annotations

import os
import platform
import re
import sys
from pathlib import Path

IS_WINDOWS = platform.system() == "Windows"

if not IS_WINDOWS:
    import pwd
else:
    pwd = None  # type: ignore[assignment]


def configure_utf8_stdio() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, OSError, ValueError):
            return


def _is_launcher_sandbox(path: Path) -> bool:
    agy_home = os.environ.get("AGENT_LAUNCHER_AGY_HOME")
    if agy_home and str(path) == agy_home:
        return True
    return path.name.startswith("agent-launcher-agy-")


def _real_home_fallback() -> Path | None:
    explicit = os.environ.get("ADT_USER_HOME")
    if explicit:
        explicit_path = Path(explicit)
        if not _is_launcher_sandbox(explicit_path):
            return explicit_path
    shared = os.environ.get("AGENT_LAUNCHER_SHARED_DIR")
    if shared:
        shared_path = Path(shared)
        if shared_path.parent.name == ".pi":
            return shared_path.parent.parent
    pi_dir = os.environ.get("PI_CODING_AGENT_DIR")
    if pi_dir:
        for parent in Path(pi_dir).parents:
            if parent.name == ".pi":
                return parent.parent
    if IS_WINDOWS:
        drive, home_path = os.environ.get("HOMEDRIVE", ""), os.environ.get("HOMEPATH", "")
        if drive and home_path:
            candidate = Path(f"{drive}{home_path}")
            if not _is_launcher_sandbox(candidate):
                return candidate
        return None
    if pwd is not None:
        try:
            return Path(pwd.getpwuid(os.getuid()).pw_dir)
        except (KeyError, AttributeError):
            return None
    return None


def get_user_home() -> Path:
    env_key = "USERPROFILE" if IS_WINDOWS else "HOME"
    candidate = Path(os.environ.get(env_key, Path.home()))
    if _is_launcher_sandbox(candidate):
        real_home = _real_home_fallback()
        if real_home is not None:
            return real_home
    return candidate


def format_command_path(path: Path) -> str:
    home = get_user_home()
    home_str = str(home)
    path_str = str(path)
    raw_resolved = str(path.resolve()) if path.exists() else path_str
    if home_str and home_str not in ("/", "\\", "."):
        try:
            rel = path.resolve().relative_to(home.resolve())
            env_prefix = "%USERPROFILE%" if IS_WINDOWS else "$HOME"
            path_str = f"{env_prefix}{os.sep}{rel}" if str(rel) != "." else env_prefix
        except (ValueError, OSError):
            path_str = str(path)
    if " " in path_str or " " in raw_resolved or " " in str(path):
        return f'"{path_str}"'
    return path_str


def _extract_brace_block(content: str, start_idx: int) -> str:
    depth = 0
    for idx in range(start_idx, len(content)):
        char = content[idx]
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return content[start_idx : idx + 1]
    return content[start_idx:]


def detect_android_release_issues(repo_root: Path) -> list[tuple[Path, int, str]]:
    """Detect Android release signing or manifest cleartext security misconfigurations."""
    issues: list[tuple[Path, int, str]] = []
    android_dir = repo_root / "android"
    if not android_dir.is_dir():
        return issues

    for gradle_file in (android_dir / "app" / "build.gradle", android_dir / "app" / "build.gradle.kts"):
        if not gradle_file.is_file():
            continue
        try:
            content = gradle_file.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for match in re.finditer(r"\brelease\s*\{", content):
            block_start = match.end() - 1
            block = _extract_brace_block(content, block_start)
            debug_offset = block.find("signingConfigs.debug")
            if debug_offset != -1:
                lineno = content[: block_start + debug_offset].count("\n") + 1
                issues.append(
                    (gradle_file, lineno, "android/app/build.gradle uses signingConfigs.debug in release buildType")
                )

    for manifest_file in android_dir.rglob("AndroidManifest.xml"):
        try:
            content = manifest_file.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        cleartext_match = re.search(r'android:usesCleartextTraffic\s*=\s*["\']true["\']', content)
        if cleartext_match:
            lineno = content[: cleartext_match.start()].count("\n") + 1
            issues.append(
                (manifest_file, lineno, 'AndroidManifest.xml enables android:usesCleartextTraffic="true"')
            )

    return issues
