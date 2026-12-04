"""Unified WebView Setup Assistant and HTTP backend for AI-Dev-Tools."""

from __future__ import annotations

import argparse
import dataclasses
import hmac
import json
import secrets
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

if __package__ in (None, ""):
    _pkg_parent = str(Path(__file__).resolve().parent.parent)
    if _pkg_parent not in sys.path:
        sys.path.insert(0, _pkg_parent)

from scripts.apply_config import (  # noqa: 12
    ConfigExecutionPlan,
    build_plan_from_config,
    detect_workspace_integrations,
    execute_plan,
    format_plan_preview,
    uninstall_configuration,
)
from scripts.capture_screenshots import capture_with_browser, find_headless_browser  # noqa: 12
from scripts.install_hooks import install_hook, uninstall_hook  # noqa: 12
from scripts.paths import get_package_root, get_resource_path, get_scripts_dir  # noqa: 12
from scripts.yaml_utils import load_yaml_file  # noqa: 12

REPO_ROOT = get_package_root()

VALID_PRESETS = frozenset({"full", "strict", "standard", "safe", "minimal"})
VALID_SCOPES = frozenset({"workspace", "global", "both"})
VALID_WRITE_MODES = frozenset({"append", "overwrite", "skip"})
VALID_PROFILES = frozenset({"full", "strict", "standard", "safe", "minimal"})
ALLOWED_TOOL_KEYS = frozenset({"claude", "cursor", "cline", "antigravity", "codex", "windsurf", "copilot", "aider"})
ALLOWED_TARGET_KEYS = frozenset(
    {"claude_md", "agents_md", "cursorrules", "clinerules", "windsurfrules", "aider_conventions", "copilot_instructions"}
)


@dataclasses.dataclass
class SetupGuiModel:
    workspace: str = dataclasses.field(default_factory=lambda: str(Path.cwd()))
    scope: str = "workspace"
    write_mode: str = "append"
    profile_level: str = "strict"
    skip_rules: str = ""
    tools: dict[str, bool] = dataclasses.field(
        default_factory=lambda: {
            "claude": True,
            "cursor": True,
            "cline": True,
            "antigravity": True,
            "codex": True,
            "windsurf": True,
            "copilot": True,
            "aider": True,
        }
    )
    targets: dict[str, bool] = dataclasses.field(
        default_factory=lambda: {
            "claude_md": True,
            "agents_md": True,
            "cursorrules": True,
            "clinerules": True,
            "windsurfrules": True,
            "aider_conventions": True,
            "copilot_instructions": True,
        }
    )
    mcp_enabled: bool = True
    mcp_server_name: str = "ai-dev-tools"
    skills_enabled: bool = True
    skill_bundle: str = "all"
    git_hook_enabled: bool = True
    git_pre_push_enabled: bool = True
    git_hook_command: str = "uv run --no-project python scripts/ai_linter.py . --diff"

    def to_config_dict(self) -> dict[str, Any]:
        parsed_skips: list[int | str] = []
        if self.skip_rules.strip():
            for item in self.skip_rules.split(","):
                cleaned = item.strip()
                if cleaned.isdigit():
                    parsed_skips.append(int(cleaned))
                elif cleaned:
                    parsed_skips.append(cleaned)

        return {
            "version": 1,
            "scope": self.scope,
            "write_mode": self.write_mode,
            "profile": {
                "level": self.profile_level,
                "skip_rules": parsed_skips,
                "description": f"Configured via GUI with {self.profile_level} profile.",
            },
            "tools": dict(self.tools),
            "targets": dict(self.targets),
            "mcp": {"enabled": self.mcp_enabled, "server_name": self.mcp_server_name},
            "skills": {"enabled": self.skills_enabled, "bundle": self.skill_bundle},
            "hooks": {
                "git_pre_commit": self.git_hook_enabled,
                "git_pre_push": self.git_pre_push_enabled,
                "command": self.git_hook_command,
            },
        }

    def load_from_config_dict(self, cfg: dict[str, Any]) -> None:
        if "scope" in cfg:
            self.scope = str(cfg["scope"])
        if "write_mode" in cfg:
            self.write_mode = str(cfg["write_mode"])
        prof = cfg.get("profile", {})
        if isinstance(prof, dict):
            self.profile_level = str(prof.get("level", "strict"))
            skips = prof.get("skip_rules", [])
            if isinstance(skips, list):
                self.skip_rules = ", ".join(str(rule_num) for rule_num in skips)
            elif isinstance(skips, str):
                self.skip_rules = skips
        elif isinstance(prof, str):
            self.profile_level = prof

        for section_name, attr_name in (("tools", "tools"), ("targets", "targets")):
            section = cfg.get(section_name, {})
            if isinstance(section, dict):
                target_map = getattr(self, attr_name)
                for key_name, flag in section.items():
                    target_map[key_name.lower()] = bool(flag)

        mcp_sec = cfg.get("mcp", {})
        if isinstance(mcp_sec, dict):
            self.mcp_enabled = bool(mcp_sec.get("enabled", True))
            self.mcp_server_name = str(mcp_sec.get("server_name", "ai-dev-tools"))

        skills_sec = cfg.get("skills", {})
        if isinstance(skills_sec, dict):
            self.skills_enabled = bool(skills_sec.get("enabled", True))
            raw_bundle = skills_sec.get("bundle", "all")
            self.skill_bundle = "none" if raw_bundle is None else (str(raw_bundle).strip().lower() or "all")

        hooks_sec = cfg.get("hooks", {})
        if isinstance(hooks_sec, dict):
            self.git_hook_enabled = bool(hooks_sec.get("git_pre_commit", True))
            if "git_pre_push" in hooks_sec:
                self.git_pre_push_enabled = bool(hooks_sec["git_pre_push"])
            self.git_hook_command = str(
                hooks_sec.get("command", "uv run --no-project python scripts/ai_linter.py . --diff")
            )

    def load_preset(self, preset_name: str) -> None:
        clean_name = preset_name.strip().lower()
        if clean_name not in VALID_PRESETS:
            raise ValueError(f"Unknown preset '{preset_name}'. Allowed: {sorted(VALID_PRESETS)}")
        preset_file = get_resource_path("configs", f"{clean_name}.yaml")
        if preset_file.is_file():
            self.load_from_config_dict(load_yaml_file(preset_file))

    def calculate_plan(self) -> ConfigExecutionPlan:
        return build_plan_from_config(self.to_config_dict(), Path(self.workspace).expanduser().resolve())

    def auto_detect(self) -> dict[str, str]:
        detection = detect_workspace_integrations(Path(self.workspace).expanduser().resolve())
        detected_names = set(detection["detected_tools"])
        for tool_name in self.tools:
            self.tools[tool_name] = tool_name in detected_names
        return detection["tool_reasons"]

    def to_state_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)

    def update_from_state_dict(self, data: dict[str, Any]) -> None:
        if "workspace" in data:
            self.workspace = str(data["workspace"])
        if "scope" in data and str(data["scope"]).lower() in VALID_SCOPES:
            self.scope = str(data["scope"]).lower()
        if "write_mode" in data and str(data["write_mode"]).lower() in VALID_WRITE_MODES:
            self.write_mode = str(data["write_mode"]).lower()
        if "profile_level" in data and str(data["profile_level"]).lower() in VALID_PROFILES:
            self.profile_level = str(data["profile_level"]).lower()
        if "skip_rules" in data:
            self.skip_rules = str(data["skip_rules"])
        if isinstance(data.get("tools"), dict):
            for key_name, flag in data["tools"].items():
                key_low = str(key_name).lower()
                if key_low in ALLOWED_TOOL_KEYS:
                    self.tools[key_low] = bool(flag)
        if isinstance(data.get("targets"), dict):
            for key_name, flag in data["targets"].items():
                key_low = str(key_name).lower()
                if key_low in ALLOWED_TARGET_KEYS:
                    self.targets[key_low] = bool(flag)
        if "mcp_enabled" in data:
            self.mcp_enabled = bool(data["mcp_enabled"])
        if "mcp_server_name" in data:
            self.mcp_server_name = str(data["mcp_server_name"] or "ai-dev-tools")
        if "skills_enabled" in data:
            self.skills_enabled = bool(data["skills_enabled"])
        if "skill_bundle" in data:
            self.skill_bundle = str(data["skill_bundle"] or "all")
        if "git_hook_enabled" in data:
            self.git_hook_enabled = bool(data["git_hook_enabled"])
        if "git_pre_push_enabled" in data:
            self.git_pre_push_enabled = bool(data["git_pre_push_enabled"])
        if "git_hook_command" in data:
            self.git_hook_command = str(data["git_hook_command"])


class SetupGuiServer:
    """Thread-safe local HTTP server backing the WebView Setup UI."""

    def __init__(self, model: SetupGuiModel | None = None) -> None:
        self.model = model or SetupGuiModel()
        self._lock = threading.Lock()
        self.csrf_token = secrets.token_urlsafe(24)
        self.shutdown_event = threading.Event()
        self.last_heartbeat = time.monotonic()
        self._server = self._build_server()

    def _build_server(self) -> ThreadingHTTPServer:
        parent = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format_str: str, *args: Any) -> None:
                _ = format_str, args

            def _allowed_origins(self) -> set[str]:
                port = parent._server.server_address[1]
                return {f"http://127.0.0.1:{port}", f"http://localhost:{port}"}

            def _drain_request_body(self) -> None:
                raw_len = self.headers.get("Content-Length", "0") or "0"
                try:
                    length = int(raw_len)
                except ValueError:
                    return
                if 0 < length <= 1_048_576:
                    try:
                        self.rfile.read(length)
                    except OSError as drain_err:
                        _ = drain_err

            def _reject_403(self, reason: str) -> bool:
                self._drain_request_body()
                self._send_json(403, {"ok": False, "error": reason})
                return False

            def _check_local_request(self, is_post: bool = False) -> bool:
                port = parent._server.server_address[1]
                host = self.headers.get("Host", "")
                if host and host not in (f"127.0.0.1:{port}", f"localhost:{port}"):
                    return self._reject_403("Invalid Host header")
                if not is_post:
                    return True
                allowed = self._allowed_origins()
                origin = self.headers.get("Origin", "")
                if origin and origin.rstrip("/") not in allowed:
                    return self._reject_403("Cross-origin request rejected")
                referer = self.headers.get("Referer", "")
                if referer:
                    parsed_ref = urllib.parse.urlsplit(referer)
                    ref_origin = f"{parsed_ref.scheme}://{parsed_ref.netloc}"
                    if ref_origin not in allowed:
                        return self._reject_403("Cross-origin referer rejected")
                sent_token = self.headers.get("X-ADT-Token", "")
                if (origin or referer or sent_token) and not hmac.compare_digest(sent_token, parent.csrf_token):
                    return self._reject_403("Invalid or missing CSRF token")
                return True

            def _send(self, code: int, body: bytes, content_type: str) -> None:
                try:
                    self.send_response(code)
                    self.send_header("Content-Type", content_type)
                    self.send_header("Content-Length", str(len(body)))
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    self.wfile.write(body)
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                    return

            def _send_json(self, code: int, payload: dict[str, Any]) -> None:
                self._send(code, json.dumps(payload).encode("utf-8"), "application/json; charset=utf-8")

            def _read_json(self) -> dict[str, Any]:
                ctype = self.headers.get("Content-Type", "")
                if ctype and "application/json" not in ctype.lower():
                    raise ValueError("Content-Type must be application/json")
                raw_len = self.headers.get("Content-Length", "0") or "0"
                try:
                    length = int(raw_len)
                except ValueError as err:
                    raise ValueError(f"Invalid Content-Length header: {raw_len}") from err
                if length < 0 or length > 1_048_576:
                    raise ValueError("Request body size out of bounds")
                raw = self.rfile.read(length) if length > 0 else b"{}"
                try:
                    parsed = json.loads(raw.decode("utf-8") or "{}")
                except (UnicodeDecodeError, json.JSONDecodeError) as err:
                    raise ValueError(f"Malformed JSON payload: {err}") from err
                if not isinstance(parsed, dict):
                    raise ValueError("JSON payload must be an object")
                return parsed

            def do_GET(self) -> None:
                try:
                    if not self._check_local_request(is_post=False):
                        return
                    route = urllib.parse.urlsplit(self.path).path
                    scripts_dir = get_scripts_dir()
                    assets_dir = get_resource_path("assets")
                    if route in ("/", "/index.html"):
                        html_file = scripts_dir / "setup_gui_ui.html"
                        self._send(200, html_file.read_bytes(), "text/html; charset=utf-8")
                        return
                    if route == "/setup_gui_theme.css":
                        css_file = scripts_dir / "setup_gui_theme.css"
                        self._send(200, css_file.read_bytes(), "text/css; charset=utf-8")
                        return
                    if route == "/assets/icon.png" and (assets_dir / "icon.png").is_file():
                        self._send(200, (assets_dir / "icon.png").read_bytes(), "image/png")
                        return
                    if route == "/api/state":
                        with parent._lock:
                            state_dict = parent.model.to_state_dict()
                        self._send_json(200, {"ok": True, "state": state_dict, "token": parent.csrf_token})
                        return
                    self._send_json(404, {"ok": False, "error": "Not found"})
                except Exception as err:
                    self._send_json(500, {"ok": False, "error": f"Internal error: {err}"})

            def do_POST(self) -> None:
                try:
                    if not self._check_local_request(is_post=True):
                        return
                    route = urllib.parse.urlsplit(self.path).path
                    parent.last_heartbeat = time.monotonic()
                    if route == "/api/heartbeat":
                        self._send_json(200, {"ok": True})
                        return
                    if route == "/api/shutdown":
                        parent.shutdown_event.set()
                        self._send_json(200, {"ok": True})
                        return
                    try:
                        data = self._read_json()
                    except ValueError as err:
                        self._send_json(400, {"ok": False, "error": str(err)})
                        return
                    if route == "/api/preset":
                        preset_name = str(data.get("name", "strict")).strip().lower()
                        if preset_name not in VALID_PRESETS:
                            self._send_json(400, {"ok": False, "error": f"Unknown preset '{preset_name}'."})
                            return
                        with parent._lock:
                            if isinstance(data.get("state"), dict):
                                parent.model.update_from_state_dict(data["state"])
                            parent.model.load_preset(preset_name)
                            state_dict = parent.model.to_state_dict()
                        self._send_json(200, {"ok": True, "state": state_dict})
                        return

                    with parent._lock:
                        ws_raw = str(data.get("workspace", parent.model.workspace)).strip()
                        ws_path = Path(ws_raw).expanduser().resolve() if ws_raw else None
                        if ws_path is None or not ws_path.is_dir():
                            self._send_json(
                                400,
                                {"ok": False, "error": f"Target workspace folder does not exist: {ws_raw or '(empty)'}"},
                            )
                            return
                        parent.model.update_from_state_dict(data)
                        try:
                            if route == "/api/detect":
                                reasons = parent.model.auto_detect()
                                summary = ", ".join(reasons.keys()) if reasons else "No existing assistants detected"
                                self._send_json(200, {"ok": True, "state": parent.model.to_state_dict(), "summary": summary})
                                return
                            if route == "/api/preview":
                                plan = parent.model.calculate_plan()
                                self._send_json(200, {"ok": True, "preview": format_plan_preview(plan, show_diff=True)})
                                return
                            if route == "/api/apply":
                                plan = parent.model.calculate_plan()
                                successes, errors = execute_plan(plan, dry_run=False)
                                if parent.model.git_pre_push_enabled:
                                    install_hook(ws_path, action="append", hook_type="pre-push")
                                self._send_json(200, {"ok": errors == 0, "message": f"Applied {successes} item(s), {errors} error(s)."})
                                return
                            if route == "/api/uninstall":
                                successes, errors = uninstall_configuration(ws_path, restore_backups=True, dry_run=False)
                                uninstall_hook(ws_path, hook_type="pre-push")
                                self._send_json(200, {"ok": errors == 0, "message": f"Uninstalled {successes} item(s), {errors} error(s)."})
                                return
                        except (OSError, ValueError, RuntimeError) as err:
                            self._send_json(400, {"ok": False, "error": f"Operation failed: {err}"})
                            return
                    self._send_json(404, {"ok": False, "error": "Unknown API endpoint"})
                except Exception as err:
                    self._send_json(500, {"ok": False, "error": f"Internal error: {err}"})

        return ThreadingHTTPServer(("127.0.0.1", 0), Handler)

    @property
    def url(self) -> str:
        host, port = self._server.server_address[:2]
        return f"http://{host}:{port}/"

    def start(self) -> threading.Thread:
        thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        thread.start()
        return thread

    def stop(self) -> None:
        self._server.shutdown()
        self._server.server_close()


def _install_exception_hook() -> None:
    def _log_exc(exc_type: type[BaseException], exc_val: BaseException, exc_tb: Any) -> None:
        _ = exc_tb
        sys.stderr.write(f"Unhandled GUI exception ({exc_type.__name__}): {exc_val}\n")

    sys.excepthook = _log_exc


def run_self_test() -> int:
    """Verify local server startup, HTML rendering, and preview API cleanly."""
    srv = SetupGuiServer()
    srv.start()
    try:
        with urllib.request.urlopen(srv.url, timeout=5.0) as html_resp:
            html_body = html_resp.read().decode("utf-8")
            if html_resp.status != 200 or "AI-Dev-Tools Setup Assistant" not in html_body:
                return 1
        with urllib.request.urlopen(f"{srv.url}api/state", timeout=5.0) as state_resp:
            state_json = json.loads(state_resp.read().decode("utf-8"))
            if not state_json.get("ok"):
                return 1
        req = urllib.request.Request(
            f"{srv.url}api/preview",
            data=json.dumps(srv.model.to_state_dict()).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5.0) as prev_resp:
            prev_json = json.loads(prev_resp.read().decode("utf-8"))
            if not prev_json.get("ok"):
                return 1
        return 0
    finally:
        srv.stop()


def capture_gui_screenshot(out_png: Path) -> int:
    """Render WebView Setup Assistant headlessly and capture PNG screenshot."""
    srv = SetupGuiServer(SetupGuiModel(workspace="~/projects/my-app"))
    srv.start()
    try:
        success = capture_with_browser(srv.url, out_png, width=1220, height=820, virtual_budget_ms=1500)
        return 0 if success else 1
    finally:
        srv.stop()


def main() -> int:
    _install_exception_hook()
    parser = argparse.ArgumentParser(description="Launch unified WebView AI-Dev-Tools Setup Assistant.")
    parser.add_argument("--self-test", action="store_true", help="Run headless self-test and exit")
    parser.add_argument("--screenshot", type=Path, default=None, help="Capture GUI PNG screenshot to path and exit")
    args = parser.parse_args()

    if args.self_test:
        return run_self_test()
    if args.screenshot is not None:
        return capture_gui_screenshot(args.screenshot)

    srv = SetupGuiServer()
    srv.start()
    browser = find_headless_browser()
    try:
        if browser:
            with tempfile.TemporaryDirectory(prefix="adt-setup-webview-") as profile_dir:
                proc = subprocess.Popen(
                    [browser, f"--app={srv.url}", f"--user-data-dir={profile_dir}", "--window-size=1180,820"]
                )
                while proc.poll() is None and not srv.shutdown_event.is_set():
                    time.sleep(0.3)
        else:
            webbrowser.open(srv.url)
            while not srv.shutdown_event.is_set() and (time.monotonic() - srv.last_heartbeat) < 20.0:
                time.sleep(0.5)
    finally:
        srv.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
