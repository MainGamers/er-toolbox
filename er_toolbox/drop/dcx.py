"""DCX container decompression & recompression for Elden Ring (DFLT/zlib, KRAK/Oodle, ZSTD)."""

from __future__ import annotations

import ctypes
from pathlib import Path
import struct
from typing import Optional, Tuple
import zlib


class DCXError(ValueError):
    """Raised when DCX parsing, decompression, or recompression fails."""


_OODLE_DLL_CACHE: dict[str, ctypes.CDLL] = {}


def _load_zstd():
    """Return a zstd module providing compress/decompress (Python 3.14 stdlib or zstandard)."""
    try:
        from compression import zstd as std_zstd  # type: ignore[import-not-found]

        return ("stdlib", std_zstd)
    except ImportError:
        pass
    try:
        import zstandard  # type: ignore[import-not-found]

        return ("zstandard", zstandard)
    except ImportError as exc:
        raise DCXError(
            "ZSTD DCX support requires Python 3.14+ (compression.zstd) or the 'zstandard' package."
        ) from exc


def _load_oodle(oodle_dll: Optional[Path] = None) -> ctypes.CDLL:
    candidates = []
    if oodle_dll is not None:
        candidates.append(oodle_dll)
    from .locate import find_oodle_dll

    found = find_oodle_dll()
    if found is not None:
        candidates.append(found)

    for path in candidates:
        if path and path.is_file():
            key = str(path.resolve()).lower()
            if key not in _OODLE_DLL_CACHE:
                _OODLE_DLL_CACHE[key] = ctypes.CDLL(str(path))
            return _OODLE_DLL_CACHE[key]
    raise DCXError("oo2core_6_win64.dll not found in Elden Ring Game directory.")


def is_dcx(data: bytes) -> bool:
    return len(data) >= 0x4C and data[:4] == b"DCX\x00"


def decompress_dcx(data: bytes, *, oodle_dll: Optional[Path] = None) -> Tuple[bytes, str]:
    """Decompress a DCX container -> ``(payload_bytes, algo)`` where algo is 'DFLT', 'KRAK', or 'ZSTD'."""
    if not is_dcx(data):
        return data, "RAW"

    dcs_off = data.find(b"DCS\x00", 0, 0x40)
    dcp_off = data.find(b"DCP\x00", 0, 0x40)
    dca_off = data.find(b"DCA\x00", 0, 0x60)
    if dcs_off < 0 or dcp_off < 0 or dca_off < 0:
        raise DCXError("Malformed DCX header.")

    uncomp_size, comp_size = struct.unpack_from(">II", data, dcs_off + 4)
    algo = data[dcp_off + 4 : dcp_off + 8].decode("ascii", errors="replace")
    payload_off = dca_off + 8
    comp_bytes = data[payload_off : payload_off + comp_size]

    if algo == "DFLT":
        out = zlib.decompress(comp_bytes)
        return out, "DFLT"
    if algo == "ZSTD":
        kind, mod = _load_zstd()
        if kind == "stdlib":
            out = mod.decompress(comp_bytes)
        else:
            out = mod.ZstdDecompressor().decompress(comp_bytes, max_output_size=max(uncomp_size, 1))
        if uncomp_size and len(out) != uncomp_size:
            raise DCXError(f"ZSTD decompress size mismatch (expected {uncomp_size}, got {len(out)}).")
        return out, "ZSTD"
    if algo == "KRAK":
        dll = _load_oodle(oodle_dll)
        out_buf = ctypes.create_string_buffer(uncomp_size)
        dec_fn = dll.OodleLZ_Decompress
        dec_fn.argtypes = [
            ctypes.c_char_p,
            ctypes.c_size_t,
            ctypes.c_char_p,
            ctypes.c_size_t,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_void_p,
            ctypes.c_size_t,
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_size_t,
            ctypes.c_int,
        ]
        dec_fn.restype = ctypes.c_ssize_t
        res = dec_fn(comp_bytes, len(comp_bytes), out_buf, uncomp_size, 1, 1, 0, None, 0, None, None, None, 0, 3)
        if res != uncomp_size:
            raise DCXError(f"OodleLZ_Decompress failed (expected {uncomp_size}, got {res}).")
        return out_buf.raw, "KRAK"
    raise DCXError(f"Unsupported DCX compression algorithm: {algo!r}")


def compress_dcx_dflt(payload: bytes) -> bytes:
    """Wrap raw payload into a standard DCX-DFLT (zlib) container."""
    comp = zlib.compress(payload, level=6)
    header = bytearray()
    header += b"DCX\x00"
    header += struct.pack(">IIIII", 0x10000, 0x18, 0x24, 0x24, 0x2C)
    header += b"DCS\x00"
    header += struct.pack(">II", len(payload), len(comp))
    header += b"DCP\x00DFLT"
    header += struct.pack(">IIIIII", 0x20, 0x09000000, 0, 0, 0, 0x00010100)
    header += b"DCA\x00"
    header += struct.pack(">I", 0x8)
    return bytes(header) + comp


def compress_dcx_zstd(payload: bytes, *, level: int = 15) -> bytes:
    """Wrap raw payload into a standard Elden Ring 1.12+ DCX-ZSTD container.

    Matches the SoulsFormats / Smithbox / WitchyBND ZSTD profile required by
    Elden Ring's built-in decompressor:
      - windowLog = 16 (64 KiB window & max block size; larger windows emit
        128 KiB blocks and trigger DL_PANIC / 0xc0000005 on game startup)
      - contentSizeFlag = 0, checksumFlag = 0, dictIDFlag = 0
      - compression level = 15
    """
    kind, mod = _load_zstd()
    if kind == "stdlib":
        CP = mod.CompressionParameter
        options = {
            CP.compression_level: level,
            CP.window_log: 16,
            CP.content_size_flag: 0,
            CP.checksum_flag: 0,
            CP.dict_id_flag: 0,
        }
        comp = mod.compress(payload, options=options)
    else:
        params = mod.ZstdCompressionParameters.from_level(
            level, window_log=16, write_content_size=False, write_checksum=False, write_dict_id=False
        )
        comp = mod.ZstdCompressor(compression_params=params).compress(payload)
    header = bytearray()
    header += b"DCX\x00"
    header += struct.pack(">IIIII", 0x11000, 0x18, 0x24, 0x44, 0x4C)
    header += b"DCS\x00"
    header += struct.pack(">II", len(payload), len(comp))
    header += b"DCP\x00ZSTD"
    # Elden Ring 1.12+ ZSTD header: 0x20, 0x15000000 (level 21 marker), 0, 0, 0, 0x00010100
    header += struct.pack(">IIIIII", 0x20, 0x15000000, 0, 0, 0, 0x00010100)
    header += b"DCA\x00"
    header += struct.pack(">I", 0x8)
    return bytes(header) + comp


def compress_dcx_krak(payload: bytes, *, oodle_dll: Optional[Path] = None) -> bytes:
    """Wrap raw payload into a standard Elden Ring DCX-KRAK (Oodle Kraken) container."""
    dll = _load_oodle(oodle_dll)
    bound_fn = dll.OodleLZ_GetCompressedBufferSizeNeeded
    bound_fn.argtypes = [ctypes.c_int, ctypes.c_size_t]
    bound_fn.restype = ctypes.c_size_t
    # OodleLZ_Compressor_Kraken = 8, level 6 (Optimal2)
    max_size = int(bound_fn(8, len(payload)))
    out_buf = ctypes.create_string_buffer(max_size)
    comp_fn = dll.OodleLZ_Compress
    comp_fn.argtypes = [
        ctypes.c_int,
        ctypes.c_char_p,
        ctypes.c_size_t,
        ctypes.c_char_p,
        ctypes.c_int,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_size_t,
    ]
    comp_fn.restype = ctypes.c_ssize_t
    comp_len = int(comp_fn(8, payload, len(payload), out_buf, 6, None, None, None, None, 0))
    if comp_len <= 0:
        raise DCXError(f"OodleLZ_Compress failed with code {comp_len}.")
    comp = out_buf.raw[:comp_len]
    header = bytearray()
    header += b"DCX\x00"
    header += struct.pack(">IIIII", 0x11000, 0x18, 0x24, 0x44, 0x4C)
    header += b"DCS\x00"
    header += struct.pack(">II", len(payload), len(comp))
    header += b"DCP\x00KRAK"
    header += struct.pack(">IIIIII", 0x20, 0x06000000, 0, 0, 0, 0x00010100)
    header += b"DCA\x00"
    header += struct.pack(">I", 0x8)
    return bytes(header) + comp


def compress_dcx(payload: bytes, algo: str = "DFLT", *, oodle_dll: Optional[Path] = None) -> bytes:
    if algo == "ZSTD":
        return compress_dcx_zstd(payload)
    if algo == "KRAK":
        return compress_dcx_krak(payload, oodle_dll=oodle_dll)
    if algo == "DFLT":
        return compress_dcx_dflt(payload)
    return payload
