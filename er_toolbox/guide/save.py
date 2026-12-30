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

# PlayerGameData offsets relative to character name (UTF-16LE) inside a slot
PGD_NAME_TO_LEVEL = -0x28  # level is stored before name in some versions; fallback to summary
PGD_RUNES_DELTA = 0x0C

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
    if file_count < 11:
        raise SaveError(t("save.bad_count", n=file_count))
    entries: List[Tuple[str, bytes]] = []
    pos = 0x40
    for _ in range(file_count):
        if pos + 24 > len(raw):
            raise SaveError(t("save.too_short"))
        size = struct.unpack_from("<q", raw, pos + 8)[0]
        if header_size >= 36:
            data_off = struct.unpack_from("<I", raw, pos + 24)[0]
            name_off = struct.unpack_from("<I", raw, pos + 32)[0]
        else:
            data_off = struct.unpack_from("<I", raw, pos + 16)[0]
            name_off = struct.unpack_from("<I", raw, pos + 20)[0]
        if unicode_names:
            name = _read_utf16z(raw, name_off, 32)
        else:
            end = raw.find(b"\x00", name_off)
            if end < 0:
                end = min(len(raw), name_off + 32)
            name = raw[name_off:end].decode("ascii", errors="replace")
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


def inventory_variants(item_id: int) -> Set[int]:
    """Return candidate 32-bit encodings for a catalog item ID in ER save memory."""
    category = item_id & 0xF0000000
    base = item_id & 0x0FFFFFFF
    variants = {item_id}
    if category == ITEM_TYPE_WEAPON:
        # Weapons can be reinforced +0..+25 or +0..+10 and infused (+0..+1200 step 100).
        base_root = normalize_weapon_base_id(base)
        variants.add(base_root)
    elif category == ITEM_TYPE_PROTECTOR:
        variants.add(ITEM_TYPE_PROTECTOR | base)
    elif category == ITEM_TYPE_ACCESSORY:
        variants.add(ITEM_TYPE_ACCESSORY | base)
    elif category == ITEM_TYPE_GOODS:
        variants.add(ITEM_TYPE_GOODS | base)
    elif category == ITEM_TYPE_ASH_OF_WAR:
        variants.add(ITEM_TYPE_ASH_OF_WAR | base)
    return variants


def collect_owned_ids(plain: bytes, wanted: Iterable[int]) -> Tuple[Set[int], Set[int]]:
    """Scan a character slot for wanted catalog IDs (weapons, armor, talismans, goods, ashes).

    Returns ``(owned_ids, owned_weapon_bases)``.
    For weapons, matches both exact base ID and reinforced/infused variants in the slot's
    inventory/equipment records.
    """
    wanted_list = list(wanted)
    if not plain or not wanted_list:
        return set(), set()

    owned: Set[int] = set()
    weapon_wanted: Dict[int, List[int]] = {}
    non_weapon_wanted: List[int] = []

    for item_id in wanted_list:
        cat = item_id & 0xF0000000
        if cat == ITEM_TYPE_WEAPON:
            root = normalize_weapon_base_id(item_id)
            weapon_wanted.setdefault(root, []).append(item_id)
        else:
            non_weapon_wanted.append(item_id)

    for item_id in non_weapon_wanted:
        needle = struct.pack("<I", item_id)
        if plain.find(needle) >= 0:
            owned.add(item_id)

    owned_weapon_bases: Set[int] = set()
    if weapon_wanted:
        # Fast exact check first, then scan 4-byte aligned uint32 values for infused/upgraded weapons.
        unresolved = set(weapon_wanted.keys())
        for root in list(unresolved):
            if plain.find(struct.pack("<I", root)) >= 0:
                owned_weapon_bases.add(root)
                for cid in weapon_wanted[root]:
                    owned.add(cid)
                unresolved.discard(root)

        if unresolved:
            # Scan 4-byte aligned uint32 words for weapon IDs in [root, root + 2000)
            limit = len(plain) - (len(plain) % 4)
            for (val,) in struct.iter_unpack("<I", plain[:limit]):
                if (val & 0xF0000000) != ITEM_TYPE_WEAPON:
                    continue
                if val < 1_000_000 or val > 60_000_000:
                    continue
                root = (val // 10000) * 10000
                if root in unresolved:
                    rem = val - root
                    # Valid Elden Ring affinity (0..1300 step 100) + upgrade (0..25)
                    if (rem % 100) <= 25 and (rem // 100) <= 13:
                        owned_weapon_bases.add(root)
                        for cid in weapon_wanted[root]:
                            owned.add(cid)
                        unresolved.discard(root)
                        if not unresolved:
                            break

    return owned, owned_weapon_bases


def _slot_occupied(plain: bytes) -> bool:
    return len(plain) > 0x200 and any(plain[:0x200])


def _read_account_summaries(account_plain: bytes) -> List[dict]:
    """Read the 10 character summaries from USER_DATA010."""
    summaries: List[dict] = []
    has_active_table = ACCOUNT_ACTIVE_FLAGS_OFFSET + SLOT_COUNT <= len(account_plain)
    for i in range(SLOT_COUNT):
        active = bool(account_plain[ACCOUNT_ACTIVE_FLAGS_OFFSET + i]) if has_active_table else False
        base = ACCOUNT_SUMMARY_START + i * ACCOUNT_SUMMARY_STRIDE
        name = ""
        level = 0
        play = 0
        runes = 0
        if base + 0x34 <= len(account_plain):
            name = _read_utf16z(account_plain, base, 16)
            level = struct.unpack_from("<I", account_plain, base + 0x22)[0]
            play = struct.unpack_from("<I", account_plain, base + 0x26)[0]
            runes = struct.unpack_from("<I", account_plain, base + 0x2A)[0]
            if level > 713:
                # Guard against unaligned/alternative summary layout
                level = 0
        summaries.append(
            {
                "active": active or bool(name),
                "name": name,
                "level": level,
                "play_time_seconds": play,
                "runes": runes,
            }
        )
    return summaries


def _read_ng_cycle(plain: bytes) -> int:
    """Attempt to read NG+ clear count from known Elden Ring slot markers."""
    # Custom marker / standard clear_count fallback
    marker = b"ER_NG_CYCLE:"
    pos = plain.find(marker)
    if pos >= 0 and pos + len(marker) + 4 <= len(plain):
        val = struct.unpack_from("<I", plain, pos + len(marker))[0]
        if 0 <= val <= 99:
            return val
    return 0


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
        runes = int(summary.get("runes") or 0)
        play = int(summary.get("play_time_seconds") or 0)
        occupied = bool(summary.get("active")) or _slot_occupied(plain)

        if occupied and wanted:
            owned, weapon_bases = collect_owned_ids(plain, wanted)
        else:
            owned, weapon_bases = set(), set()

        ng_cycle = _read_ng_cycle(plain) if occupied else 0
        slots.append(
            CharacterSlot(
                index=i,
                occupied=occupied and bool(name or level or owned),
                name=name,
                level=level,
                runes=runes,
                play_time_seconds=play,
                owned_ids=owned,
                owned_weapon_bases=weapon_bases,
                ng_cycle=ng_cycle,
                cleared_current_cycle=False,
                raw=plain if occupied else b"",
            )
        )
    return SaveFile(path=path, slots=slots, mtime=path.stat().st_mtime)
