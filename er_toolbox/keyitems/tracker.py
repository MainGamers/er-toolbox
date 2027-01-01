"""Build a read-only important-item collection report from the current Elden Ring save."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

from ..guide.flags import read_event_flag
from ..guide.save import CharacterSlot, SaveSelection, select_save
from ..i18n import t
from .catalog import CATEGORY_ORDER, KeyItem, all_key_items, catalog_counts
from .icons import key_icon_src
from .inventory import collect_owned_key_goods


@dataclass
class KeyItemStatus:
    item: KeyItem
    owned: Optional[bool]
    icon: str
    collected: int = 0
    total: int = 1
    quantity: int = 0


@dataclass
class KeyItemReport:
    save_path: Optional[Path]
    character: Optional[CharacterSlot]
    characters: List[CharacterSlot]
    items: List[KeyItemStatus] = field(default_factory=list)
    owned_count: int = 0
    total_count: int = 0
    category_owned: Dict[str, int] = field(default_factory=dict)
    category_total: Dict[str, int] = field(default_factory=dict)
    scan_ok: bool = False


def _status_for(item: KeyItem, owned_goods: Dict[int, int], plain: bytes, blob: Optional[int]) -> KeyItemStatus:
    held = 0
    for goods_id in item.all_ids:
        held = max(held, owned_goods.get(goods_id, 0))
    flags = [read_event_flag(plain, fid, blob) for fid in item.flags]
    total = max(item.total, 1)
    owned = held > 0 or any(flags)
    if not owned and None in flags:
        owned = None
    return KeyItemStatus(
        item=item,
        owned=owned,
        icon=key_icon_src(item),
        collected=1 if owned else 0,
        total=total,
        quantity=held,
    )


def build_key_report(
    save_path: Optional[Path] = None,
    slot_index: Optional[int] = None,
    *,
    selection: Optional[SaveSelection] = None,
) -> KeyItemReport:
    catalog = all_key_items()
    counts = catalog_counts()
    selected = selection or select_save(save_path, slot_index)
    character = selected.character

    owned_goods = collect_owned_key_goods(character.inventory) if character and character.raw else None
    scan_ok = owned_goods is not None
    blob = character.flag_offset if character else None

    statuses: List[KeyItemStatus] = []
    owned_count = 0
    category_owned = {key: 0 for key in CATEGORY_ORDER}
    category_total = {key: int(counts.get(key, 0)) for key in CATEGORY_ORDER}
    for item in catalog:
        if not scan_ok or owned_goods is None or character is None:
            status = KeyItemStatus(item=item, owned=None, icon=key_icon_src(item), total=max(item.total, 1))
        else:
            status = _status_for(item, owned_goods, character.raw, blob)
        if status.owned:
            owned_count += 1
            category_owned[item.category] = category_owned.get(item.category, 0) + 1
        statuses.append(status)

    return KeyItemReport(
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


def format_key_report_text(report: KeyItemReport, *, only_missing: bool = True) -> str:
    lines = [t("keys.cli_title"), ""]
    if report.character:
        lines.append(
            t(
                "keys.cli_char",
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
        mark = t("gear.unknown") if status.owned is None else t("keys.owned" if status.owned else "keys.missing")
        lines.append(f"[{mark}] {status.item.name()} — {status.item.how()}")
    return "\n".join(lines) + "\n"
