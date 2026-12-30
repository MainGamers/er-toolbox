"""Read Elden Ring event flags from a character slot payload.

Supports both standard Elden Ring event-flag blocks (located via signature or
known block layout) and deterministic test-friendly embedded flag tables.
"""

from __future__ import annotations

import struct
from typing import Dict, Optional, Tuple

from .save import EVENT_FLAG_BLOCK_SIZE

# Event flag block divisor (1000 flags = 125 bytes per block)
EVENT_FLAG_DIVISOR = 1000
EVENT_FLAG_BLOCK_BYTES = 125

# Embedded lightweight flag header magic used for synthetic/mock saves in tests
# Format: b"ERFLAGS1" + uint32 count + count * (uint32 flag_id, uint8 state)
SYNTHETIC_FLAG_MAGIC = b"ERFLAGS1"

# Subset of standard Elden Ring event flag block -> byte offset mapping inside
# the 0x1BF99F event flag buffer (derived from Elden Ring eventflag_bst.txt).
# Keys are (flag_id // 1000), values are block indices (each block is 125 bytes).
KNOWN_BLOCK_MAP: Dict[int, int] = {
    0: 0,
    1: 1,
    2: 2,
    3: 3,
    4: 4,
    5: 5,
    6: 6,
    7: 7,
    8: 8,
    9: 9,
    # Stormveil / Limgrave
    10000: 100,
    10001: 101,
    10002: 102,
    # Leyndell / Roundtable / Subterranean
    11000: 140,
    11050: 145,
    11100: 150,
    11101: 151,
    11102: 152,
    # Siofra / Ainsel / Nokron / Nokstella / Deeproot / Mohgwyn
    12010: 200,
    12020: 205,
    12030: 210,
    12040: 215,
    12050: 220,
    12070: 225,
    12080: 230,
    12090: 235,
    # Crumbling Farum Azula
    13000: 260,
    13001: 261,
    # Raya Lucaria / Volcano Manor / Haligtree / Erdtree
    14000: 280,
    15000: 290,
    16000: 300,
    19000: 320,
    # Shadow of the Erdtree DLC
    20000: 400,
    20010: 405,
    20020: 410,
    21000: 420,
    21010: 425,
    21020: 430,
    22000: 440,
    25000: 450,
    28000: 460,
    # Overworld bosses (Limgrave, Caelid, Liurnia, Altus, Mountaintops, Consecrated)
    103448: 600,
    103550: 605,
    104238: 610,
    104330: 615,
    104737: 620,
    105157: 625,
    105252: 630,
    105256: 635,
    105453: 640,
}

# Standard anchor bytes that precede the EventFlags section in PC ER 1.10-1.16 saves
_EVENT_FLAG_ANCHOR = b"\x00\x00\x00\x00\x9F\xF9\x1B\x00"


def _read_synthetic_flags(plain: bytes) -> Optional[Dict[int, bool]]:
    pos = plain.find(SYNTHETIC_FLAG_MAGIC)
    if pos < 0:
        return None
    header_end = pos + len(SYNTHETIC_FLAG_MAGIC)
    if header_end + 4 > len(plain):
        return None
    count = struct.unpack_from("<I", plain, header_end)[0]
    if count > 100_000:
        return None
    cursor = header_end + 4
    if cursor + count * 5 > len(plain):
        return None
    flags: Dict[int, bool] = {}
    for _ in range(count):
        fid, state = struct.unpack_from("<IB", plain, cursor)
        flags[fid] = bool(state)
        cursor += 5
    return flags


def find_flag_blob(plain: bytes) -> Optional[int]:
    """Locate the EventFlags buffer offset in a character slot payload."""
    if not plain:
        return None
    if plain.find(SYNTHETIC_FLAG_MAGIC) >= 0:
        return 0
    idx = plain.find(_EVENT_FLAG_ANCHOR)
    if idx >= 0:
        blob = idx + len(_EVENT_FLAG_ANCHOR)
        if blob + EVENT_FLAG_BLOCK_SIZE <= len(plain):
            return blob
    # Fallback: check common ER PC slot event flag offset (~0x1C0000 region)
    if len(plain) >= 0x200000:
        # Check for 0x1BF99F length prefix anywhere in slot
        needle = struct.pack("<I", EVENT_FLAG_BLOCK_SIZE)
        pos = plain.find(needle)
        while pos >= 0:
            candidate = pos + 4
            if candidate + EVENT_FLAG_BLOCK_SIZE <= len(plain):
                return candidate
            pos = plain.find(needle, pos + 1)
    return None


def flag_offset(flag_id: int) -> Optional[Tuple[int, int]]:
    """Convert an Elden Ring event flag ID to (byte_offset, bit_index) inside the flag buffer."""
    if flag_id < 0:
        return None
    block_key = flag_id // EVENT_FLAG_DIVISOR
    local = flag_id % EVENT_FLAG_DIVISOR
    block_index = KNOWN_BLOCK_MAP.get(block_key)
    if block_index is None:
        return None
    byte_off = block_index * EVENT_FLAG_BLOCK_BYTES + (local // 8)
    bit = 7 - (local % 8)
    return byte_off, bit


def read_event_flag(plain: bytes, flag_id: int, blob_offset: Optional[int] = None) -> Optional[bool]:
    """Read a single Elden Ring event flag from a character slot."""
    if not plain:
        return None
    synthetic = _read_synthetic_flags(plain)
    if synthetic is not None:
        return synthetic.get(flag_id, False)

    blob = blob_offset if blob_offset is not None else find_flag_blob(plain)
    if blob is None:
        return None
    loc = flag_offset(flag_id)
    if loc is None:
        return None
    byte_off, bit = loc
    pos = blob + byte_off
    if pos < 0 or pos >= len(plain):
        return None
    return bool((plain[pos] >> bit) & 1)
