"""Elden Ring ItemLotParam parsing, validation, and offline drop-rate patching.

Supports three independent, composable offline modifications (aligned with DS3 toolbox design):
1. Guaranteed 100% enemy drops (`guaranteed_enemy_drop`):
   Removes empty/nothing drop slots on all repeatable enemy drop rows in
   `ItemLotParam_enemy.param` (where `getItemFlagId <= 0`), preserving original
   relative weights between real item slots (weapons, armor, talismans, materials)
   and never touching one-time chests/corpses/boss rewards.
2. Custom consumable Rune pickup multiplier (`rune_multiplier`: 2..99):
   Multiplies the pickup/drop count (`lotItemNum`, capped at 99) of all 32
   consumable Rune goods (21 base-game Golden/Numen/Hero/Lord/Lands Between
   Runes + 11 Shadow of the Erdtree DLC Broken/Shadow Realm/Unsung Hero/Marika/Leda
   Runes) across both `ItemLotParam_map.param` and `ItemLotParam_enemy.param`
   without altering drop probabilities or event flags.
3. Custom Boss Remembrance multiplier (`boss_remembrance_multiplier`: 2..99):
   Multiplies the drop count (`lotItemNum`, capped at 99) of all 25 Boss
   Remembrance goods (15 base-game + 10 Shadow of the Erdtree DLC; all have
   `maxNum=99` in `EquipParamGoods`) in `ItemLotParam_map.param` (and
   `ItemLotParam_enemy.param` if present) without altering probabilities or flags.
   Note: Equippable Great Runes (e.g. Godrick's Great Rune) have `maxNum=1` in
   `EquipParamGoods` and are key items for Site of Grace activation, so they are
   intentionally left untouched.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import struct
from typing import Dict, List, Optional, Sequence, Set, Tuple

from ..i18n import t
from .bnd4 import BND4Archive
from .crypto import decrypt_er_regulation, encrypt_er_regulation
from .dcx import compress_dcx, decompress_dcx
from .param import ParamFile


class ItemLotError(ValueError):
    """Raised when ItemLotParam cannot be found or fails structural validation."""


# Elden Ring ItemLotParam category enum (s32)
CAT_NONE = 0
CAT_GOODS = 1
CAT_WEAPON = 2
CAT_PROTECTOR = 3
CAT_ACCESSORY = 4
CAT_ASH_OF_WAR = 5
CAT_CUSTOM_WEAPON = 6

VALID_ITEM_CATEGORIES: frozenset[int] = frozenset(
    {CAT_GOODS, CAT_WEAPON, CAT_PROTECTOR, CAT_ACCESSORY, CAT_ASH_OF_WAR, CAT_CUSTOM_WEAPON}
)
EQUIP_CATEGORIES: frozenset[int] = frozenset(
    {CAT_WEAPON, CAT_PROTECTOR, CAT_ACCESSORY, CAT_ASH_OF_WAR, CAT_CUSTOM_WEAPON}
)

MIN_ITEMLOT_ROW_SIZE = 0x94  # 148 bytes (ER 1.12+ is 152 bytes / 0x98)
MAX_ITEMLOT_ROW_SIZE = 0xB8
MAX_ITEM_LOT_NUM = 99

# Verified field offsets inside an Elden Ring ItemLotParam row (152 bytes):
OFF_ITEM_IDS = 0x00          # 8 x i32  (lotItemId01..08)
OFF_CATEGORIES = 0x20        # 8 x i32  (lotItemCategory01..08)
OFF_BASE_POINTS = 0x40       # 8 x u16  (lotItemBasePoint01..08)
OFF_CUMULATE_PTS = 0x50      # 8 x u16  (cumulateLotPoint01..08)
OFF_SLOT_FLAGS = 0x60        # 8 x i32  (getItemFlagId01..08)
OFF_FLAG_IDS = OFF_SLOT_FLAGS  # Backward-compatible alias
OFF_GET_ITEM_FLAG_ID = 0x80  # 1 x i32  (row-level getItemFlagId)
OFF_LOT_NUMS = 0x8A          # 8 x u8   (lotItemNum01..08)

# All 32 consumable Rune Goods IDs in Elden Ring (verified against ER 1.12+ DLC02 regulation.bin)
# Base game (21):
#   2900..2912: Golden Rune [1] .. [13]
#   2913:       Numen's Rune
#   2914..2918: Hero's Rune [1] .. [5]
#   2919:       Lord's Rune
#   2920:       Lands Between Rune
# Shadow of the Erdtree DLC (11):
#   2002950:        Broken Rune
#   2002951..2002957: Shadow Realm Rune [1] .. [7]
#   2002958:        Rune of an Unsung Hero
#   2002959:        Marika's Rune
#   2002960:        Leda's Rune
CONSUMABLE_RUNE_GOODS_IDS: frozenset[int] = frozenset(range(2900, 2921)) | frozenset(range(2002950, 2002961))

# All 25 transposable Boss Remembrance Goods IDs in Elden Ring (verified against ER 1.12+ DLC02 regulation.bin)
# Every entry has maxNum=99 in EquipParamGoods.
# Base game (15): 2950..2964
# Shadow of the Erdtree DLC (10): 2002900..2002905, 2002907..2002910 (2002906 unused)
BOSS_REMEMBRANCE_GOODS_IDS: frozenset[int] = frozenset(range(2950, 2965)) | frozenset(
    {2002900, 2002901, 2002902, 2002903, 2002904, 2002905, 2002907, 2002908, 2002909, 2002910}
)


@dataclass
class PatchSummary:
    guaranteed_enemy_drop: bool
    rune_multiplier: Optional[int]
    boss_remembrance_multiplier: Optional[int]
    enemy_total_rows: int
    enemy_repeatable_rows: int
    enemy_drop_patched_rows: int
    rune_patched_rows: int
    rune_patched_slots: int
    boss_remembrance_patched_rows: int = 0
    boss_remembrance_patched_slots: int = 0
    dcx_algo: str = "ZSTD"
    padding_mode: str = "zero"

    @property
    def rune_pickup_x99(self) -> bool:
        return self.rune_multiplier is not None and self.rune_multiplier >= 2


def _row_fields(row_bytes: bytes) -> Tuple[List[int], List[int], List[int], List[int], List[int], int, List[int]]:
    ids = list(struct.unpack_from("<8i", row_bytes, OFF_ITEM_IDS))
    cats = list(struct.unpack_from("<8i", row_bytes, OFF_CATEGORIES))
    pts = list(struct.unpack_from("<8H", row_bytes, OFF_BASE_POINTS))
    cum_pts = list(struct.unpack_from("<8H", row_bytes, OFF_CUMULATE_PTS))
    slot_flags = list(struct.unpack_from("<8i", row_bytes, OFF_SLOT_FLAGS))
    row_flag = struct.unpack_from("<i", row_bytes, OFF_GET_ITEM_FLAG_ID)[0]
    nums = list(struct.unpack_from("<8B", row_bytes, OFF_LOT_NUMS))
    return ids, cats, pts, cum_pts, slot_flags, row_flag, nums


def _is_empty_slot(iid: int, cat: int) -> bool:
    return cat == CAT_NONE or iid <= 0


def _is_real_item_slot(iid: int, cat: int) -> bool:
    return (cat in VALID_ITEM_CATEGORIES) and (iid > 0)


def _is_repeatable_enemy_row(
    ids: Sequence[int],
    cats: Sequence[int],
    pts: Sequence[int],
    slot_flags: Sequence[int],
    row_flag: int,
) -> bool:
    if row_flag > 0:
        return False
    if sum(pts) <= 0:
        return False
    return any(_is_real_item_slot(ids[i], cats[i]) and pts[i] > 0 and slot_flags[i] <= 0 for i in range(8))


def _has_empty_slot_weight(ids: Sequence[int], cats: Sequence[int], pts: Sequence[int]) -> bool:
    return any(_is_empty_slot(ids[i], cats[i]) and pts[i] > 0 for i in range(8))


def _locate_entry(archive: BND4Archive, suffix: str):
    return archive.find_entry(suffix)


def _detect_multiplier_from_hist(total_rows: int, qty_hist: Dict[int, int]) -> Optional[int]:
    if total_rows <= 0 or not qty_hist:
        return None
    total_slots = sum(qty_hist.values())
    if total_slots <= 0:
        return None
    top_qty, top_cnt = max(qty_hist.items(), key=lambda kv: kv[1])
    if top_qty >= 2 and top_cnt * 100 >= total_slots * 65:
        return int(top_qty)
    return None


def inspect_regulation_bytes(raw: bytes, *, oodle_dll: Optional[Path] = None) -> Dict[str, object]:
    """Decrypt and inspect ItemLotParam_enemy and ItemLotParam_map inside regulation.bin."""
    _iv, dec, pad_mode = decrypt_er_regulation(raw)
    bnd_bytes, algo = decompress_dcx(dec, oodle_dll=oodle_dll)
    archive = BND4Archive.parse(bnd_bytes)

    enemy_entry = _locate_entry(archive, "ItemLotParam_enemy.param")
    if enemy_entry is None:
        raise ItemLotError("ItemLotParam_enemy.param not found inside regulation.bin.")
    enemy_param = ParamFile(enemy_entry.data)
    if not (MIN_ITEMLOT_ROW_SIZE <= enemy_param.row_size <= MAX_ITEMLOT_ROW_SIZE):
        raise ItemLotError(f"Unexpected ItemLotParam_enemy row_size={enemy_param.row_size}")

    repeatable = 0
    repeatable_with_empty = 0
    rune_rows = 0
    rune_qty_hist: Dict[int, int] = {}
    boss_rem_rows = 0
    boss_rem_qty_hist: Dict[int, int] = {}

    def _scan_goods_qtys(param: ParamFile, is_enemy: bool) -> None:
        nonlocal repeatable, repeatable_with_empty, rune_rows, boss_rem_rows
        for row in param.rows:
            rb = param.get_row_bytes(row)
            ids, cats, pts, _cum, slot_flags, row_flag, nums = _row_fields(rb)
            if is_enemy and _is_repeatable_enemy_row(ids, cats, pts, slot_flags, row_flag):
                repeatable += 1
                if _has_empty_slot_weight(ids, cats, pts):
                    repeatable_with_empty += 1

            has_rune = False
            has_boss_rem = False
            for i in range(8):
                if cats[i] != CAT_GOODS or pts[i] <= 0:
                    continue
                iid = ids[i]
                q = int(nums[i])
                if iid in CONSUMABLE_RUNE_GOODS_IDS:
                    has_rune = True
                    rune_qty_hist[q] = rune_qty_hist.get(q, 0) + 1
                elif iid in BOSS_REMEMBRANCE_GOODS_IDS:
                    has_boss_rem = True
                    boss_rem_qty_hist[q] = boss_rem_qty_hist.get(q, 0) + 1
            if has_rune:
                rune_rows += 1
            if has_boss_rem:
                boss_rem_rows += 1

    _scan_goods_qtys(enemy_param, is_enemy=True)

    map_entry = _locate_entry(archive, "ItemLotParam_map.param")
    map_rows = 0
    if map_entry is not None:
        map_param = ParamFile(map_entry.data)
        map_rows = map_param.row_count
        if MIN_ITEMLOT_ROW_SIZE <= map_param.row_size <= MAX_ITEMLOT_ROW_SIZE:
            _scan_goods_qtys(map_param, is_enemy=False)

    detected_rune_mult = _detect_multiplier_from_hist(rune_rows, rune_qty_hist)
    detected_boss_rem_mult = _detect_multiplier_from_hist(boss_rem_rows, boss_rem_qty_hist)
    enemy_all_drop = repeatable > 0 and repeatable_with_empty == 0

    return {
        "entry_name": enemy_entry.name,
        "param_type": enemy_param.param_type,
        "row_count": enemy_param.row_count,
        "row_size": enemy_param.row_size,
        "map_row_count": map_rows,
        "padding_mode": pad_mode,
        "dcx_algo": algo,
        "repeatable_drop_rows": repeatable,
        "repeatable_with_empty_rows": repeatable_with_empty,
        "enemy_all_drop": enemy_all_drop,
        "rune_lot_rows": rune_rows,
        "rune_multiplier": detected_rune_mult,
        "boss_remembrance_lot_rows": boss_rem_rows,
        "boss_remembrance_multiplier": detected_boss_rem_mult,
    }


def _patch_goods_multiplier(
    param: ParamFile,
    target_goods_ids: frozenset[int],
    multiplier: int,
) -> Tuple[int, int]:
    """Multiply `lotItemNum` (capped at 99) for matching goods slots with base_point > 0."""
    if param.row_size < OFF_LOT_NUMS + 8:
        return 0, 0
    rows_hit = 0
    slots_hit = 0
    for row in param.rows:
        rb = bytearray(param.get_row_bytes(row))
        ids, cats, pts, _cum, _sflags, _rflag, nums = _row_fields(rb)
        changed = False
        for i in range(8):
            if cats[i] == CAT_GOODS and ids[i] in target_goods_ids and pts[i] > 0:
                old_q = nums[i]
                new_q = min(MAX_ITEM_LOT_NUM, max(1, old_q) * multiplier)
                if new_q != old_q:
                    rb[OFF_LOT_NUMS + i] = new_q
                    changed = True
                    slots_hit += 1
        if changed:
            param.set_row_bytes(row, bytes(rb))
            rows_hit += 1
    return rows_hit, slots_hit


def _resolve_multiplier(mult: Optional[int], legacy_flag: bool = False, legacy_value: int = 99) -> Optional[int]:
    if mult is not None and mult > 1:
        if not (2 <= mult <= MAX_ITEM_LOT_NUM):
            raise ValueError(f"Multiplier must be between 2 and {MAX_ITEM_LOT_NUM}, got {mult}.")
        return int(mult)
    if legacy_flag:
        return legacy_value
    return None


def patch_regulation_bytes(
    raw: bytes,
    *,
    guaranteed_enemy_drop: bool = True,
    rune_pickup_x99: bool = False,
    rune_multiplier: Optional[int] = None,
    boss_remembrance_multiplier: Optional[int] = None,
    oodle_dll: Optional[Path] = None,
) -> Tuple[bytes, PatchSummary]:
    """Patch Elden Ring regulation.bin with guaranteed enemy drops, Rune multiplier, and/or Boss Remembrance multiplier."""
    eff_rune_mult = _resolve_multiplier(rune_multiplier, legacy_flag=rune_pickup_x99, legacy_value=99)
    eff_boss_mult = _resolve_multiplier(boss_remembrance_multiplier)

    if not guaranteed_enemy_drop and eff_rune_mult is None and eff_boss_mult is None:
        raise ItemLotError(t("drop.need_option"))

    iv, dec, pad_mode = decrypt_er_regulation(raw)
    bnd_bytes, algo = decompress_dcx(dec, oodle_dll=oodle_dll)
    archive = BND4Archive.parse(bnd_bytes)

    enemy_entry = _locate_entry(archive, "ItemLotParam_enemy.param")
    if enemy_entry is None:
        raise ItemLotError("ItemLotParam_enemy.param not found inside regulation.bin.")
    enemy_param = ParamFile(enemy_entry.data)
    if not (MIN_ITEMLOT_ROW_SIZE <= enemy_param.row_size <= MAX_ITEMLOT_ROW_SIZE):
        raise ItemLotError(f"Unexpected ItemLotParam_enemy row_size={enemy_param.row_size}")

    repeatable = 0
    enemy_patched = 0
    rune_rows = 0
    rune_slots = 0
    boss_rows = 0
    boss_slots = 0

    for row in enemy_param.rows:
        rb = bytearray(enemy_param.get_row_bytes(row))
        ids, cats, pts, cum_pts, slot_flags, row_flag, _nums = _row_fields(rb)
        if not _is_repeatable_enemy_row(ids, cats, pts, slot_flags, row_flag):
            continue
        repeatable += 1
        if not guaranteed_enemy_drop:
            continue
        if not _has_empty_slot_weight(ids, cats, pts):
            continue
        # Remove empty/nothing slots while preserving original relative weights of real items
        new_pts = list(pts)
        new_cum = list(cum_pts)
        changed = False
        for i in range(8):
            if _is_empty_slot(ids[i], cats[i]) and (new_pts[i] != 0 or new_cum[i] != 0):
                new_pts[i] = 0
                new_cum[i] = 0
                changed = True
        if changed and sum(new_pts) > 0:
            struct.pack_into("<8H", rb, OFF_BASE_POINTS, *new_pts)
            struct.pack_into("<8H", rb, OFF_CUMULATE_PTS, *new_cum)
            enemy_param.set_row_bytes(row, bytes(rb))
            enemy_patched += 1

    map_entry = _locate_entry(archive, "ItemLotParam_map.param")
    map_param: Optional[ParamFile] = None
    map_dirty = False
    if map_entry is not None and (eff_rune_mult is not None or eff_boss_mult is not None):
        cand_map = ParamFile(map_entry.data)
        if MIN_ITEMLOT_ROW_SIZE <= cand_map.row_size <= MAX_ITEMLOT_ROW_SIZE:
            map_param = cand_map

    if eff_rune_mult is not None:
        er_rows, er_slots = _patch_goods_multiplier(enemy_param, CONSUMABLE_RUNE_GOODS_IDS, eff_rune_mult)
        rune_rows += er_rows
        rune_slots += er_slots
        if map_param is not None:
            mr_rows, mr_slots = _patch_goods_multiplier(map_param, CONSUMABLE_RUNE_GOODS_IDS, eff_rune_mult)
            rune_rows += mr_rows
            rune_slots += mr_slots
            if mr_rows > 0:
                map_dirty = True

    if eff_boss_mult is not None:
        eb_rows, eb_slots = _patch_goods_multiplier(enemy_param, BOSS_REMEMBRANCE_GOODS_IDS, eff_boss_mult)
        boss_rows += eb_rows
        boss_slots += eb_slots
        if map_param is not None:
            mb_rows, mb_slots = _patch_goods_multiplier(map_param, BOSS_REMEMBRANCE_GOODS_IDS, eff_boss_mult)
            boss_rows += mb_rows
            boss_slots += mb_slots
            if mb_rows > 0:
                map_dirty = True

    enemy_entry.data = enemy_param.to_bytes()
    enemy_entry.uncompressed_size = len(enemy_entry.data)
    if map_entry is not None and map_param is not None and map_dirty:
        map_entry.data = map_param.to_bytes()
        map_entry.uncompressed_size = len(map_entry.data)

    new_bnd = archive.serialize()
    new_dcx = compress_dcx(new_bnd, algo=algo, oodle_dll=oodle_dll)
    new_raw = encrypt_er_regulation(new_dcx, iv=iv, padding_mode=pad_mode)

    summary = PatchSummary(
        guaranteed_enemy_drop=guaranteed_enemy_drop,
        rune_multiplier=eff_rune_mult,
        boss_remembrance_multiplier=eff_boss_mult,
        enemy_total_rows=enemy_param.row_count,
        enemy_repeatable_rows=repeatable,
        enemy_drop_patched_rows=enemy_patched,
        rune_patched_rows=rune_rows,
        rune_patched_slots=rune_slots,
        boss_remembrance_patched_rows=boss_rows,
        boss_remembrance_patched_slots=boss_slots,
        dcx_algo=algo,
        padding_mode=pad_mode,
    )
    return new_raw, summary


def format_patch_report(summary: PatchSummary) -> str:
    rune_str = f"ON (x{summary.rune_multiplier})" if summary.rune_multiplier else "OFF"
    boss_str = f"ON (x{summary.boss_remembrance_multiplier})" if summary.boss_remembrance_multiplier else "OFF"
    lines = [
        t("drop.report_title"),
        f"Guaranteed Enemy Drop: {'ON' if summary.guaranteed_enemy_drop else 'OFF'}",
        f"Consumable Rune Multiplier: {rune_str}",
        f"Boss Remembrance Multiplier: {boss_str}",
        f"ItemLotParam_enemy: total={summary.enemy_total_rows}, repeatable={summary.enemy_repeatable_rows}, patched={summary.enemy_drop_patched_rows}",
        f"Consumable Runes: patched_rows={summary.rune_patched_rows}, patched_slots={summary.rune_patched_slots}",
        f"Boss Remembrances: patched_rows={summary.boss_remembrance_patched_rows}, patched_slots={summary.boss_remembrance_patched_slots}",
        f"Compression: {summary.dcx_algo}, Padding: {summary.padding_mode}",
    ]
    return "\n".join(lines) + "\n"
