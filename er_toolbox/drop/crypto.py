"""AES-256-CBC cryptography for Elden Ring regulation.bin.

Uses `cryptography` or Windows native `bcrypt.dll` when available, with a
pure-Python FIPS-197 AES-256-CBC fallback so the tool works with zero extra
dependencies.
"""

from __future__ import annotations

import os
from typing import Tuple

# Official Elden Ring regulation.bin AES-256-CBC key (32 bytes)
ER_REGULATION_KEY: bytes = bytes(
    [
        0x99, 0xBF, 0xFC, 0x36, 0x6A, 0x6B, 0xC8, 0xC6,
        0xF5, 0x82, 0x7D, 0x09, 0x36, 0x02, 0xD6, 0x76,
        0xC4, 0x28, 0x92, 0xA0, 0x1C, 0x20, 0x7F, 0xB0,
        0x24, 0xD3, 0xAF, 0x4E, 0x49, 0x3F, 0xEF, 0x99,
    ]
)
AES_BLOCK_SIZE: int = 16


class CryptoError(RuntimeError):
    """Raised when AES encryption/decryption fails."""


# Pure-Python AES-256 fallback tables
_SBOX = (
    0x63, 0x7C, 0x77, 0x7B, 0xF2, 0x6B, 0x6F, 0xC5, 0x30, 0x01, 0x67, 0x2B, 0xFE, 0xD7, 0xAB, 0x76,
    0xCA, 0x82, 0xC9, 0x7D, 0xFA, 0x59, 0x47, 0xF0, 0xAD, 0xD4, 0xA2, 0xAF, 0x9C, 0xA4, 0x72, 0xC0,
    0xB7, 0xFD, 0x93, 0x26, 0x36, 0x3F, 0xF7, 0xCC, 0x34, 0xA5, 0xE5, 0xF1, 0x71, 0xD8, 0x31, 0x15,
    0x04, 0xC7, 0x23, 0xC3, 0x18, 0x96, 0x05, 0x9A, 0x07, 0x12, 0x80, 0xE2, 0xEB, 0x27, 0xB2, 0x75,
    0x09, 0x83, 0x2C, 0x1A, 0x1B, 0x6E, 0x5A, 0xA0, 0x52, 0x3B, 0xD6, 0xB3, 0x29, 0xE3, 0x2F, 0x84,
    0x53, 0xD1, 0x00, 0xED, 0x20, 0xFC, 0xB1, 0x5B, 0x6A, 0xCB, 0xBE, 0x39, 0x4A, 0x4C, 0x58, 0xCF,
    0xD0, 0xEF, 0xAA, 0xFB, 0x43, 0x4D, 0x33, 0x85, 0x45, 0xF9, 0x02, 0x7F, 0x50, 0x3C, 0x9F, 0xA8,
    0x51, 0xA3, 0x40, 0x8F, 0x92, 0x9D, 0x38, 0xF5, 0xBC, 0xB6, 0xDA, 0x21, 0x10, 0xFF, 0xF3, 0xD2,
    0xCD, 0x0C, 0x13, 0xEC, 0x5F, 0x97, 0x44, 0x17, 0xC4, 0xA7, 0x7E, 0x3D, 0x64, 0x5D, 0x19, 0x73,
    0x60, 0x81, 0x4F, 0xDC, 0x22, 0x2A, 0x90, 0x88, 0x46, 0xEE, 0xB8, 0x14, 0xDE, 0x5E, 0x0B, 0xDB,
    0xE0, 0x32, 0x3A, 0x0A, 0x49, 0x06, 0x24, 0x5C, 0xC2, 0xD3, 0xAC, 0x62, 0x91, 0x95, 0xE4, 0x79,
    0xE7, 0xC8, 0x37, 0x6D, 0x8D, 0xD5, 0x4E, 0xA9, 0x6C, 0x56, 0xF4, 0xEA, 0x65, 0x7A, 0xAE, 0x08,
    0xBA, 0x78, 0x25, 0x2E, 0x1C, 0xA6, 0xB4, 0xC6, 0xE8, 0xDD, 0x74, 0x1F, 0x4B, 0xBD, 0x8B, 0x8A,
    0x70, 0x3E, 0xB5, 0x66, 0x48, 0x03, 0xF6, 0x0E, 0x61, 0x35, 0x57, 0xB9, 0x86, 0xC1, 0x1D, 0x9E,
    0xE1, 0xF8, 0x98, 0x11, 0x69, 0xD9, 0x8E, 0x94, 0x9B, 0x1E, 0x87, 0xE9, 0xCE, 0x55, 0x28, 0xDF,
    0x8C, 0xA1, 0x89, 0x0D, 0xBF, 0xE6, 0x42, 0x68, 0x41, 0x99, 0x2D, 0x0F, 0xB0, 0x54, 0xBB, 0x16,
)
_INV_SBOX = tuple(_SBOX.index(i) for i in range(256))
_RCON = (0x00, 0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1B, 0x36)


def _xtime(a: int) -> int:
    return ((a << 1) ^ 0x1B) & 0xFF if (a & 0x80) else (a << 1)


def _gmul(a: int, b: int) -> int:
    p = 0
    for _ in range(8):
        if b & 1:
            p ^= a
        a = _xtime(a)
        b >>= 1
    return p


def _aes256_expand_key(key: bytes) -> list[bytes]:
    if len(key) != 32:
        raise CryptoError(f"AES-256 key must be 32 bytes, got {len(key)}")
    w = [list(key[i : i + 4]) for i in range(0, 32, 4)]
    for i in range(8, 60):
        temp = list(w[i - 1])
        if i % 8 == 0:
            temp = [_SBOX[temp[1]] ^ _RCON[i // 8], _SBOX[temp[2]], _SBOX[temp[3]], _SBOX[temp[0]]]
        elif i % 8 == 4:
            temp = [_SBOX[b] for b in temp]
        prev = w[i - 8]
        w.append([prev[j] ^ temp[j] for j in range(4)])
    return [bytes(b for c in range(4) for b in w[r * 4 + c]) for r in range(15)]


def _encrypt_block_py(block: bytes, rks: list[bytes]) -> bytes:
    s = bytearray(b ^ k for b, k in zip(block, rks[0]))
    for r in range(1, 14):
        t0, t1, t2, t3 = _SBOX[s[0]], _SBOX[s[5]], _SBOX[s[10]], _SBOX[s[15]]
        t4, t5, t6, t7 = _SBOX[s[4]], _SBOX[s[9]], _SBOX[s[14]], _SBOX[s[3]]
        t8, t9, t10, t11 = _SBOX[s[8]], _SBOX[s[13]], _SBOX[s[2]], _SBOX[s[7]]
        t12, t13, t14, t15 = _SBOX[s[12]], _SBOX[s[1]], _SBOX[s[6]], _SBOX[s[11]]
        rk = rks[r]
        for col, (a0, a1, a2, a3) in enumerate(((t0, t1, t2, t3), (t4, t5, t6, t7), (t8, t9, t10, t11), (t12, t13, t14, t15))):
            tt = a0 ^ a1 ^ a2 ^ a3
            base = col * 4
            s[base] = a0 ^ tt ^ _xtime(a0 ^ a1) ^ rk[base]
            s[base + 1] = a1 ^ tt ^ _xtime(a1 ^ a2) ^ rk[base + 1]
            s[base + 2] = a2 ^ tt ^ _xtime(a2 ^ a3) ^ rk[base + 2]
            s[base + 3] = a3 ^ tt ^ _xtime(a3 ^ a0) ^ rk[base + 3]
    rk = rks[14]
    idx = (0, 5, 10, 15, 4, 9, 14, 3, 8, 13, 2, 7, 12, 1, 6, 11)
    return bytes(_SBOX[s[idx[i]]] ^ rk[i] for i in range(16))


def _decrypt_block_py(block: bytes, rks: list[bytes]) -> bytes:
    s = bytearray(b ^ k for b, k in zip(block, rks[14]))
    inv_idx = (0, 13, 10, 7, 4, 1, 14, 11, 8, 5, 2, 15, 12, 9, 6, 3)
    for r in range(13, 0, -1):
        rk = rks[r]
        t = [_INV_SBOX[s[inv_idx[i]]] ^ rk[i] for i in range(16)]
        for col in range(4):
            b = col * 4
            a0, a1, a2, a3 = t[b], t[b + 1], t[b + 2], t[b + 3]
            s[b] = _gmul(a0, 14) ^ _gmul(a1, 11) ^ _gmul(a2, 13) ^ _gmul(a3, 9)
            s[b + 1] = _gmul(a0, 9) ^ _gmul(a1, 14) ^ _gmul(a2, 11) ^ _gmul(a3, 13)
            s[b + 2] = _gmul(a0, 13) ^ _gmul(a1, 9) ^ _gmul(a2, 14) ^ _gmul(a3, 11)
            s[b + 3] = _gmul(a0, 11) ^ _gmul(a1, 13) ^ _gmul(a2, 9) ^ _gmul(a3, 14)
    rk = rks[0]
    return bytes(_INV_SBOX[s[inv_idx[i]]] ^ rk[i] for i in range(16))


def aes256_cbc_decrypt(key: bytes, iv: bytes, ciphertext: bytes) -> bytes:
    if len(ciphertext) % AES_BLOCK_SIZE != 0:
        raise CryptoError("Ciphertext length must be a multiple of 16 bytes.")
    try:
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

        dec = Cipher(algorithms.AES(key), modes.CBC(iv)).decryptor()
        return dec.update(ciphertext) + dec.finalize()
    except Exception:
        rks = _aes256_expand_key(key)
        out = bytearray(len(ciphertext))
        prev = iv
        for off in range(0, len(ciphertext), 16):
            blk = ciphertext[off : off + 16]
            plain = _decrypt_block_py(blk, rks)
            for j in range(16):
                out[off + j] = plain[j] ^ prev[j]
            prev = blk
        return bytes(out)


def aes256_cbc_encrypt(key: bytes, iv: bytes, plaintext: bytes) -> bytes:
    if len(plaintext) % AES_BLOCK_SIZE != 0:
        raise CryptoError("Plaintext length must be a multiple of 16 bytes.")
    try:
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

        enc = Cipher(algorithms.AES(key), modes.CBC(iv)).encryptor()
        return enc.update(plaintext) + enc.finalize()
    except Exception:
        rks = _aes256_expand_key(key)
        out = bytearray(len(plaintext))
        prev = iv
        for off in range(0, len(plaintext), 16):
            xored = bytes(plaintext[off + j] ^ prev[j] for j in range(16))
            blk = _encrypt_block_py(xored, rks)
            out[off : off + 16] = blk
            prev = blk
        return bytes(out)


def detect_padding_mode(decrypted: bytes) -> str:
    if not decrypted:
        return "zero"
    last = decrypted[-1]
    if 1 <= last <= 16 and decrypted.endswith(bytes([last]) * last):
        return "pkcs7"
    return "zero"


def decrypt_er_regulation(raw: bytes, key: bytes = ER_REGULATION_KEY) -> Tuple[bytes, bytes, str]:
    """Decrypt Elden Ring regulation.bin -> (iv, decrypted_bytes, padding_mode)."""
    if len(raw) < 32 or (len(raw) - 16) % 16 != 0:
        raise CryptoError("Invalid regulation.bin size for AES-256-CBC.")
    iv = raw[:16]
    ct = raw[16:]
    plain = aes256_cbc_decrypt(key, iv, ct)
    if plain[:4] != b"DCX\x00" and plain[:4] != b"BND4":
        raise CryptoError("Decrypted regulation.bin does not start with DCX or BND4 magic.")
    return iv, plain, detect_padding_mode(plain)


def encrypt_er_regulation(
    plaintext: bytes,
    *,
    iv: bytes | None = None,
    padding_mode: str = "zero",
    key: bytes = ER_REGULATION_KEY,
) -> bytes:
    """Encrypt a DCX/BND4 payload back into Elden Ring regulation.bin format."""
    if iv is None:
        iv = os.urandom(16)
    rem = len(plaintext) % 16
    if padding_mode == "pkcs7":
        pad_len = 16 - rem
        padded = plaintext + bytes([pad_len]) * pad_len
    else:
        pad_len = (16 - rem) % 16
        padded = plaintext + (b"\x00" * pad_len)
    return iv + aes256_cbc_encrypt(key, iv, padded)
