"""Lightweight Win32 click-through Mini HUD for Elden Ring in-game tracking."""

from __future__ import annotations

import tkinter as tk
from typing import Callable, Optional

from ..guide.localize import collectible_how, collectible_name, status_guide, status_name
from ..guide.tracker import AchievementStatus, GuideReport
from ..i18n import t
from .win32_overlay import IS_WINDOWS, set_click_through


class MiniHudWindow:
    """Compact always-on-top translucent HUD showing pinned achievement & next steps."""

    def __init__(
        self,
        root: tk.Tk,
        *,
        on_expand: Callable[[], None],
        on_cycle_pinned: Callable[[], None],
    ) -> None:
        self._root = root
        self._on_expand = on_expand
        self._on_cycle_pinned = on_cycle_pinned
        self._click_through = True
        self._dock_side = "right"
        self._alpha = 0.88

        win = tk.Toplevel(root)
        win.withdraw()
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        try:
            win.attributes("-alpha", self._alpha)
        except Exception:
            pass
        win.configure(bg="#110F0B")
        self.win = win

        frame = tk.Frame(win, bg="#16130E", highlightbackground="#B9944B", highlightthickness=1, padx=12, pady=10)
        frame.pack(fill="both", expand=True)

        top = tk.Frame(frame, bg="#16130E")
        top.pack(fill="x")
        self._title_lbl = tk.Label(
            top,
            text="ELDEN RING HUD",
            fg="#E4C178",
            bg="#16130E",
            font=("Segoe UI", 10, "bold"),
            anchor="w",
        )
        self._title_lbl.pack(side="left", fill="x", expand=True)

        self._badge_lbl = tk.Label(
            top,
            text="0/42",
            fg="#F5E6C4",
            bg="#2B2316",
            font=("Segoe UI", 9, "bold"),
            padx=6,
            pady=1,
        )
        self._badge_lbl.pack(side="right")

        self._target_lbl = tk.Label(
            frame,
            text="",
            fg="#F4EAD5",
            bg="#16130E",
            font=("Segoe UI", 9, "bold"),
            anchor="w",
            justify="left",
            wraplength=320,
        )
        self._target_lbl.pack(fill="x", pady=(6, 2))

        self._body_lbl = tk.Label(
            frame,
            text="",
            fg="#C4B69A",
            bg="#16130E",
            font=("Segoe UI", 8),
            anchor="w",
            justify="left",
            wraplength=320,
        )
        self._body_lbl.pack(fill="x", pady=(0, 6))

        self._footer_lbl = tk.Label(
            frame,
            text="F8 展开 · F9 穿透 · F10 切换目标 · F5 刷新",
            fg="#8D7C5E",
            bg="#16130E",
            font=("Segoe UI", 8),
            anchor="w",
        )
        self._footer_lbl.pack(fill="x")

        win.bind("<Double-Button-1>", lambda _e: self._on_expand())
        self._apply_position()

    def _hwnd(self) -> int:
        try:
            return int(self.win.winfo_id())
        except Exception:
            return 0

    def _apply_position(self) -> None:
        self.win.update_idletasks()
        w = max(340, self.win.winfo_reqwidth())
        h = max(110, self.win.winfo_reqheight())
        sw = self.win.winfo_screenwidth()
        margin = 18
        x = (sw - w - margin) if self._dock_side == "right" else margin
        y = margin
        self.win.geometry(f"{w}x{h}+{x}+{y}")

    def show(self) -> None:
        self.win.deiconify()
        self._apply_position()
        if IS_WINDOWS:
            set_click_through(self._hwnd(), self._click_through)

    def hide(self) -> None:
        self.win.withdraw()

    def set_click_through(self, enabled: bool) -> None:
        self._click_through = enabled
        if IS_WINDOWS:
            set_click_through(self._hwnd(), enabled)

    def set_dock_side(self, side: str) -> None:
        self._dock_side = "left" if side == "left" else "right"
        self._apply_position()

    def set_alpha(self, alpha: float) -> None:
        self._alpha = max(0.45, min(1.0, alpha))
        try:
            self.win.attributes("-alpha", self._alpha)
        except Exception:
            pass

    def update_state(self, report: Optional[GuideReport], pinned: Optional[AchievementStatus]) -> None:
        self._footer_lbl.configure(text=t("hud.footer"))
        if report is None:
            self._title_lbl.configure(text=t("app.title"))
            self._badge_lbl.configure(text="0/42")
            self._target_lbl.configure(text=t("hud.no_data"))
            self._body_lbl.configure(text="")
            self._apply_position()
            return

        char_text = report.character.name if report.character else t("cli.no_char")
        self._title_lbl.configure(text=f"ELDEN RING · {char_text}")
        self._badge_lbl.configure(text=f"{report.unlocked_count}/{report.total_count}")

        if pinned is None:
            self._target_lbl.configure(text=t("hud.all_done"))
            self._body_lbl.configure(text="")
        else:
            extra = f" ({pinned.owned_count}/{pinned.total_count})" if pinned.total_count else ""
            self._target_lbl.configure(text=f"★ {status_name(pinned)}{extra}")
            if pinned.missing:
                lines = [
                    f"• {collectible_name(row.item)}：{collectible_how(row.item)[:56]}"
                    for row in pinned.missing[:3]
                ]
                self._body_lbl.configure(text="\n".join(lines))
            else:
                self._body_lbl.configure(text=status_guide(pinned)[:150])
        self._apply_position()
