"""Drive a real, hidden Windows console to time an interactive `pi -b` session end to end.

Usage: python conwin.py <label> <command line> [--account N] [--select-immediately] [--prompt TEXT]

The child gets its own hidden console. This process attaches to it, reads the visible screen buffer with
ReadConsoleOutputCharacterW and injects key events with WriteConsoleInputW, so no extra tooling is needed.
Stages (ms since CreateProcess):
  picker_first_paint  the account picker is on screen
  picker_all_live     every usage row is live and no field says n/a
  enter_sent          Enter was injected
  pi_header           Pi's own TUI header for the chosen account is on screen
  pi_input_ready      Pi accepted a typed character and echoed it (the editor is interactive)
"""
import ctypes
import json
import os
import re
import subprocess
import sys
import time
from ctypes import wintypes

if sys.platform == "win32":
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
else:
    raise SystemExit("conwin.py requires Windows console APIs.")


class STARTUPINFOW(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("lpReserved", wintypes.LPWSTR), ("lpDesktop", wintypes.LPWSTR),
                ("lpTitle", wintypes.LPWSTR), ("dwX", wintypes.DWORD), ("dwY", wintypes.DWORD),
                ("dwXSize", wintypes.DWORD), ("dwYSize", wintypes.DWORD), ("dwXCountChars", wintypes.DWORD),
                ("dwYCountChars", wintypes.DWORD), ("dwFillAttribute", wintypes.DWORD), ("dwFlags", wintypes.DWORD),
                ("wShowWindow", wintypes.WORD), ("cbReserved2", wintypes.WORD), ("lpReserved2", ctypes.c_void_p),
                ("hStdInput", wintypes.HANDLE), ("hStdOutput", wintypes.HANDLE), ("hStdError", wintypes.HANDLE)]


class PROCESS_INFORMATION(ctypes.Structure):
    _fields_ = [("hProcess", wintypes.HANDLE), ("hThread", wintypes.HANDLE), ("dwProcessId", wintypes.DWORD),
                ("dwThreadId", wintypes.DWORD)]


class COORD(ctypes.Structure):
    _fields_ = [("X", ctypes.c_short), ("Y", ctypes.c_short)]


class SMALL_RECT(ctypes.Structure):
    _fields_ = [("Left", ctypes.c_short), ("Top", ctypes.c_short), ("Right", ctypes.c_short), ("Bottom", ctypes.c_short)]


class CSBI(ctypes.Structure):
    _fields_ = [("dwSize", COORD), ("dwCursorPosition", COORD), ("wAttributes", wintypes.WORD),
                ("srWindow", SMALL_RECT), ("dwMaximumWindowSize", COORD)]


class KEY_EVENT(ctypes.Structure):
    _fields_ = [("bKeyDown", wintypes.BOOL), ("wRepeatCount", wintypes.WORD), ("wVirtualKeyCode", wintypes.WORD),
                ("wVirtualScanCode", wintypes.WORD), ("uChar", wintypes.WCHAR), ("dwControlKeyState", wintypes.DWORD)]


class INPUT_RECORD(ctypes.Structure):
    _fields_ = [("EventType", wintypes.WORD), ("pad", wintypes.WORD), ("Key", KEY_EVENT)]


k32.CreateProcessW.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, ctypes.c_void_p, ctypes.c_void_p, wintypes.BOOL,
                               wintypes.DWORD, ctypes.c_void_p, wintypes.LPCWSTR, ctypes.c_void_p, ctypes.c_void_p]
k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
                            wintypes.DWORD, wintypes.HANDLE]
k32.CreateFileW.restype = wintypes.HANDLE
k32.GetConsoleScreenBufferInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(CSBI)]
k32.ReadConsoleOutputCharacterW.argtypes = [wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, COORD, ctypes.POINTER(wintypes.DWORD)]
k32.WriteConsoleInputW.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
k32.CloseHandle.argtypes = [wintypes.HANDLE]
k32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
k32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
INVALID = wintypes.HANDLE(-1).value


def open_console(name: str) -> int | None:
    handle = k32.CreateFileW(name, 0xC0000000, 3, None, 3, 0, None)
    return None if handle in (INVALID, None) else handle


def read_screen() -> str:
    out = open_console("CONOUT$")
    if out is None:
        return ""
    try:
        info = CSBI()
        k32.GetConsoleScreenBufferInfo(out, ctypes.byref(info))
        width = info.srWindow.Right - info.srWindow.Left + 1
        rows = []
        for row in range(info.srWindow.Top, info.srWindow.Bottom + 1):
            buf = ctypes.create_unicode_buffer(width + 1)
            n = wintypes.DWORD()
            k32.ReadConsoleOutputCharacterW(out, buf, width, COORD(info.srWindow.Left, row), ctypes.byref(n))
            rows.append(buf.value.rstrip())
        return "\n".join(rows)
    finally:
        k32.CloseHandle(out)


def press(text: str) -> None:
    conin = open_console("CONIN$")
    if conin is None:
        return
    try:
        for ch in text:
            vk = 0x0D if ch == "\r" else ord(ch.upper()) if ch.isalnum() else 0x20 if ch == " " else 0
            for down in (True, False):
                record = INPUT_RECORD(1, 0, KEY_EVENT(down, 1, vk, 0, ch, 0))
                done = wintypes.DWORD()
                k32.WriteConsoleInputW(conin, ctypes.byref(record), 1, ctypes.byref(done))
    finally:
        k32.CloseHandle(conin)


def main() -> None:
    label, command = sys.argv[1], sys.argv[2]
    account = sys.argv[sys.argv.index("--account") + 1] if "--account" in sys.argv else "1"
    immediate = "--select-immediately" in sys.argv
    typed = sys.argv[sys.argv.index("--prompt") + 1] if "--prompt" in sys.argv else "z"
    timeout = float(sys.argv[sys.argv.index("--timeout") + 1]) if "--timeout" in sys.argv else 90
    si = STARTUPINFOW()
    si.cb = ctypes.sizeof(si)
    si.dwFlags = 0x1
    si.wShowWindow = 0
    pi = PROCESS_INFORMATION()
    t0 = time.perf_counter()
    cmd = ctypes.create_unicode_buffer(command)
    # Real terminals leave TERM unset; the agent shell exports TERM=dumb, which would force the plain-text picker.
    env = {k: v for k, v in os.environ.items() if k.upper() not in ('TERM', 'NO_COLOR', 'AGENT_LAUNCHER_T0')}
    if '--trace' in sys.argv:
        env['AGENT_LAUNCHER_TRACE'] = sys.argv[sys.argv.index('--trace') + 1]
    block = ctypes.create_unicode_buffer('\0'.join(f'{k}={v}' for k, v in sorted(env.items())) + '\0\0')
    ok = k32.CreateProcessW(None, cmd, None, None, False, 0x410, block, None, ctypes.byref(si), ctypes.byref(pi))
    assert ok, ctypes.get_last_error()
    k32.FreeConsole()
    attached = False
    while time.perf_counter() - t0 < 5 and not attached:
        attached = bool(k32.AttachConsole(pi.dwProcessId))
        if not attached:
            time.sleep(0.002)
    assert attached, ctypes.get_last_error()

    marks: dict[str, float] = {}
    sent = typed_sent = False
    screen = ""
    while (time.perf_counter() - t0) < timeout:
        now = (time.perf_counter() - t0) * 1000
        screen = read_screen()
        if "picker_first_paint" not in marks and "Choose an account" in screen:
            marks["picker_first_paint"] = now
        if "picker_first_paint" in marks and "picker_all_live" not in marks:
            if re.search(r"^[> ]\s*\d+ ", screen, re.M) and not re.search(r"checking|cached|unavailable|n/a", screen):
                marks["picker_all_live"] = now
        if not sent and "picker_first_paint" in marks and (immediate or "picker_all_live" in marks):
            marks["enter_sent"] = now
            if account != "1":
                press(account)
            press("\r")
            sent = True
        if sent and "pi_header" not in marks and "Choose an account" not in screen and re.search(r"Pi\s+/\s+\S", screen):
            marks["pi_header"] = now
            press(typed)
            typed_sent = True
        if typed_sent and "pi_input_ready" not in marks and re.search(rf"(?m)^.*{re.escape(typed)}\s*$", screen.split("Pi  /")[-1] if "Pi  /" in screen else ""):
            marks["pi_input_ready"] = now
            break
        if k32.WaitForSingleObject(pi.hProcess, 0) == 0:
            marks["exited_early"] = now
            break
        time.sleep(0.003)
    result = {"label": label, **{k: round(v) for k, v in marks.items()}}
    if "pi_input_ready" not in marks:
        result["screen_tail"] = screen[-900:]
    print(json.dumps(result))
    if '--graceful' in sys.argv:
        for _ in range(3):
            press('\x03')
            time.sleep(0.25)
        t_exit = time.perf_counter()
        while time.perf_counter() - t_exit < 6 and k32.WaitForSingleObject(pi.hProcess, 0) != 0:
            time.sleep(0.05)
    k32.TerminateProcess(pi.hProcess, 1)
    subprocess.run(["taskkill", "/F", "/T", "/PID", str(pi.dwProcessId)], capture_output=True)


if __name__ == "__main__":
    main()
