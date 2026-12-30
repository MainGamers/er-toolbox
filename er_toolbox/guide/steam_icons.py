"""Bundled achievement icon resolver for Elden Ring Achievement Toolbox."""

from __future__ import annotations

from pathlib import Path
from typing import Dict, Optional

from ..paths import web_ui_dir
from .catalog import ACHIEVEMENTS

FALLBACK_ICON = "assets/icon_trophy.svg"


def bundled_achievement_icon_dir() -> Path:
    return web_ui_dir() / "assets" / "achievements"


def bundled_achievement_icons_ready() -> bool:
    icon_dir = bundled_achievement_icon_dir()
    if not icon_dir.is_dir():
        return False
    for ach in ACHIEVEMENTS:
        if (icon_dir / f"{ach.ach_id}.jpg").is_file() or (icon_dir / f"{ach.ach_id}.png").is_file():
            continue
        return False
    return True


def load_achievement_icon_sources() -> Dict[str, Dict[str, str]]:
    """Return {ach_id: {'unlocked': src, 'locked': src}} using bundled icons with SVG fallback."""
    icon_dir = bundled_achievement_icon_dir()
    locked_default = (
        "assets/achievements/locked.jpg"
        if (icon_dir / "locked.jpg").is_file()
        else FALLBACK_ICON
    )
    result: Dict[str, Dict[str, str]] = {}
    for ach in ACHIEVEMENTS:
        unlocked_src = FALLBACK_ICON
        for ext in (".jpg", ".png", ".webp", ".svg"):
            if (icon_dir / f"{ach.ach_id}{ext}").is_file():
                unlocked_src = f"assets/achievements/{ach.ach_id}{ext}"
                break
        result[ach.ach_id] = {
            "unlocked": unlocked_src,
            "locked": locked_default,
        }
    return result
