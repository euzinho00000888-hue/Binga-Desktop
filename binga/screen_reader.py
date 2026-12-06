"""Equivalente desktop do ScreenReaderService: le a janela ativa pra Binga comentar.

- Windows: titulo + app e, se `uiautomation` estiver instalado, o texto visivel
  (ignora campos de senha e de digitacao).
- Linux (xdotool) / macOS (osascript): titulo + app.
Ignora o proprio app, gerenciadores de senha e janelas de banco.
"""
from __future__ import annotations

import os
import subprocess
import sys
import time

try:
    import psutil
except Exception:  # pragma: no cover
    psutil = None

IS_WIN = sys.platform.startswith("win")
IS_MAC = sys.platform == "darwin"

IGNORE_PROCS = {"explorer.exe", "searchhost.exe", "searchapp.exe", "lockapp.exe",
                "shellexperiencehost.exe", "textinputhost.exe", "startmenuexperiencehost.exe",
                "applicationframehost.exe"}
SENSITIVE_WORDS = ("keepass", "bitwarden", "1password", "lastpass", "dashlane", "enpass",
                   "senha", "password", "banco", "bank", "nubank", "bradesco", "itau", "itaú",
                   "santander", "caixa econ", "inter ", "paypal", "carteira", "wallet")


class Snap:
    def __init__(self, app, title, text, has_text):
        self.app = app
        self.title = title
        self.text = text
        self.has_text = has_text


def _uia_ok() -> bool:
    if not IS_WIN:
        return False
    try:
        import uiautomation  # noqa: F401
        return True
    except Exception:
        return False


def describe() -> str:
    if IS_WIN:
        return ("Lê o texto visível da janela ativa (uiautomation)." if _uia_ok()
                else "Lê só o título da janela ativa. Pra ler o texto também: pip install uiautomation")
    if IS_MAC or sys.platform.startswith("linux"):
        return "Lê só o título e o nome do app da janela ativa."
    return "Leitura de janela indisponível neste sistema."


def user_active(max_idle_s: int = 180) -> bool:
    """True se o usuario mexeu no PC recentemente (so Windows; nos outros assume que sim)."""
    if not IS_WIN:
        return True
    try:
        import ctypes
        from ctypes import wintypes

        class LASTINPUTINFO(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]

        info = LASTINPUTINFO()
        info.cbSize = ctypes.sizeof(LASTINPUTINFO)
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
            return True
        idle_ms = ctypes.windll.kernel32.GetTickCount() - info.dwTime
        return idle_ms < max_idle_s * 1000
    except Exception:
        return True


def _active_windows():
    import ctypes
    from ctypes import wintypes
    u = ctypes.windll.user32
    hwnd = u.GetForegroundWindow()
    if not hwnd:
        return None
    n = u.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    u.GetWindowTextW(hwnd, buf, n + 1)
    pid = wintypes.DWORD()
    u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if pid.value == os.getpid():
        return None
    name = ""
    if psutil:
        try:
            name = psutil.Process(pid.value).name()
        except Exception:
            pass
    return hwnd, buf.value, name


def _uia_text(hwnd) -> str:
    import uiautomation as auto
    root = auto.ControlFromHandle(hwnd)
    out, seen, count = [], set(), [0]
    t0 = time.monotonic()

    def walk(c, depth):
        if count[0] > 350 or sum(len(x) for x in out) > 1600 or depth > 25 or time.monotonic() - t0 > 2.0:
            return
        count[0] += 1
        try:
            if c.IsOffscreen:
                return
            if getattr(c, "IsPassword", False):
                return
            if c.ControlTypeName not in ("EditControl", "ComboBoxControl"):
                s = (c.Name or "").strip()
                if 2 <= len(s) <= 200 and s not in seen:
                    seen.add(s)
                    out.append(s)
            for ch in c.GetChildren():
                walk(ch, depth + 1)
        except Exception:
            return

    walk(root, 0)
    return " | ".join(out)


def _active_linux():
    try:
        title = subprocess.check_output(["xdotool", "getactivewindow", "getwindowname"],
                                        timeout=2, stderr=subprocess.DEVNULL).decode().strip()
        pid = subprocess.check_output(["xdotool", "getactivewindow", "getwindowpid"],
                                      timeout=2, stderr=subprocess.DEVNULL).decode().strip()
        name = psutil.Process(int(pid)).name() if (psutil and pid.isdigit()) else ""
        if pid.isdigit() and int(pid) == os.getpid():
            return None
        return title, name
    except Exception:
        return None


def _active_mac():
    script = ('tell application "System Events"\n'
              'set p to first application process whose frontmost is true\n'
              'set n to name of p\n'
              'try\nset t to name of front window of p\non error\nset t to ""\nend try\n'
              'return n & "|||" & t\nend tell')
    try:
        out = subprocess.check_output(["osascript", "-e", script], timeout=3,
                                      stderr=subprocess.DEVNULL).decode().strip()
        name, _, title = out.partition("|||")
        return title, name
    except Exception:
        return None


def snapshot():
    """Snap da janela ativa, ou None (nao deu / app ignorado). Pode demorar: chame numa thread."""
    try:
        text, has_text = "", False
        if IS_WIN:
            r = _active_windows()
            if not r:
                return None
            hwnd, title, name = r
            if name.lower() in IGNORE_PROCS:
                return None
            if _uia_ok():
                try:
                    text = _uia_text(hwnd)
                    has_text = len(text) > 0
                except Exception:
                    text = ""
        elif IS_MAC:
            r = _active_mac()
            if not r:
                return None
            title, name = r
        else:
            r = _active_linux()
            if not r:
                return None
            title, name = r
        if not (title or name):
            return None
        low = (title + " " + name).lower()
        if any(w in low for w in SENSITIVE_WORDS):
            return None
        label = os.path.splitext(name)[0] if name else (title or "app")
        full = ("Janela: %s" % title if title else "")
        if text:
            full += (" | " if full else "") + text
        return Snap(label, title, full[:1700], has_text)
    except Exception:
        return None
