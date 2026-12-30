"""Build a read-only Elden Ring boss defeat statistics report from the current save."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

from ..guide.flags import find_flag_blob, read_event_flag
from ..guide.save import CharacterSlot, SaveFile, find_save_files, load_save
from ..i18n import t
from .catalog import GROUP_ORDER, BossDef, all_bosses, boss_group_counts


@dataclass
class BossStatus:
    boss: BossDef
    defeated: Optional[bool]


@dataclass
class BossReport:
    save_path: Optional[Path]
    character: Optional[CharacterSlot]
    characters: List[CharacterSlot]
    bosses: List[BossStatus] = field(default_factory=list)
    defeated_count: int = 0
    total_count: int = 0
    group_defeated: Dict[str, int] = field(default_factory=dict)
    group_total: Dict[str, int] = field(default_factory=dict)
    scan_ok: bool = False


def build_boss_report(
    save_path: Optional[Path] = None,
    slot_index: Optional[int] = None,
) -> BossReport:
    catalog = all_bosses()
    group_total = boss_group_counts()

    path = save_path
    if path is None:
        found = find_save_files()
        path = found[0] if found else None

    save: Optional[SaveFile] = None
    if path and path.is_file():
        try:
            save = load_save(path)
        except Exception:
            save = None

    characters = save.occupied_slots if save else []
    character: Optional[CharacterSlot] = None
    if characters:
        if slot_index is not None:
            character = next((c for c in characters if c.index == slot_index), characters[0])
        else:
            character = max(characters, key=lambda c: (c.level, c.play_time_seconds))

    blob = find_flag_blob(character.raw) if (character and character.raw) else None
    scan_ok = blob is not None

    statuses: List[BossStatus] = []
    defeated_count = 0
    group_defeated: Dict[str, int] = {g: 0 for g in GROUP_ORDER}

    for boss in catalog:
        if not scan_ok or character is None:
            defeated: Optional[bool] = None
        else:
            val = read_event_flag(character.raw, boss.flag_id, blob)
            defeated = bool(val) if val is not None else False
        if defeated:
            defeated_count += 1
            group_defeated[boss.group] = group_defeated.get(boss.group, 0) + 1
        statuses.append(BossStatus(boss=boss, defeated=defeated))

    return BossReport(
        save_path=path,
        character=character,
        characters=characters,
        bosses=statuses,
        defeated_count=defeated_count,
        total_count=len(catalog),
        group_defeated=group_defeated,
        group_total=group_total,
        scan_ok=scan_ok,
    )


def format_boss_report_text(report: BossReport, *, only_remaining: bool = False) -> str:
    lines = [t("boss.cli_title"), ""]
    if report.character:
        lines.append(
            t(
                "boss.cli_char",
                name=report.character.name,
                level=report.character.level,
                defeated=report.defeated_count,
                total=report.total_count,
            )
        )
    else:
        lines.append(t("cli.no_char"))
    lines.append("")
    for status in report.bosses:
        if only_remaining and status.defeated:
            continue
        mark = t("boss.defeated") if status.defeated else t("boss.remaining")
        group_label = t(f"boss.group_{status.boss.group}")
        lines.append(f"[{mark}] {status.boss.name()} ({status.boss.area()} · {group_label})")
    return "\n".join(lines) + "\n"
