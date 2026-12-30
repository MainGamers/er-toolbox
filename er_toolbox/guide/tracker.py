"""Combine save scans and Steam achievements into an Elden Ring guide report."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

from ..i18n import t
from .catalog import (
    ACHIEVEMENTS,
    COLLECTIBLES_BY_CATEGORY,
    AchievementDef,
    Collectible,
    all_trackable_ids,
)
from .localize import (
    collectible_how,
    collectible_name,
    report_ng_label,
    status_desc,
    status_guide,
    status_hint,
    status_name,
)
from .save import CharacterSlot, SaveFile, find_save_files, load_save
from .steam import SteamAchievement, SteamError, find_steam_user_stats_path, load_steam_achievements


@dataclass
class CollectibleStatus:
    item: Collectible
    owned: Optional[bool]
    source: str


@dataclass
class AchievementStatus:
    definition: AchievementDef
    steam: Optional[SteamAchievement]
    unlocked: bool
    owned_count: int = 0
    total_count: int = 0
    missing: List[CollectibleStatus] = field(default_factory=list)
    owned: List[CollectibleStatus] = field(default_factory=list)
    hint_zh: str = ""


@dataclass
class GuideReport:
    save_path: Optional[Path]
    character: Optional[CharacterSlot]
    characters: List[CharacterSlot]
    steam_available: bool
    steam_error: str
    achievements: List[AchievementStatus]
    unlocked_count: int
    total_count: int = 42
    steam_stats_path: Optional[Path] = None

    @property
    def ng_label_zh(self) -> str:
        if not self.character:
            return ""
        return report_ng_label(self)

    @property
    def summary_zh(self) -> str:
        name = self.character.name if self.character else t("cli.no_char")
        level = self.character.level if self.character else 0
        ng = f" · {self.ng_label_zh}" if self.character else ""
        return t(
            "cli.summary",
            name=name,
            level=level,
            ng=ng,
            unlocked=self.unlocked_count,
            total=self.total_count,
        )


def _steam_map() -> tuple[Dict[str, SteamAchievement], str]:
    try:
        items = load_steam_achievements()
        return {item.ach_id: item for item in items}, ""
    except (SteamError, OSError) as exc:
        return {}, str(exc)


def _scan_category(slot: Optional[CharacterSlot], category: str) -> List[CollectibleStatus]:
    items = COLLECTIBLES_BY_CATEGORY[category]
    owned_ids = slot.owned_ids if slot else set()
    results: List[CollectibleStatus] = []
    for item in items:
        owned = (item.item_id in owned_ids) if slot is not None else False
        results.append(CollectibleStatus(item, owned, "save"))
    return results


def build_report(
    save_path: Optional[Path] = None,
    slot_index: Optional[int] = None,
) -> GuideReport:
    steam_items, steam_error = _steam_map()
    saves = [save_path] if save_path else find_save_files()
    save: Optional[SaveFile] = None
    if saves and saves[0].is_file():
        try:
            save = load_save(saves[0], all_trackable_ids())
        except Exception:
            save = None

    characters = save.occupied_slots if save else []
    character: Optional[CharacterSlot] = None
    if characters:
        if slot_index is None:
            character = max(characters, key=lambda c: (c.level, c.play_time_seconds))
        else:
            character = next((c for c in characters if c.index == slot_index), characters[0])

    statuses: List[AchievementStatus] = []
    unlocked_count = 0
    for definition in ACHIEVEMENTS:
        steam = steam_items.get(definition.ach_id)
        unlocked = bool(steam and steam.unlocked)
        if unlocked:
            unlocked_count += 1
        status = AchievementStatus(definition, steam, unlocked)
        if definition.collect_category:
            rows = _scan_category(character, definition.collect_category)
            status.owned = [row for row in rows if row.owned]
            status.missing = [row for row in rows if not row.owned]
            status.owned_count = len(status.owned)
            status.total_count = len(rows)
            status.hint_zh = status_hint(status)
        else:
            status.hint_zh = status_guide(status)
        statuses.append(status)

    return GuideReport(
        save_path=save.path if save else None,
        character=character,
        characters=characters,
        steam_available=bool(steam_items),
        steam_error=steam_error,
        achievements=statuses,
        unlocked_count=unlocked_count,
        total_count=len(ACHIEVEMENTS),
        steam_stats_path=find_steam_user_stats_path(),
    )


def format_report_text(report: GuideReport, only_missing: bool = True) -> str:
    lines = [
        t("cli.title"),
        report.summary_zh,
        t("cli.save", path=report.save_path or t("cli.save_missing")),
    ]
    if report.steam_error:
        lines.append(t("cli.steam", error=report.steam_error))
    lines.append("")
    for status in report.achievements:
        mark = t("status.unlocked") if status.unlocked else t("status.locked")
        extra = f"  {status.owned_count}/{status.total_count}" if status.total_count else ""
        if only_missing and status.unlocked and not status.missing:
            continue
        lines.append(f"[{mark}] {status_name(status)}{extra}")
        lines.append(f"    {status_desc(status)}")
        lines.append(f"    {status_hint(status) or status_guide(status)}")
        for row in status.missing:
            lines.append(f"    - {collectible_name(row.item)}：{collectible_how(row.item)}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"
