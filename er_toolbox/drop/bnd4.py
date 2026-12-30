"""Minimal BND4 archive reader/writer for Elden Ring regulation.bin."""

from __future__ import annotations

from dataclasses import dataclass
import struct
from typing import List, Optional


class BND4Error(ValueError):
    """Raised when BND4 parsing or serialization fails."""


@dataclass
class BND4Entry:
    entry_id: int
    flags: int
    name: str
    data: bytes
    uncompressed_size: int = 0
    # Location/size of this entry's payload inside the parsed source archive.
    data_offset: int = -1
    original_size: int = -1


class BND4Archive:
    def __init__(
        self,
        *,
        version: bytes = b"07D7R6\x00\x00",
        format_flags: int = 0x74,
        unicode_names: bool = True,
        entries: Optional[List[BND4Entry]] = None,
        raw: Optional[bytes] = None,
    ) -> None:
        self.version = version
        self.format_flags = format_flags
        self.unicode_names = unicode_names
        self.entries: List[BND4Entry] = list(entries or [])
        # Original archive bytes; when present, serialize() splices modified
        # entry payloads in place so every header/hash-table byte stays intact.
        self.raw: Optional[bytes] = raw

    @classmethod
    def parse(cls, raw: bytes) -> "BND4Archive":
        if len(raw) < 0x40 or raw[:4] != b"BND4":
            raise BND4Error("Missing BND4 magic header.")
        file_count = struct.unpack_from("<i", raw, 0x0C)[0]
        version = raw[0x18:0x20]
        header_size = struct.unpack_from("<q", raw, 0x20)[0]
        # BND4 header layout (SoulsFormats): 0x30 unicode, 0x31 format, 0x32 extended, 0x38 hash table offset
        unicode_flag = bool(raw[0x30])
        format_flags = raw[0x31]

        entries: List[BND4Entry] = []
        pos = 0x40
        for idx in range(file_count):
            flags = raw[pos]
            comp_size = struct.unpack_from("<q", raw, pos + 8)[0]
            if header_size >= 36:
                uncomp_size = struct.unpack_from("<q", raw, pos + 16)[0]
                data_off = struct.unpack_from("<I", raw, pos + 24)[0]
                entry_id = struct.unpack_from("<i", raw, pos + 28)[0]
                name_off = struct.unpack_from("<I", raw, pos + 32)[0]
            else:
                uncomp_size = comp_size
                data_off = struct.unpack_from("<I", raw, pos + 16)[0]
                entry_id = idx
                name_off = struct.unpack_from("<I", raw, pos + 20)[0]

            if unicode_flag:
                name = _read_utf16z(raw, name_off)
            else:
                end = raw.find(b"\x00", name_off)
                name = raw[name_off:end].decode("ascii", errors="replace") if end >= 0 else ""

            data = raw[data_off : data_off + comp_size]
            entries.append(
                BND4Entry(
                    entry_id=entry_id,
                    flags=flags,
                    name=name,
                    data=data,
                    uncompressed_size=uncomp_size,
                    data_offset=data_off,
                    original_size=comp_size,
                )
            )
            pos += header_size
        return cls(
            version=version,
            format_flags=format_flags,
            unicode_names=unicode_flag,
            entries=entries,
            raw=bytes(raw),
        )

    def find_entry(self, suffix: str) -> Optional[BND4Entry]:
        low = suffix.lower()
        for entry in self.entries:
            if entry.name.lower().endswith(low):
                return entry
        return None

    def can_patch_in_place(self) -> bool:
        if self.raw is None:
            return False
        for entry in self.entries:
            if entry.data_offset < 0 or entry.original_size != len(entry.data):
                return False
            if entry.data_offset + len(entry.data) > len(self.raw):
                return False
        return True

    def serialize(self) -> bytes:
        if self.can_patch_in_place():
            out = bytearray(self.raw)  # type: ignore[arg-type]
            for entry in self.entries:
                out[entry.data_offset : entry.data_offset + len(entry.data)] = entry.data
            return bytes(out)
        if self.raw is not None:
            raise BND4Error(
                "Entry size changed; rebuilding a game BND4 would drop its hash table and is not supported."
            )
        return self._rebuild()

    def _rebuild(self) -> bytes:
        """Build a fresh little-endian BND4 (no hash table). Used for synthetic archives only."""
        header_size = 36
        file_count = len(self.entries)
        header = bytearray(0x40)
        header[0:4] = b"BND4"
        header[0x09] = 0  # BigEndian = false
        header[0x0A] = 1  # stored inverted: BitBigEndian = false
        struct.pack_into("<i", header, 0x0C, file_count)
        struct.pack_into("<q", header, 0x10, 0x40)
        header[0x18:0x20] = (self.version + b"\x00" * 8)[:8]
        struct.pack_into("<q", header, 0x20, header_size)
        header[0x30] = 1 if self.unicode_names else 0
        header[0x31] = self.format_flags
        header[0x32] = 0  # no extended hash table

        entries_table_off = 0x40
        names_off = entries_table_off + file_count * header_size
        encoded_names: List[bytes] = []
        name_offsets: List[int] = []
        cur = names_off
        for entry in self.entries:
            name_offsets.append(cur)
            if self.unicode_names:
                enc = entry.name.encode("utf-16-le") + b"\x00\x00"
            else:
                enc = entry.name.encode("ascii", errors="replace") + b"\x00"
            encoded_names.append(enc)
            cur += len(enc)

        data_start = (cur + 15) & ~15
        struct.pack_into("<q", header, 0x28, data_start)

        data_offsets: List[int] = []
        cur_data = data_start
        for entry in self.entries:
            data_offsets.append(cur_data)
            cur_data = ((cur_data + len(entry.data)) + 15) & ~15

        out = bytearray(cur_data)
        out[0:0x40] = header
        pos = entries_table_off
        for idx, entry in enumerate(self.entries):
            out[pos] = entry.flags
            struct.pack_into("<i", out, pos + 4, -1)
            struct.pack_into("<q", out, pos + 8, len(entry.data))
            struct.pack_into("<q", out, pos + 16, entry.uncompressed_size or len(entry.data))
            struct.pack_into("<I", out, pos + 24, data_offsets[idx])
            struct.pack_into("<i", out, pos + 28, entry.entry_id)
            struct.pack_into("<I", out, pos + 32, name_offsets[idx])
            pos += header_size

        for off, enc in zip(name_offsets, encoded_names):
            out[off : off + len(enc)] = enc

        for off, entry in zip(data_offsets, self.entries):
            out[off : off + len(entry.data)] = entry.data

        return bytes(out)


def _read_utf16z(buf: bytes, offset: int) -> str:
    chars: List[str] = []
    pos = offset
    while pos + 1 < len(buf):
        code = buf[pos] | (buf[pos + 1] << 8)
        if code == 0:
            break
        chars.append(chr(code))
        pos += 2
    return "".join(chars)
