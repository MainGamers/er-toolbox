"""Scan Elden Ring save character slot for owned equipment IDs."""

from __future__ import annotations

from typing import Optional, Set, Tuple

from ..guide.save import (
    ITEM_TYPE_ACCESSORY,
    ITEM_TYPE_GOODS,
    ITEM_TYPE_PROTECTOR,
    ITEM_TYPE_WEAPON,
    collect_owned_ids,
)
from .catalog import all_gear_items


def _encoded_id(category: str, item_id: int) -> int:
    if category in {"weapon", "shield", "catalyst"}:
        return ITEM_TYPE_WEAPON | item_id
    if category == "armor":
        return ITEM_TYPE_PROTECTOR | item_id
    if category == "talisman":
        return ITEM_TYPE_ACCESSORY | item_id
    if category == "ash":
        return ITEM_TYPE_GOODS | item_id
    return item_id


def collect_owned_gear(plain: bytes) -> Optional[Tuple[Set[int], Set[int], Set[int], Set[int]]]:
    """Return ``(weapons, armor, talismans, ashes)`` owned param ID sets, or None if unavailable."""
    if not plain:
        return None
    items = all_gear_items()
    wanted = [_encoded_id(it.category, it.item_id) for it in items]
    owned_encoded, _ = collect_owned_ids(plain, wanted)

    weapons: Set[int] = set()
    armor: Set[int] = set()
    talismans: Set[int] = set()
    ashes: Set[int] = set()
    for it in items:
        enc = _encoded_id(it.category, it.item_id)
        if enc not in owned_encoded:
            continue
        if it.category in {"weapon", "shield", "catalyst"}:
            weapons.add(it.item_id)
        elif it.category == "armor":
            armor.add(it.item_id)
        elif it.category == "talisman":
            talismans.add(it.item_id)
        elif it.category == "ash":
            ashes.add(it.item_id)
    return weapons, armor, talismans, ashes
