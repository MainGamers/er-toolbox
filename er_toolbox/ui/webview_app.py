"""WebView2 Desktop Shell with Synchronized Win32 Click-Through Mini HUD & Global Hotkeys."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import json
from pathlib import Path
import queue
import threading
import time
import tkinter as tk
from typing import Optional

from .. import __version__
from ..guide.tracker import AchievementStatus, GuideReport
from ..i18n import ensure_initialized, t
from ..paths import app_icon_path, web_ui_dir, webview_data_dir
from .mini_hud import MiniHudWindow
from .web_bridge import ToolboxController, WEB_ALPHAS
from .win32_overlay import (
    DWMWCP_ROUND,
    GWL_EXSTYLE,
    IS_WINDOWS,
    VK_F5,
    VK_F6,
    VK_F7,
    VK_F8,
    VK_F9,
    VK_F10,
    WS_EX_LAYERED,
    activate_window,
    apply_dwm_modern_style,
    enable_dpi_awareness,
    is_key_down,
)

WM_SETICON = 0x0080
ICON_SMALL = 0
ICON_BIG = 1
IMAGE_ICON = 1
LR_LOADFROMFILE = 0x0010
LWA_ALPHA = 0x0002


def _set_win32_icon(hwnd: int, ico_path: Optional[Path]) -> None:
    if not IS_WINDOWS or not hwnd or not ico_path or not ico_path.is_file():
        return
    try:
        user32 = ctypes.windll.user32
        user32.LoadImageW.argtypes = [
            wintypes.HINSTANCE,
            wintypes.LPCWSTR,
            wintypes.UINT,
            ctypes.c_int,
            ctypes.c_int,
            wintypes.UINT,
        ]
        user32.LoadImageW.restype = wintypes.HANDLE
        h_big = user32.LoadImageW(None, str(ico_path), IMAGE_ICON, 48, 48, LR_LOADFROMFILE)
        h_small = user32.LoadImageW(None, str(ico_path), IMAGE_ICON, 16, 16, LR_LOADFROMFILE)
        if h_big:
            user32.SendMessageW(wintypes.HWND(hwnd), WM_SETICON, ICON_BIG, h_big)
        if h_small:
            user32.SendMessageW(wintypes.HWND(hwnd), WM_SETICON, ICON_SMALL, h_small)
    except Exception:
        pass


def _set_win32_alpha(hwnd: int, alpha: float) -> None:
    if not IS_WINDOWS or not hwnd:
        return
    try:
        user32 = ctypes.windll.user32
        get_fn = getattr(user32, "GetWindowLongPtrW", None) or user32.GetWindowLongW
        set_fn = getattr(user32, "SetWindowLongPtrW", None) or user32.SetWindowLongW
        get_fn.argtypes = [wintypes.HWND, ctypes.c_int]
        get_fn.restype = ctypes.c_ssize_t
        set_fn.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
        set_fn.restype = ctypes.c_ssize_t

        ex = int(get_fn(hwnd, GWL_EXSTYLE))
        alpha_byte = max(64, min(255, int(round(alpha * 255))))
        if alpha_byte >= 255:
            if ex & WS_EX_LAYERED:
                user32.SetLayeredWindowAttributes(wintypes.HWND(hwnd), 0, 255, LWA_ALPHA)
                set_fn(hwnd, GWL_EXSTYLE, ex & ~WS_EX_LAYERED)
        else:
            if not (ex & WS_EX_LAYERED):
                set_fn(hwnd, GWL_EXSTYLE, ex | WS_EX_LAYERED)
            user32.SetLayeredWindowAttributes(wintypes.HWND(hwnd), 0, alpha_byte, LWA_ALPHA)
    except Exception:
        pass


def _get_webview_hwnd(window: object, fallback_title: str) -> int:
    if not IS_WINDOWS:
        return 0
    try:
        native = getattr(window, "native", None)
        if native is not None and hasattr(native, "Handle"):
            handle = native.Handle
            return int(handle.ToInt64()) if hasattr(handle, "ToInt64") else int(handle)
    except Exception:
        pass
    try:
        return int(ctypes.windll.user32.FindWindowW(None, fallback_title) or 0)
    except Exception:
        return 0


class _MiniHudThread:
    def __init__(self, *, on_expand, on_cycle_pinned) -> None:
        self._on_expand = on_expand
        self._on_cycle_pinned = on_cycle_pinned
        self._queue: "queue.Queue[tuple]" = queue.Queue()
        self._thread: Optional[threading.Thread] = None
        self._ready = threading.Event()
        self._stopped = threading.Event()

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._run, name="ERMiniHudThread", daemon=True)
        self._thread.start()
        self._ready.wait(timeout=4.0)

    def post(self, cmd: str, *args: object) -> None:
        if not self._stopped.is_set():
            self._queue.put((cmd, args))

    def stop(self) -> None:
        self.post("quit")
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.5)

    def _run(self) -> None:
        try:
            root = tk.Tk()
            root.withdraw()
            hud = MiniHudWindow(root, on_expand=self._on_expand, on_cycle_pinned=self._on_cycle_pinned)
            self._ready.set()

            def _pump() -> None:
                while True:
                    try:
                        cmd, args = self._queue.get_nowait()
                    except queue.Empty:
                        break
                    if cmd == "quit":
                        self._stopped.set()
                        root.quit()
                        return
                    if cmd == "show":
                        hud.show()
                    elif cmd == "hide":
                        hud.hide()
                    elif cmd == "update":
                        hud.update_state(args[0], args[1])  # type: ignore[arg-type]
                    elif cmd == "click_through":
                        hud.set_click_through(bool(args[0]))
                    elif cmd == "dock":
                        hud.set_dock_side(str(args[0]))
                    elif cmd == "alpha":
                        hud.set_alpha(float(args[0]))
                root.after(60, _pump)

            root.after(60, _pump)
            root.mainloop()
        except Exception:
            self._ready.set()


def run_webview_toolbox(
    *,
    start_mini: bool = False,
    initial_tab: str = "overview",
    prefilled_regulation: Optional[Path] = None,
) -> None:
    import webview

    ensure_initialized()
    enable_dpi_awareness()

    window_title = f"{t('app.title')} v{__version__}"
    mini_mode = {"active": start_mini}
    win_ref: dict[str, object] = {"window": None, "hwnd": 0}
    stop_hotkeys = threading.Event()

    def _push_state_to_js(state: dict) -> None:
        w = win_ref.get("window")
        if w is None:
            return
        try:
            payload = json.dumps(state, ensure_ascii=False)
            w.evaluate_js(f"window.__onBackendState && window.__onBackendState({payload});")
        except Exception:
            pass

    def _expand_from_mini() -> None:
        mini_mode["active"] = False
        hud_thread.post("hide")
        w = win_ref.get("window")
        if w is not None:
            try:
                w.show()
                hwnd = int(win_ref.get("hwnd") or 0)
                if hwnd:
                    activate_window(hwnd)
            except Exception:
                pass

    def _toggle_mini() -> None:
        if mini_mode["active"]:
            _expand_from_mini()
        else:
            mini_mode["active"] = True
            w = win_ref.get("window")
            if w is not None:
                try:
                    w.hide()
                except Exception:
                    pass
            hud_thread.post("update", controller.report, controller.pinned_achievement())
            hud_thread.post("show")

    def _on_report_updated(report: Optional[GuideReport], pinned: Optional[AchievementStatus]) -> None:
        hud_thread.post("update", report, pinned)

    def _on_prefs_changed() -> None:
        w = win_ref.get("window")
        hwnd = int(win_ref.get("hwnd") or 0)
        if w is not None:
            try:
                w.on_top = controller.topmost
            except Exception:
                pass
        if hwnd:
            _set_win32_alpha(hwnd, WEB_ALPHAS[controller.alpha_index])
        hud_thread.post("click_through", controller.mini_click_through)
        hud_thread.post("dock", controller.dock_side)
        hud_thread.post("alpha", WEB_ALPHAS[controller.alpha_index])

    def _on_window_action(action: str) -> None:
        w = win_ref.get("window")
        if w is None:
            return
        try:
            if action == "minimize":
                w.minimize()
            elif action == "maximize":
                w.toggle_fullscreen() if False else (w.restore() if getattr(w, "_is_max", False) else w.maximize())
                setattr(w, "_is_max", not getattr(w, "_is_max", False))
            elif action == "close":
                w.destroy()
        except Exception:
            pass

    def _browse_file(title: str, file_types: tuple[str, ...]) -> Optional[str]:
        w = win_ref.get("window")
        if w is None:
            return None
        try:
            res = w.create_file_dialog(webview.OPEN_DIALOG, file_types=file_types)
            if res and len(res) > 0:
                return str(res[0])
        except Exception:
            pass
        return None

    def _browse_folder() -> Optional[str]:
        w = win_ref.get("window")
        if w is None:
            return None
        try:
            res = w.create_file_dialog(webview.FOLDER_DIALOG)
            if res and len(res) > 0:
                return str(res[0])
        except Exception:
            pass
        return None

    hud_thread = _MiniHudThread(
        on_expand=_expand_from_mini,
        on_cycle_pinned=lambda: controller.cycle_pinned(),
    )
    hud_thread.start()

    controller = ToolboxController(
        initial_tab=initial_tab,
        prefilled_regulation=prefilled_regulation,
        on_report_updated=_on_report_updated,
        on_prefs_changed=_on_prefs_changed,
        on_switch_mini=_toggle_mini,
        on_window_action=_on_window_action,
        on_browse_regulation=lambda: _browse_file("regulation.bin", ("Regulation (regulation.bin)", "All files (*.*)")),
        on_browse_save=lambda: _browse_file("ER0000.sl2", ("Elden Ring Save (*.sl2;*.co2)", "All files (*.*)")),
        on_browse_backup_dir=_browse_folder,
    )

    index_html = web_ui_dir() / "index.html"
    window = webview.create_window(
        window_title,
        url=index_html.as_uri(),
        js_api=controller,
        width=1240,
        height=780,
        min_size=(960, 620),
        frameless=True,
        easy_drag=False,
        background_color="#0E0C09",
    )
    win_ref["window"] = window

    def _hotkey_loop() -> None:
        prev = {vk: False for vk in (VK_F5, VK_F6, VK_F7, VK_F8, VK_F9, VK_F10)}
        while not stop_hotkeys.is_set():
            for vk in prev:
                down = is_key_down(vk)
                if down and not prev[vk]:
                    if vk == VK_F5:
                        _push_state_to_js(controller.refresh())
                    elif vk == VK_F6:
                        _push_state_to_js(controller.set_overlay_prefs(topmost=not controller.topmost))
                    elif vk == VK_F7:
                        _push_state_to_js(controller.set_overlay_prefs(alpha_index=controller.alpha_index + 1))
                    elif vk == VK_F8:
                        _toggle_mini()
                    elif vk == VK_F9:
                        _push_state_to_js(
                            controller.set_overlay_prefs(mini_click_through=not controller.mini_click_through)
                        )
                    elif vk == VK_F10:
                        controller.cycle_pinned()
                        _push_state_to_js(controller.get_state())
                prev[vk] = down
            time.sleep(0.08)

    def _on_loaded() -> None:
        hwnd = _get_webview_hwnd(window, window_title)
        win_ref["hwnd"] = hwnd
        if hwnd:
            _set_win32_icon(hwnd, app_icon_path())
            apply_dwm_modern_style(hwnd, corner_pref=DWMWCP_ROUND)
        if start_mini:
            _toggle_mini()
        threading.Thread(target=_hotkey_loop, name="ERHotkeys", daemon=True).start()

    window.events.loaded += _on_loaded
    wv_dir = webview_data_dir()
    wv_dir.mkdir(parents=True, exist_ok=True)
    try:
        webview.start(
            gui="edgechromium" if IS_WINDOWS else None,
            private_mode=True,
            storage_path=str(wv_dir),
            debug=False,
        )
    finally:
        stop_hotkeys.set()
        hud_thread.stop()
    controller._finish_cleanup()
