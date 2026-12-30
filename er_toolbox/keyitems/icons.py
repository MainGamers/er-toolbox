"""Icon resolver for Elden Ring important items."""

from __future__ import annotations

from ..paths import web_ui_dir
from .catalog import KeyItem

_CATEGORY_FALLBACK = {
    "great_rune": "assets/icon_rune.svg",
    "upgrade": "assets/icon_flask.svg",
    "bell": "assets/icon_bell.svg",
    "key": "assets/icon_key.svg",
    "whetblade": "assets/icon_weapon.svg",
    "tome": "assets/icon_spell.svg",
    "dlc": "assets/icon_tree.svg",
}


def key_icon_src(item: KeyItem) -> str:
    icon_dir = web_ui_dir() / "assets" / "keys"
    for ext in (".png", ".webp", ".svg"):
        candidate = icon_dir / f"{item.category}_{item.item_id}{ext}"
        if candidate.is_file():
            return f"assets/keys/{item.category}_{item.item_id}{ext}"
    return _CATEGORY_FALLBACK.get(item.category, "assets/icon_key.svg")
