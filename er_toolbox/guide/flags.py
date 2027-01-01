"""只读解析 PC 存档的事件旗标，未收录的块返回未知。"""

from typing import Optional, Tuple

from .save import EVENT_FLAG_BLOCK_SIZE, SaveError, parse_slot

EVENT_FLAG_DIVISOR = 1000
EVENT_FLAG_BLOCK_BYTES = 125

# 目录涉及的组号及其物理块索引。来源与更新核对见 README。
KNOWN_BLOCK_MAP = {
    0: 0, 9: 9, 60: 10, 10000: 11067, 11000: 11103,
    11050: 11112, 12010: 11166, 12020: 11175, 12030: 11184,
    12040: 11193, 12050: 11202, 12080: 11229, 12090: 11238,
    13000: 11247, 14000: 11274, 15000: 11301, 16000: 11328,
    19000: 11409, 20000: 12417, 20010: 12426, 21010: 12462,
    22000: 12489, 25000: 12507, 28000: 12561, 35000: 11436,
    39200: 11463, 1035500: 3395, 1039540: 4543, 1043300: 5495,
    1051570: 7924, 1252380: 13686, 1252520: 13983, 2044450: 434,
    2048440: 1071, 2049480: 1253, 2050480: 1407,
}


def find_flag_blob(plain: bytes) -> Optional[int]:
    try:
        return parse_slot(plain).flag_offset
    except SaveError:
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
    blob = blob_offset if blob_offset is not None else find_flag_blob(plain)
    if blob is None or blob < 0 or blob + EVENT_FLAG_BLOCK_SIZE > len(plain):
        return None
    loc = flag_offset(flag_id)
    if loc is None:
        return None
    byte_off, bit = loc
    pos = blob + byte_off
    if pos < 0 or pos >= len(plain):
        return None
    return bool((plain[pos] >> bit) & 1)
