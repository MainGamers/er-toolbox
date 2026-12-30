"""Minimal FromSoftware PARAM binary table parser with in-place row patching."""

from __future__ import annotations

from dataclasses import dataclass
import struct
from typing import List


class ParamError(ValueError):
    """Raised when a PARAM binary fails validation."""


@dataclass
class ParamRow:
    row_id: int
    data_offset: int
    name_offset: int


class ParamFile:
    def __init__(self, raw: bytes) -> None:
        if len(raw) < 0x40:
            raise ParamError("PARAM buffer too small.")
        self.buf = bytearray(raw)
        self.strings_offset = struct.unpack_from("<I", self.buf, 0x00)[0]
        self.row_count = struct.unpack_from("<H", self.buf, 0x0A)[0]
        self.param_type = self.buf[0x0C:0x2C].split(b"\x00", 1)[0].decode("ascii", errors="replace")
        self.format_2d = self.buf[0x2D]
        self.format_2e = self.buf[0x2E]

        # Standard 64-bit PARAM header (0x40 bytes, 24-byte row descriptors)
        header_len = 0x40 if (self.format_2d & 0x04) else 0x30
        row_desc_size = 24 if (self.format_2d & 0x04) else 12

        self.rows: List[ParamRow] = []
        pos = header_len
        for _ in range(self.row_count):
            if row_desc_size == 24:
                row_id, data_off, name_off = struct.unpack_from("<qqq", self.buf, pos)
            else:
                row_id, data_off, name_off = struct.unpack_from("<iII", self.buf, pos)
            self.rows.append(ParamRow(row_id=row_id, data_offset=data_off, name_offset=name_off))
            pos += row_desc_size

        if len(self.rows) >= 2:
            self.row_size = self.rows[1].data_offset - self.rows[0].data_offset
        elif len(self.rows) == 1:
            end = self.strings_offset if self.strings_offset > self.rows[0].data_offset else len(self.buf)
            self.row_size = end - self.rows[0].data_offset
        else:
            self.row_size = 0

    def get_row_bytes(self, row: ParamRow) -> bytes:
        return bytes(self.buf[row.data_offset : row.data_offset + self.row_size])

    def set_row_bytes(self, row: ParamRow, data: bytes) -> None:
        if len(data) != self.row_size:
            raise ParamError(f"Row size mismatch: expected {self.row_size}, got {len(data)}")
        self.buf[row.data_offset : row.data_offset + self.row_size] = data

    def to_bytes(self) -> bytes:
        return bytes(self.buf)
