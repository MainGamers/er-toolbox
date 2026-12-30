"""Localized acquisition tags for Elden Ring equipment items."""

from __future__ import annotations

from typing import List, Sequence

from ..i18n import t

TAG_KEYS = {
    "legendary": "gear.tag_legendary",
    "remembrance": "gear.tag_remembrance",
    "boss": "gear.tag_boss",
    "quest": "gear.tag_quest",
    "npc": "gear.tag_npc",
    "chest": "gear.tag_chest",
    "pickup": "gear.tag_pickup",
    "drop": "gear.tag_drop",
    "missable": "gear.tag_missable",
    "dlc": "gear.tag_dlc",
}


def gear_display_labels(tags: Sequence[str], ng_cycle: int = 0) -> List[str]:
    labels: List[str] = []
    for tag in tags:
        key = TAG_KEYS.get(tag)
        labels.append(t(key) if key else tag)
    if ng_cycle > 0:
        labels.append(t("ng.short_n", n=ng_cycle + 1))
    return labels
