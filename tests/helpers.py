"""Helper builders for synthetic Elden Ring SL2 saves and regulation.bin in unit tests."""

from __future__ import annotations

import hashlib
from pathlib import Path
import struct
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from er_toolbox.drop.bnd4 import BND4Archive, BND4Entry
from er_toolbox.drop.crypto import encrypt_er_regulation
from er_toolbox.drop.dcx import compress_dcx_dflt, compress_dcx_zstd
from er_toolbox.drop.item_lot import (
    OFF_BASE_POINTS,
    OFF_CATEGORIES,
    OFF_FLAG_IDS,
    OFF_GET_ITEM_FLAG_ID,
    OFF_ITEM_IDS,
    OFF_LOT_NUMS,
)
from er_toolbox.guide.flags import SYNTHETIC_FLAG_MAGIC
from er_toolbox.guide.save import ACCOUNT_ACTIVE_FLAGS_OFFSET, ACCOUNT_SUMMARY_START, ACCOUNT_SUMMARY_STRIDE


def build_synthetic_sl2(
    path: Path,
    *,
    char_name: str = "Tarnished",
    level: int = 150,
    runes: int = 50000,
    play_seconds: int = 3600,
    owned_encoded_ids: Sequence[int] = (),
    event_flags: Optional[Dict[int, bool]] = None,
) -> Path:
    """Create a valid unencrypted BND4 ER0000.sl2 file with 10 character slots + account summary."""
    entries: List[BND4Entry] = []

    for i in range(10):
        body = bytearray(0x4000)
        if i == 0:
            body[0:4] = b"ER00"
            off = 0x100
            for enc_id in owned_encoded_ids:
                struct.pack_into("<I", body, off, enc_id)
                off += 4
            if event_flags:
                pos = 0x1000
                body[pos : pos + len(SYNTHETIC_FLAG_MAGIC)] = SYNTHETIC_FLAG_MAGIC
                pos += len(SYNTHETIC_FLAG_MAGIC)
                struct.pack_into("<I", body, pos, len(event_flags))
                pos += 4
                for fid, state in event_flags.items():
                    struct.pack_into("<IB", body, pos, int(fid), 1 if state else 0)
                    pos += 5
        blob = hashlib.md5(body).digest() + bytes(body)
        entries.append(BND4Entry(entry_id=i, flags=0x40, name=f"USER_DATA{i:03d}", data=blob))

    acct = bytearray(0x4000)
    acct[ACCOUNT_ACTIVE_FLAGS_OFFSET] = 1
    base = ACCOUNT_SUMMARY_START
    enc_name = char_name.encode("utf-16-le")
    acct[base : base + len(enc_name)] = enc_name
    struct.pack_into("<III", acct, base + 0x22, level, play_seconds, runes)
    acct_blob = hashlib.md5(acct).digest() + bytes(acct)
    entries.append(BND4Entry(entry_id=10, flags=0x40, name="USER_DATA010", data=acct_blob))

    archive = BND4Archive(unicode_names=True, entries=entries)
    path.write_bytes(archive.serialize())
    return path


def _build_param_bytes(
    rows_spec: Sequence[Tuple[object, ...]],
) -> bytes:
    row_size = 0x98  # 152 bytes
    row_count = len(rows_spec)
    header_len = 0x40
    desc_size = 24
    data_start = header_len + row_count * desc_size
    strings_off = data_start + row_count * row_size

    buf = bytearray(strings_off + 16)
    struct.pack_into("<I", buf, 0x00, strings_off)
    struct.pack_into("<H", buf, 0x0A, row_count)
    ptype = b"ITEMLOT_PARAM_ST"
    buf[0x0C : 0x0C + len(ptype)] = ptype
    buf[0x2D] = 0x04  # 64-bit param descriptors

    for idx, spec in enumerate(rows_spec):
        row_id, ids, cats, pts, flags = spec[:5]
        row_flag = int(spec[5]) if len(spec) >= 6 else -1
        data_off = data_start + idx * row_size
        struct.pack_into("<qqq", buf, header_len + idx * desc_size, int(row_id), data_off, strings_off)
        rb = bytearray(row_size)
        struct.pack_into("<8i", rb, OFF_ITEM_IDS, *(list(ids) + [0] * (8 - len(ids)))[:8])
        struct.pack_into("<8i", rb, OFF_CATEGORIES, *(list(cats) + [0] * (8 - len(cats)))[:8])
        struct.pack_into("<8H", rb, OFF_BASE_POINTS, *(list(pts) + [0] * (8 - len(pts)))[:8])
        struct.pack_into("<8i", rb, OFF_FLAG_IDS, *(list(flags) + [-1] * (8 - len(flags)))[:8])
        struct.pack_into("<i", rb, OFF_GET_ITEM_FLAG_ID, row_flag)
        for s in range(8):
            rb[OFF_LOT_NUMS + s] = 1
        buf[data_off : data_off + row_size] = rb
    return bytes(buf)


def build_synthetic_regulation(
    path: Path,
    enemy_rows: Sequence[Tuple[object, ...]],
    map_rows: Sequence[Tuple[object, ...]] = (),
    *,
    dcx_algo: str = "DFLT",
) -> Path:
    """Build a valid AES-256-CBC + DCX (DFLT or ZSTD) + BND4 regulation.bin with enemy & optional map lots."""
    entries = [
        BND4Entry(
            entry_id=0,
            flags=0x40,
            name="N:\\GR\\data\\Param\\param\\ItemLotParam_enemy.param",
            data=_build_param_bytes(enemy_rows),
        )
    ]
    if map_rows:
        entries.append(
            BND4Entry(
                entry_id=1,
                flags=0x40,
                name="N:\\GR\\data\\Param\\param\\ItemLotParam_map.param",
                data=_build_param_bytes(map_rows),
            )
        )
    archive = BND4Archive(entries=entries)
    dcx = compress_dcx_zstd(archive.serialize()) if dcx_algo == "ZSTD" else compress_dcx_dflt(archive.serialize())
    enc = encrypt_er_regulation(dcx, iv=b"\x11" * 16, padding_mode="zero")
    path.write_bytes(enc)
    return path
