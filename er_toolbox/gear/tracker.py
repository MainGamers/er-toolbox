"""Build a read-only equipment collection report from the current Elden Ring save."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

from ..guide.save import CharacterSlot, SaveSelection, select_save
from ..i18n import t
from .catalog import CATEGORY_ORDER, GearItem, all_gear_items, catalog_counts
from .icons import gear_icon_src
from .inventory import collect_owned_gear
from .tags import gear_display_labels


@dataclass
class GearStatus:
    item: GearItem
    owned: Optional[bool]
    icon: str


@dataclass
class GearReport:
    save_path: Optional[Path]
    character: Optional[CharacterSlot]
    characters: List[CharacterSlot]
    items: List[GearStatus] = field(default_factory=list)
    owned_count: int = 0
    total_count: int = 0
    category_owned: Dict[str, int] = field(default_factory=dict)
    category_total: Dict[str, int] = field(default_factory=dict)
    scan_ok: bool = False


def _owned_for_item(item: GearItem, weapons, armor, talismans, ashes) -> bool:
    if item.category in {"weapon", "shield", "catalyst"}:
        return item.item_id in weapons
    if item.category == "armor":
        return item.item_id in armor
    if item.category == "talisman":
        return item.item_id in talismans
    if item.category == "ash":
        return item.item_id in ashes
    return False


def build_gear_report(
    save_path: Optional[Path] = None,
    slot_index: Optional[int] = None,
    *,
    selection: Optional[SaveSelection] = None,
) -> GearReport:
    catalog = all_gear_items()
    counts = catalog_counts()
    selected = selection or select_save(save_path, slot_index)
    character = selected.character

    owned_sets = collect_owned_gear(character.inventory) if character and character.raw else None
    scan_ok = owned_sets is not None
    weapons, armor, talismans, ashes = owned_sets if owned_sets else (set(), set(), set(), set())

    statuses: List[GearStatus] = []
    owned_count = 0
    category_owned = {key: 0 for key in CATEGORY_ORDER}
    category_total = {key: int(counts.get(key, 0)) for key in CATEGORY_ORDER}
    for item in catalog:
        owned: Optional[bool]
        if not scan_ok:
            owned = None
        else:
            owned = _owned_for_item(item, weapons, armor, talismans, ashes)
        if owned:
            owned_count += 1
            category_owned[item.category] = category_owned.get(item.category, 0) + 1
        statuses.append(GearStatus(item=item, owned=owned, icon=gear_icon_src(item)))

    return GearReport(
        save_path=selected.path,
        character=character,
        characters=selected.characters,
        items=statuses,
        owned_count=owned_count,
        total_count=len(catalog),
        category_owned=category_owned,
        category_total=category_total,
        scan_ok=scan_ok and all(s.owned is not None for s in statuses),
    )


def format_gear_report_text(report: GearReport, *, only_missing: bool = True) -> str:
    lines = [t("gear.cli_title"), ""]
    if report.character:
        lines.append(
            t(
                "gear.cli_char",
                name=report.character.name,
                level=report.character.level,
                owned=report.owned_count,
                total=report.total_count,
            )
        )
    else:
        lines.append(t("cli.no_char"))
    lines.append("")
    for status in report.items:
        if only_missing and status.owned:
            continue
        mark = t("gear.unknown") if status.owned is None else t("gear.owned" if status.owned else "gear.missing")
        tag_text = "/".join(gear_display_labels(status.item.tags, status.item.ng_cycle))
        suffix = f" [{tag_text}]" if tag_text else ""
        lines.append(f"[{mark}] {status.item.name()}{suffix} — {status.item.how()}")
    return "\n".join(lines) + "\n"
