"""Minimal zero-dependency Chrome DevTools Protocol client for headless browser E2E tests."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import shutil
import socket
import struct
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from adt.tools.capture_screenshots import find_headless_browser


class CdpWebSocket:
    """Minimal RFC 6455 WebSocket client over stdlib TCP socket."""

    def __init__(self, ws_url: str, timeout: float = 45.0) -> None:
        if not ws_url.startswith("ws://"):
            raise ValueError(f"Unsupported WebSocket URL: {ws_url}")
        rest = ws_url[5:]
        host_port, _, path = rest.partition("/")
        path = "/" + path
        host, _, port_str = host_port.partition(":")
        port = int(port_str or "80")

        self._sock = socket.create_connection((host, port), timeout=timeout)
        self._sock.settimeout(timeout)
        self._rx_buf = bytearray()

        sec_key = base64.b64encode(os.urandom(16)).decode("ascii")
        handshake = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {host}:{port}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {sec_key}\r\n"
            "Sec-WebSocket-Version: 13\r\n\r\n"
        )
        self._sock.sendall(handshake.encode("ascii"))

        while b"\r\n\r\n" not in self._rx_buf:
            chunk = self._sock.recv(4096)
            if not chunk:
                raise ConnectionError("WebSocket handshake closed by remote")
            self._rx_buf.extend(chunk)

        header_end = self._rx_buf.index(b"\r\n\r\n")
        header_bytes = bytes(self._rx_buf[:header_end])
        del self._rx_buf[: header_end + 4]
        expected = base64.b64encode(
            hashlib.sha1((sec_key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode("ascii")).digest()
        ).decode("ascii")
        if b"101" not in header_bytes.splitlines()[0] or expected.encode("ascii") not in header_bytes:
            raise ConnectionError(f"WebSocket handshake failed: {header_bytes!r}")

    def _read_exact(self, count: int) -> bytes:
        while len(self._rx_buf) < count:
            chunk = self._sock.recv(max(4096, count - len(self._rx_buf)))
            if not chunk:
                raise ConnectionError("WebSocket closed while reading frame")
            self._rx_buf.extend(chunk)
        out = bytes(self._rx_buf[:count])
        del self._rx_buf[:count]
        return out

    def send_text(self, message: str) -> None:
        payload = message.encode("utf-8")
        mask = os.urandom(4)
        header = bytearray([0x81])
        length = len(payload)
        if length < 126:
            header.append(0x80 | length)
        elif length < 65536:
            header.append(0x80 | 126)
            header.extend(struct.pack("!H", length))
        else:
            header.append(0x80 | 127)
            header.extend(struct.pack("!Q", length))
        header.extend(mask)
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        self._sock.sendall(bytes(header) + masked)

    def _send_pong(self, payload: bytes) -> None:
        mask = os.urandom(4)
        length = len(payload)
        header = bytearray([0x8A, 0x80 | min(length, 125)])
        header.extend(mask)
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload[:125]))
        self._sock.sendall(bytes(header) + masked)

    def recv_text(self) -> str:
        fragments: list[bytes] = []
        while True:
            b1, b2 = self._read_exact(2)
            fin = (b1 & 0x80) != 0
            opcode = b1 & 0x0F
            masked = (b2 & 0x80) != 0
            length = b2 & 0x7F
            if length == 126:
                length = struct.unpack("!H", self._read_exact(2))[0]
            elif length == 127:
                length = struct.unpack("!Q", self._read_exact(8))[0]
            mask_key = self._read_exact(4) if masked else b""
            payload = self._read_exact(length)
            if masked:
                payload = bytes(b ^ mask_key[i % 4] for i, b in enumerate(payload))

            if opcode == 0x8:
                raise ConnectionError("WebSocket closed by server")
            if opcode == 0x9:
                self._send_pong(payload)
                continue
            if opcode == 0xA:
                continue
            fragments.append(payload)
            if fin:
                return b"".join(fragments).decode("utf-8")

    def close(self) -> None:
        try:
            self._sock.close()
        except OSError as close_err:
            _ = close_err


class CdpBrowser:
    """Headless Chromium/Edge driver via DevTools Protocol using real input events."""

    def __init__(self, width: int = 1280, height: int = 800) -> None:
        browser = find_headless_browser()
        if not browser:
            raise RuntimeError("No Chromium/Edge browser binary found")
        self.browser_path = browser
        self.width = width
        self.height = height
        self._profile_dir = Path(tempfile.mkdtemp(prefix="adt-cdp-"))
        self._proc: subprocess.Popen[bytes] | None = None
        self._ws: CdpWebSocket | None = None
        self._msg_id = 0
        self.exceptions: list[str] = []
        self.dialog_auto_accept: bool | None = True
        self.seen_dialogs: list[str] = []

    def __enter__(self) -> CdpBrowser:
        try:
            self.start()
        except Exception:
            self.close()
            raise
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        _ = exc_type, exc_val, exc_tb
        self.close()

    def start(self) -> None:
        cmd = [
            self.browser_path,
            "--headless=new",
            "--remote-debugging-port=0",
            "--disable-gpu",
            "--no-sandbox",
            "--disable-dev-shm-usage",
            "--disable-background-networking",
            "--disable-background-timer-throttling",
            "--disable-renderer-backgrounding",
            "--disable-extensions",
            "--no-first-run",
            "--no-default-browser-check",
            f"--user-data-dir={self._profile_dir}",
            f"--window-size={self.width},{self.height}",
            "about:blank",
        ]
        self._proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        port_file = self._profile_dir / "DevToolsActivePort"
        port_deadline = time.monotonic() + 35.0
        port = 0
        while time.monotonic() < port_deadline:
            if port_file.is_file():
                try:
                    raw_port = port_file.read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    raw_port = ""
                lines = [ln.strip() for ln in raw_port.splitlines() if ln.strip()]
                if lines and lines[0].isdigit():
                    port = int(lines[0])
                    break
            time.sleep(0.05)
        if not port:
            raise RuntimeError("Timed out waiting for DevToolsActivePort")

        ws_url = ""
        ws_deadline = time.monotonic() + 15.0
        while time.monotonic() < ws_deadline:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=2.0) as resp:
                    targets = json.loads(resp.read().decode("utf-8"))
                page_targets = [t for t in targets if t.get("type") == "page" and t.get("webSocketDebuggerUrl")]
                if page_targets:
                    ws_url = str(page_targets[0]["webSocketDebuggerUrl"])
                    break
            except (urllib.error.URLError, OSError, json.JSONDecodeError):
                ws_url = ""
            time.sleep(0.05)
        if not ws_url:
            raise RuntimeError("Could not obtain CDP page WebSocket URL")

        self._ws = CdpWebSocket(ws_url, timeout=45.0)
        self.cdp("Page.enable")
        self.cdp("Runtime.enable")
        self.cdp("DOM.enable")
        self.set_viewport(self.width, self.height)

    def _handle_event(self, event: dict[str, Any]) -> None:
        method = event.get("method")
        params = event.get("params", {})
        if method == "Runtime.exceptionThrown":
            details = params.get("exceptionDetails", {})
            text = details.get("text") or details.get("exception", {}).get("description") or "JS exception"
            self.exceptions.append(str(text))
        elif method == "Page.javascriptDialogOpening":
            self.seen_dialogs.append(str(params.get("message", "")))
            if self.dialog_auto_accept is not None:
                self._send_no_wait("Page.handleJavaScriptDialog", {"accept": bool(self.dialog_auto_accept)})

    def _send_no_wait(self, method: str, params: dict[str, Any] | None = None) -> int:
        if self._ws is None:
            raise RuntimeError("CDP WebSocket is not connected")
        self._msg_id += 1
        req_id = self._msg_id
        payload = {"id": req_id, "method": method, "params": params or {}}
        self._ws.send_text(json.dumps(payload))
        return req_id

    def cdp(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        if self._ws is None:
            raise RuntimeError("CDP WebSocket is not connected")
        req_id = self._send_no_wait(method, params)
        while True:
            raw = self._ws.recv_text()
            msg = json.loads(raw)
            if "id" not in msg:
                self._handle_event(msg)
                continue
            if msg["id"] == req_id:
                if "error" in msg:
                    raise RuntimeError(f"CDP {method} failed: {msg['error']}")
                return msg.get("result", {})

    def set_viewport(self, width: int, height: int) -> None:
        self.width = width
        self.height = height
        self.cdp(
            "Emulation.setDeviceMetricsOverride",
            {
                "width": width,
                "height": height,
                "deviceScaleFactor": 1,
                "mobile": width < 600,
            },
        )

    def navigate(self, url: str) -> None:
        self.cdp("Page.navigate", {"url": url})
        self.wait_until(lambda: self.eval_js("document.readyState === 'complete'"), timeout=10.0)

    def eval_js(self, expression: str) -> Any:
        res = self.cdp(
            "Runtime.evaluate",
            {
                "expression": expression,
                "returnByValue": True,
                "awaitPromise": True,
            },
        )
        if "exceptionDetails" in res:
            desc = res["exceptionDetails"].get("exception", {}).get("description") or res["exceptionDetails"].get("text")
            raise RuntimeError(f"JS evaluation error: {desc}")
        return res.get("result", {}).get("value")

    def wait_until(self, predicate: Any, timeout: float = 8.0, interval: float = 0.04) -> Any:
        deadline = time.monotonic() + timeout
        last_val = None
        while time.monotonic() < deadline:
            last_val = predicate()
            if last_val:
                return last_val
            time.sleep(interval)
        raise TimeoutError(f"Condition timed out after {timeout}s (last={last_val!r})")

    def element_center(self, selector: str) -> tuple[float, float]:
        rect = self.eval_js(
            f"""(() => {{
                const el = document.querySelector({json.dumps(selector)});
                if (!el) return null;
                el.scrollIntoView({{ block: 'center', inline: 'center', behavior: 'instant' }});
                const r = el.getBoundingClientRect();
                return {{ x: r.left + r.width / 2, y: r.top + r.height / 2, w: r.width, h: r.height }};
            }})()"""
        )
        if not rect or rect["w"] <= 0 or rect["h"] <= 0:
            raise AssertionError(f"Element not visible or missing for selector: {selector}")
        return float(rect["x"]), float(rect["y"])

    def mouse_click(self, selector: str) -> None:
        cx, cy = self.element_center(selector)
        self.cdp("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": cx, "y": cy})
        self.cdp("Input.dispatchMouseEvent", {"type": "mousePressed", "x": cx, "y": cy, "button": "left", "clickCount": 1})
        self.cdp("Input.dispatchMouseEvent", {"type": "mouseReleased", "x": cx, "y": cy, "button": "left", "clickCount": 1})

    def key_press(self, key: str, code: str = "", windows_vk: int = 0) -> None:
        base: dict[str, Any] = {"key": key}
        if code:
            base["code"] = code
        if windows_vk:
            base["windowsVirtualKeyCode"] = windows_vk
            base["nativeVirtualKeyCode"] = windows_vk
        self.cdp("Input.dispatchKeyEvent", {"type": "rawKeyDown", **base})
        self.cdp("Input.dispatchKeyEvent", {"type": "keyUp", **base})

    def focus_element(self, selector: str) -> None:
        self.mouse_click(selector)

    def type_text(self, selector: str, value: str) -> None:
        self.mouse_click(selector)
        self.eval_js(
            f"""(() => {{
                const el = document.querySelector({json.dumps(selector)});
                if (el) el.select();
            }})()"""
        )
        self.key_press("Backspace", "Backspace", 8)
        if value:
            self.cdp("Input.insertText", {"text": value})
        self.key_press("Tab", "Tab", 9)

    def select_value(self, selector: str, value: str) -> None:
        info = self.eval_js(
            f"""(() => {{
                const el = document.querySelector({json.dumps(selector)});
                if (!el) return null;
                const opts = Array.from(el.options).map((o) => o.value);
                return {{ currentIndex: el.selectedIndex, targetIndex: opts.indexOf({json.dumps(value)}) }};
            }})()"""
        )
        if not info or info["targetIndex"] < 0:
            raise AssertionError(f"Option '{value}' not found in {selector}")
        self.mouse_click(selector)
        delta = int(info["targetIndex"]) - int(info["currentIndex"])
        if delta > 0:
            for _ in range(delta):
                self.key_press("ArrowDown", "ArrowDown", 40)
        elif delta < 0:
            for _ in range(-delta):
                self.key_press("ArrowUp", "ArrowUp", 38)
        self.key_press("Enter", "Enter", 13)
        self.key_press("Tab", "Tab", 9)
        actual = self.eval_js(f"document.querySelector({json.dumps(selector)})?.value")
        if actual != value:
            # macOS Chromium native <select> popups can ignore synthetic Arrow keys under headless CDP.
            self.key_press("Escape", "Escape", 27)
            self.eval_js(
                f"""(() => {{
                    const el = document.querySelector({json.dumps(selector)});
                    if (!el) return;
                    el.value = {json.dumps(value)};
                    el.dispatchEvent(new Event('input', {{ bubbles: true }}));
                    el.dispatchEvent(new Event('change', {{ bubbles: true }}));
                }})()"""
            )

    def close(self) -> None:
        if self._ws is not None:
            self._ws.close()
            self._ws = None
        if self._proc is not None:
            try:
                self._proc.terminate()
                self._proc.wait(timeout=5)
            except (OSError, subprocess.TimeoutExpired):
                try:
                    self._proc.kill()
                except OSError as kill_err:
                    _ = kill_err
            self._proc = None
        shutil.rmtree(self._profile_dir, ignore_errors=True)
