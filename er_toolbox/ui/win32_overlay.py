"""Windows DWM, HiDPI, click-through, and borderless fullscreen helpers for Elden Ring."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import re
from typing import Dict, Optional, Tuple

from ..i18n import t

IS_WINDOWS = os.name == "nt"

VK_F5 = 0x74
VK_F6 = 0x75
VK_F7 = 0x76
VK_F8 = 0x77
VK_F9 = 0x78
VK_F10 = 0x79

GWL_STYLE = -16
GWL_EXSTYLE = -20

WS_CAPTION = 0x00C00000
WS_THICKFRAME = 0x00040000
WS_MINIMIZEBOX = 0x00020000
WS_MAXIMIZEBOX = 0x00010000
WS_SYSMENU = 0x00080000
WS_BORDER = 0x00800000
WS_DLGFRAME = 0x00400000
WS_POPUP = 0x80000000

WS_EX_TOPMOST = 0x00000008
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_LAYERED = 0x00080000
WS_EX_NOACTIVATE = 0x08000000

HWND_TOPMOST = -1
HWND_NOTOPMOST = -2
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020
SWP_SHOWWINDOW = 0x0040

SW_RESTORE = 9
MONITOR_DEFAULTTONEAREST = 2

DWMWA_USE_IMMERSIVE_DARK_MODE = 20
DWMWA_WINDOW_CORNER_ROUNDING = 33
DWMWA_BORDER_COLOR = 34
DWMWCP_ROUND = 2


class _RECT(ctypes.Structure):
    _fields_ = [
        ("left", wintypes.LONG),
        ("top", wintypes.LONG),
        ("right", wintypes.LONG),
        ("bottom", wintypes.LONG),
    ]


class _MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", _RECT),
        ("rcWork", _RECT),
        ("dwFlags", wintypes.DWORD),
    ]


def _get_window_long(hwnd: int, index: int) -> int:
    user32 = ctypes.windll.user32
    fn = getattr(user32, "GetWindowLongPtrW", None) or user32.GetWindowLongW
    fn.argtypes = [wintypes.HWND, ctypes.c_int]
    fn.restype = ctypes.c_ssize_t
    return int(fn(hwnd, index))


def _set_window_long(hwnd: int, index: int, value: int) -> int:
    user32 = ctypes.windll.user32
    fn = getattr(user32, "SetWindowLongPtrW", None) or user32.SetWindowLongW
    fn.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
    fn.restype = ctypes.c_ssize_t
    return int(fn(hwnd, index, value))


def enable_dpi_awareness() -> None:
    if not IS_WINDOWS:
        return
    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        return
    except Exception:
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        pass


def apply_dwm_modern_style(hwnd: int, *, corner_pref: int = DWMWCP_ROUND, border_color: int = 0x002F2B24) -> None:
    if not IS_WINDOWS or not hwnd:
        return
    try:
        dwmapi = ctypes.windll.dwmapi
        dark = ctypes.c_int(1)
        dwmapi.DwmSetWindowAttribute(wintypes.HWND(hwnd), DWMWA_USE_IMMERSIVE_DARK_MODE, ctypes.byref(dark), 4)
        cp = ctypes.c_int(corner_pref)
        dwmapi.DwmSetWindowAttribute(wintypes.HWND(hwnd), DWMWA_WINDOW_CORNER_ROUNDING, ctypes.byref(cp), 4)
        bc = ctypes.c_uint32(border_color)
        dwmapi.DwmSetWindowAttribute(wintypes.HWND(hwnd), DWMWA_BORDER_COLOR, ctypes.byref(bc), 4)
    except Exception:
        pass


def is_key_down(vk: int) -> bool:
    if not IS_WINDOWS:
        return False
    try:
        return bool(ctypes.windll.user32.GetAsyncKeyState(vk) & 0x8000)
    except Exception:
        return False


def activate_window(hwnd: int) -> None:
    if not IS_WINDOWS or not hwnd:
        return
    try:
        user32 = ctypes.windll.user32
        user32.ShowWindow(wintypes.HWND(hwnd), SW_RESTORE)
        user32.SetForegroundWindow(wintypes.HWND(hwnd))
    except Exception:
        pass


def set_click_through(hwnd: int, enabled: bool) -> None:
    if not IS_WINDOWS or not hwnd:
        return
    try:
        ex = _get_window_long(hwnd, GWL_EXSTYLE)
        if enabled:
            ex |= WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
        else:
            ex &= ~WS_EX_TRANSPARENT
            ex |= WS_EX_LAYERED | WS_EX_TOOLWINDOW
        _set_window_long(hwnd, GWL_EXSTYLE, ex)
        ctypes.windll.user32.SetWindowPos(
            wintypes.HWND(hwnd),
            HWND_TOPMOST,
            0,
            0,
            0,
            0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_FRAMECHANGED,
        )
    except Exception:
        pass


def get_primary_screen_size() -> Tuple[int, int]:
    if not IS_WINDOWS:
        return 1920, 1080
    try:
        user32 = ctypes.windll.user32
        return int(user32.GetSystemMetrics(0)), int(user32.GetSystemMetrics(1))
    except Exception:
        return 1920, 1080


def find_er_window() -> Optional[int]:
    if not IS_WINDOWS:
        return None
    user32 = ctypes.windll.user32
    for title in ("ELDEN RING™", "ELDEN RING"):
        hwnd = int(user32.FindWindowW(None, title) or 0)
        if hwnd:
            return hwnd
    return None


def er_graphics_config_path() -> Path:
    appdata = os.environ.get("APPDATA")
    base = Path(appdata) if appdata else (Path.home() / "AppData" / "Roaming")
    return base / "EldenRing" / "GraphicsConfig.xml"


def describe_er_overlay_setup() -> Dict[str, object]:
    cfg = er_graphics_config_path()
    mode = "unknown"
    resolution = ""
    if cfg.is_file():
        try:
            text = cfg.read_text(encoding="utf-8", errors="ignore")
            m = re.search(r"<ScreenMode>\s*([^<\s]+)\s*</ScreenMode>", text)
            if m:
                mode = m.group(1).strip()
            rw = re.search(r"<Resolution-BorderlessWidth>\s*(\d+)\s*</Resolution-BorderlessWidth>", text)
            rh = re.search(r"<Resolution-BorderlessHeight>\s*(\d+)\s*</Resolution-BorderlessHeight>", text)
            if rw and rh:
                resolution = f"{rw.group(1)}x{rh.group(1)}"
        except OSError:
            pass
    hwnd = find_er_window()
    return {
        "config_path": str(cfg),
        "config_exists": cfg.is_file(),
        "screen_mode": mode,
        "resolution": resolution,
        "game_window_found": bool(hwnd),
        "is_borderless": mode.upper() == "BORDERLESS",
    }


def configure_er_borderless_graphics_xml() -> Tuple[bool, str]:
    """Set <ScreenMode>BORDERLESS</ScreenMode> in %APPDATA%\\EldenRing\\GraphicsConfig.xml."""
    cfg = er_graphics_config_path()
    if not cfg.is_file():
        return False, t("overlay.no_xml", path=cfg)
    try:
        text = cfg.read_text(encoding="utf-8", errors="ignore")
        w, h = get_primary_screen_size()
        if re.search(r"<ScreenMode>.*?</ScreenMode>", text):
            text = re.sub(r"<ScreenMode>.*?</ScreenMode>", "<ScreenMode>BORDERLESS</ScreenMode>", text)
        if re.search(r"<Resolution-BorderlessWidth>.*?</Resolution-BorderlessWidth>", text):
            text = re.sub(
                r"<Resolution-BorderlessWidth>.*?</Resolution-BorderlessWidth>",
                f"<Resolution-BorderlessWidth>{w}</Resolution-BorderlessWidth>",
                text,
            )
        if re.search(r"<Resolution-BorderlessHeight>.*?</Resolution-BorderlessHeight>", text):
            text = re.sub(
                r"<Resolution-BorderlessHeight>.*?</Resolution-BorderlessHeight>",
                f"<Resolution-BorderlessHeight>{h}</Resolution-BorderlessHeight>",
                text,
            )
        cfg.write_text(text, encoding="utf-8")
        return True, t("overlay.xml_ok", res=f"{w}x{h}")
    except OSError as exc:
        return False, str(exc)


def apply_er_borderless() -> Tuple[bool, str]:
    """Strip window borders from a running Elden Ring window and stretch it to monitor bounds."""
    hwnd = find_er_window()
    if not hwnd:
        return False, t("overlay.no_window")
    try:
        user32 = ctypes.windll.user32
        style = _get_window_long(hwnd, GWL_STYLE)
        style &= ~(WS_CAPTION | WS_THICKFRAME | WS_MINIMIZEBOX | WS_MAXIMIZEBOX | WS_SYSMENU | WS_BORDER | WS_DLGFRAME)
        style |= WS_POPUP
        _set_window_long(hwnd, GWL_STYLE, style)
        w, h = get_primary_screen_size()
        user32.SetWindowPos(
            wintypes.HWND(hwnd),
            HWND_NOTOPMOST,
            0,
            0,
            w,
            h,
            SWP_FRAMECHANGED | SWP_SHOWWINDOW,
        )
        return True, t("overlay.applied", res=f"{w}x{h}")
    except Exception as exc:
        return False, str(exc)


def restore_er_windowed() -> Tuple[bool, str]:
    hwnd = find_er_window()
    if not hwnd:
        return False, t("overlay.no_window")
    try:
        user32 = ctypes.windll.user32
        style = _get_window_long(hwnd, GWL_STYLE)
        style |= WS_CAPTION | WS_THICKFRAME | WS_MINIMIZEBOX | WS_MAXIMIZEBOX | WS_SYSMENU
        style &= ~WS_POPUP
        _set_window_long(hwnd, GWL_STYLE, style)
        user32.SetWindowPos(
            wintypes.HWND(hwnd),
            HWND_NOTOPMOST,
            100,
            80,
            1280,
            720,
            SWP_FRAMECHANGED | SWP_SHOWWINDOW,
        )
        return True, t("overlay.restored")
    except Exception as exc:
        return False, str(exc)
