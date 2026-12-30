"""Unified GUI launcher with Edge WebView2 primary shell and Tkinter fallback."""

from __future__ import annotations

from pathlib import Path
import tkinter as tk
from tkinter import ttk
from typing import Optional

from .. import __version__
from ..guide.tracker import build_report, format_report_text
from ..i18n import ensure_initialized, t
from ..paths import app_icon_path


def _run_legacy_tk(initial_tab: str = "overview") -> None:
    ensure_initialized()
    root = tk.Tk()
    root.title(f"{t('app.title')} v{__version__}")
    root.geometry("920x640")
    root.configure(bg="#110F0B")
    ico = app_icon_path()
    if ico and ico.is_file():
        try:
            root.iconbitmap(str(ico))
        except Exception:
            pass

    header = tk.Label(
        root,
        text=f"{t('app.title')}  v{__version__}  (Tk Fallback · {initial_tab})",
        fg="#E4C178",
        bg="#110F0B",
        font=("Segoe UI", 13, "bold"),
        pady=12,
    )
    header.pack(fill="x")

    text = tk.Text(
        root,
        bg="#181510",
        fg="#EFE5D0",
        insertbackground="#E4C178",
        font=("Consolas", 10),
        relief="flat",
        padx=14,
        pady=12,
    )
    text.pack(fill="both", expand=True, padx=14, pady=(0, 14))

    def _reload() -> None:
        report = build_report()
        text.delete("1.0", "end")
        text.insert("1.0", format_report_text(report, only_missing=False))

    btn = ttk.Button(root, text=t("title.refresh"), command=_reload)
    btn.pack(pady=(0, 12))
    _reload()
    root.mainloop()


def run_toolbox(
    *,
    start_mini: bool = False,
    initial_tab: str = "overview",
    prefilled_regulation: Optional[Path] = None,
    legacy_tk: bool = False,
) -> None:
    ensure_initialized()
    if legacy_tk:
        _run_legacy_tk(initial_tab=initial_tab)
        return
    try:
        import webview  # noqa: F401
    except Exception:
        _run_legacy_tk(initial_tab=initial_tab)
        return

    from .webview_app import run_webview_toolbox

    run_webview_toolbox(
        start_mini=start_mini,
        initial_tab=initial_tab,
        prefilled_regulation=prefilled_regulation,
    )
