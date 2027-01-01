"""Read-only Elden Ring SL2/CO2 save parser.

Unlike Dark Souls III, Elden Ring PC save files (ER0000.sl2 / ER0000.co2) are
unencrypted BND4 archives where each USER_DATA entry is prefixed by a 16-byte
MD5 digest of the entry body.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import os
from pathlib import Path
import struct
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

from ..i18n import t


class SaveError(ValueError):
    """Raised when an Elden Ring save cannot be parsed."""


SLOT_COUNT = 10
ACCOUNT_INDEX = 10

# USER_DATA010 (account summary) offsets in PC ER0000.sl2
ACCOUNT_ACTIVE_FLAGS_OFFSET = 0x1954
ACCOUNT_SUMMARY_START = 0x195E
ACCOUNT_SUMMARY_STRIDE = 0x24C

# Item type nibbles in Elden Ring item handles / inventory records
ITEM_TYPE_WEAPON = 0x00000000
ITEM_TYPE_PROTECTOR = 0x10000000
ITEM_TYPE_ACCESSORY = 0x20000000
ITEM_TYPE_GOODS = 0x40000000
ITEM_TYPE_ASH_OF_WAR = 0x80000000

# Event flag block size in Elden Ring character slot (1,833,375 bytes)
EVENT_FLAG_BLOCK_SIZE = 0x1BF99F


@dataclass
class CharacterSlot:
    index: int
    occupied: bool
    name: str = ""
    level: int = 0
    runes: int = 0
    play_time_seconds: int = 0
    owned_ids: Set[int] = field(default_factory=set)
    owned_weapon_bases: Set[int] = field(default_factory=set)
    ng_cycle: int = 0
    cleared_current_cycle: bool = False
    raw: bytes = b""
    flag_offset: Optional[int] = None
    inventory: Dict[int, int] = field(default_factory=dict)

    @property
    def souls(self) -> int:
        """Compatibility alias for UI/tests expecting DS3-style currency attribute."""
        return self.runes


@dataclass
class SaveFile:
    path: Path
    slots: List[CharacterSlot]
    mtime: float

    @property
    def occupied_slots(self) -> List[CharacterSlot]:
        return [slot for slot in self.slots if slot.occupied]


def find_save_files() -> List[Path]:
    """Scan %APPDATA%\\EldenRing for ER0000.sl2 (and ER0000.co2) save files."""
    roots: List[Path] = []
    appdata = os.environ.get("APPDATA")
    if appdata:
        roots.append(Path(appdata) / "EldenRing")
    home = Path.home() / "AppData" / "Roaming" / "EldenRing"
    if home not in roots:
        roots.append(home)

    found: List[Path] = []
    seen: Set[str] = set()
    for root in roots:
        if not root.is_dir():
            continue
        for pattern in ("ER0000.sl2", "ER0000.co2"):
            for path in root.rglob(pattern):
                key = str(path.resolve()).lower()
                if key not in seen:
                    seen.add(key)
                    found.append(path)
    found.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return found


def _read_utf16z(buf: bytes, offset: int, max_chars: int = 16) -> str:
    chars: List[str] = []
    for i in range(max_chars):
        pos = offset + i * 2
        if pos + 1 >= len(buf):
            break
        code = buf[pos] | (buf[pos + 1] << 8)
        if code == 0:
            break
        chars.append(chr(code))
    return "".join(chars).strip()


def _parse_bnd4_entries(raw: bytes) -> List[Tuple[str, bytes]]:
    if len(raw) < 0x40 or raw[:4] != b"BND4":
        raise SaveError(t("save.bad_bnd4"))
    file_count = struct.unpack_from("<i", raw, 0x0C)[0]
    header_size = struct.unpack_from("<q", raw, 0x20)[0]
    unicode_names = raw[0x30] != 0
    if file_count not in (11, 12) or header_size not in (32, 36):
        raise SaveError(t("save.bad_count", n=file_count))
    entries: List[Tuple[str, bytes]] = []
    pos = 0x40
    for index in range(file_count):
        if pos + header_size > len(raw):
            raise SaveError(t("save.too_short"))
        size = struct.unpack_from("<q", raw, pos + 8)[0]
        if header_size == 36:
            data_off = struct.unpack_from("<I", raw, pos + 24)[0]
            name_off = struct.unpack_from("<I", raw, pos + 32)[0]
        else:
            data_off = struct.unpack_from("<I", raw, pos + 16)[0]
            name_off = struct.unpack_from("<I", raw, pos + 20)[0]
        if size < 32 or data_off < 0x40 + file_count * header_size or data_off + size > len(raw):
            raise SaveError(t("save.bad_bnd4"))
        if unicode_names:
            name = _read_utf16z(raw, name_off, 32)
        else:
            end = raw.find(b"\x00", name_off)
            if end < 0:
                end = min(len(raw), name_off + 32)
            name = raw[name_off:end].decode("ascii", errors="replace")
        if index <= ACCOUNT_INDEX and name != f"USER_DATA{index:03d}":
            raise SaveError(t("save.bad_bnd4"))
        blob = raw[data_off : data_off + size]
        entries.append((name, blob))
        pos += header_size
    return entries


def verify_and_strip_entry(blob: bytes, *, strict_md5: bool = True) -> bytes:
    """Validate the 16-byte MD5 header of an Elden Ring USER_DATA entry and return payload."""
    if len(blob) < 32:
        raise SaveError(t("save.too_short"))
    md5_expected = blob[:16]
    body = blob[16:]
    if strict_md5 and hashlib.md5(body).digest() != md5_expected:
        raise SaveError(t("save.md5"))
    return body


def normalize_weapon_base_id(item_id: int) -> int:
    """Strip reinforcement (+0..+25) and affinity (+100..+1200) from a weapon param ID."""
    raw = item_id & 0x0FFFFFFF
    return (raw // 10000) * 10000


@dataclass
class SlotData:
    runes: int
    ng_cycle: int
    inventory: Dict[int, int]
    flag_offset: int


def parse_slot(plain: bytes) -> SlotData:
    """沿 PC USER_DATA 的变长段定位背包、仓库、周目与旗标。偏移从校验和之后算起。"""
    def require(valid: bool) -> None:
        if not valid:
            raise SaveError(t("save.bad_bnd4"))

    def u32(offset: int) -> int:
        require(0 <= offset <= len(plain) - 4)
        return struct.unpack_from("<I", plain, offset)[0]

    version = u32(0)
    require(version > 0)
    pos = 0x20
    handles = {}
    for _ in range(0x1400 if version > 81 else 0x13FE):
        handle = u32(pos)
        if handle:
            handles[handle] = u32(pos + 4)
        kind = handle >> 28
        pos += 8 + (13 if kind == 8 else 8 if kind == 9 else 0)

    runes = u32(pos + 0x64)
    # 角色属性、常驻效果和装备槽。装备槽引用持有记录，不重复计数。
    pos += 0x1B0 + 13 * 16 + 3 * 0x58 + 0x1C
    inventory: Dict[int, int] = {}

    def read_inventory(start: int, common: int, keys: int) -> int:
        for capacity in (common, keys):
            count = u32(start)
            start += 4
            end = start + capacity * 12
            require(count <= capacity and end <= len(plain))
            # 记录可能有空洞，计数并非最后一个有效下标。
            for handle, quantity, _ in struct.iter_unpack("<III", memoryview(plain)[start:end]):
                if not quantity:
                    continue
                require(quantity <= 999)
                kind = handle >> 28
                if kind in (10, 11):
                    category = ITEM_TYPE_ACCESSORY if kind == 10 else ITEM_TYPE_GOODS
                    item_id = category | (handle & 0x0FFFFFFF)
                else:
                    item_id = handles.get(handle)
                    if item_id is None:
                        continue
                inventory[item_id] = inventory.get(item_id, 0) + quantity
            start = end
        return start + 8

    pos = read_inventory(pos, 0xA80, 0x180)
    pos += 116 + 140 + 24  # 法术、快捷物品、动作
    pos += 4 + u32(pos) * 8 + 0x27 * 4 + 12
    require(plain[pos + 4:pos + 8] == b"FACE")
    pos = read_inventory(pos + 0x12F, 0x780, 0x80)
    pos += 0x40 * 4
    pos += 4 + u32(pos) * 4 + 0x28  # 已解锁区域和坐骑
    require(pos < len(plain) and plain[pos] <= 1)
    pos += 1 + 0x44  # 控制字节和血迹
    cycle = u32(pos)
    pos += 8
    pos += 8 + u32(pos + 4) + 0x34 + 8 + 7000 * 16  # 菜单、奖杯和道具历史
    tutorial_size, tutorial_count = u32(pos + 4), u32(pos + 8)
    if tutorial_count:
        require(tutorial_size % 4 == 0 and tutorial_count * 4 + 4 <= tutorial_size)
    pos += 8 + (tutorial_size if tutorial_count else 4)
    require(u32(pos + 12) in (0, 8))
    pos += 29
    end = pos + EVENT_FLAG_BLOCK_SIZE
    require(end < len(plain) and plain[end] == 0)
    return SlotData(runes, cycle, inventory, pos)


def match_inventory(inventory: Dict[int, int], wanted: Iterable[int]) -> Tuple[Set[int], Set[int]]:
    requested = set(wanted)
    owned = requested.intersection(inventory)
    bases = set()
    for value in inventory:
        if value & 0xF0000000 == ITEM_TYPE_GOODS:
            # 骨灰强化等级直接累加到基础 ID，其他消耗品不归并。
            raw = value & 0x0FFFFFFF
            if 200000 <= raw < 300000 or 2200000 <= raw < 2300000:
                base = value - raw % 1000
                if raw % 1000 <= 10 and base in requested:
                    owned.add(base)
        if value & 0xF0000000:
            continue
        base = normalize_weapon_base_id(value)
        affinity, level = divmod(value - base, 100)
        if base in requested and affinity <= 13 and level <= 25:
            bases.add(base)
            owned.add(base)
    return owned, bases


def collect_owned_ids(plain: bytes, wanted: Iterable[int]) -> Tuple[Set[int], Set[int]]:
    return match_inventory(parse_slot(plain).inventory, wanted)


def _read_account_summaries(account_plain: bytes) -> List[dict]:
    """Read the 10 character summaries from USER_DATA010."""
    summaries: List[dict] = []
    if len(account_plain) < ACCOUNT_SUMMARY_START + SLOT_COUNT * ACCOUNT_SUMMARY_STRIDE:
        raise SaveError(t("save.too_short"))
    for i in range(SLOT_COUNT):
        active = bool(account_plain[ACCOUNT_ACTIVE_FLAGS_OFFSET + i])
        base = ACCOUNT_SUMMARY_START + i * ACCOUNT_SUMMARY_STRIDE
        name = ""
        level = 0
        play = 0
        if base + 0x34 <= len(account_plain):
            name = _read_utf16z(account_plain, base, 16)
            level = struct.unpack_from("<I", account_plain, base + 0x22)[0]
            play = struct.unpack_from("<I", account_plain, base + 0x26)[0]
            if level > 713:
                # Guard against unaligned/alternative summary layout
                level = 0
        summaries.append(
            {
                "active": active,
                "name": name,
                "level": level,
                "play_time_seconds": play,
            }
        )
    return summaries


def load_save(path: Path, wanted_ids: Optional[Sequence[int]] = None, *, strict_md5: bool = True) -> SaveFile:
    raw = path.read_bytes()
    entries = _parse_bnd4_entries(raw)
    if len(entries) < 11:
        raise SaveError(t("save.missing_slots"))

    account_plain = verify_and_strip_entry(entries[ACCOUNT_INDEX][1], strict_md5=strict_md5)
    summaries = _read_account_summaries(account_plain)
    wanted = list(wanted_ids or [])

    slots: List[CharacterSlot] = []
    for i in range(SLOT_COUNT):
        plain = verify_and_strip_entry(entries[i][1], strict_md5=strict_md5)
        summary = summaries[i] if i < len(summaries) else {}
        name = str(summary.get("name") or "")
        level = int(summary.get("level") or 0)
        play = int(summary.get("play_time_seconds") or 0)
        occupied = bool(summary.get("active"))
        data = parse_slot(plain) if occupied else None
        owned, weapon_bases = match_inventory(data.inventory if data else {}, wanted)
        slots.append(
            CharacterSlot(
                index=i,
                occupied=occupied,
                name=name,
                level=level,
                runes=data.runes if data else 0,
                play_time_seconds=play,
                owned_ids=owned,
                owned_weapon_bases=weapon_bases,
                ng_cycle=data.ng_cycle if data else 0,
                inventory=data.inventory if data else {},
                flag_offset=data.flag_offset if data else None,
                cleared_current_cycle=False,
                raw=plain if occupied else b"",
            )
        )
    return SaveFile(path=path, slots=slots, mtime=path.stat().st_mtime)


@dataclass
class SaveSelection:
    path: Optional[Path]
    characters: List[CharacterSlot]
    character: Optional[CharacterSlot]


def select_save(path: Optional[Path], slot_index: Optional[int],
                wanted_ids: Optional[Sequence[int]] = None) -> SaveSelection:
    """一次刷新只读取一份快照，保证各页面统计同一个角色和周目。"""
    try:
        if path is None:
            path = next(iter(find_save_files()), None)
        slots = load_save(path, wanted_ids).occupied_slots if path else []
    except (OSError, SaveError):
        slots = []
    if slot_index is None:
        selected = max(slots, key=lambda s: (s.level, s.play_time_seconds), default=None)
    else:
        selected = next((s for s in slots if s.index == slot_index), None)
    return SaveSelection(path, slots, selected)
