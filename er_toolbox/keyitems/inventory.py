"""Scan Elden Ring save character slot for owned key goods."""

from __future__ import annotations

from typing import Dict, Optional

from ..guide.save import ITEM_TYPE_GOODS, collect_owned_ids
from .catalog import all_key_items


def collect_owned_key_goods(plain: bytes) -> Optional[Dict[int, int]]:
    """Return {goods_id: quantity_or_1} for owned key items, or None if slot raw is empty."""
    if not plain:
        return None
    wanted = []
    for item in all_key_items():
        for gid in item.all_ids:
            wanted.append(ITEM_TYPE_GOODS | gid)
    owned_encoded, _ = collect_owned_ids(plain, wanted)
    owned: Dict[int, int] = {}
    for enc in owned_encoded:
        gid = enc & 0x0FFFFFFF
        owned[gid] = 1
    return owned
