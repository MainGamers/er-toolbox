"""Icon resolver for Elden Ring equipment items."""

from __future__ import annotations

from ..paths import web_ui_dir
from .catalog import GearItem

_CATEGORY_FALLBACK = {
    "weapon": "assets/icon_weapon.svg",
    "shield": "assets/icon_shield.svg",
    "catalyst": "assets/icon_spell.svg",
    "talisman": "assets/icon_talisman.svg",
    "ash": "assets/icon_ash.svg",
    "armor": "assets/icon_armor.svg",
}


def gear_icon_src(item: GearItem) -> str:
    icon_dir = web_ui_dir() / "assets" / "gear"
    for ext in (".png", ".webp", ".svg"):
        candidate = icon_dir / f"{item.category}_{item.item_id}{ext}"
        if candidate.is_file():
            return f"assets/gear/{item.category}_{item.item_id}{ext}"
    return _CATEGORY_FALLBACK.get(item.category, "assets/icon_weapon.svg")
