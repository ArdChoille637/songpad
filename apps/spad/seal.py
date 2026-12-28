# The cryptography of song packs and the lock: the song key, the keys of a pack, and
# the six-digit codes of authenticator apps (TOTP, RFC 6238) with base32 (RFC 4648).
# HMAC, HKDF and AES are in crypt.py, which the encrypted files on the card use as
# well. docs/song-pack.md says how the pieces are put together. Pure logic: the tests
# run it against the examples in those standards.
import hashlib
from spad.armor import B32, b32e, b32d  # noqa: F401  (base32 lives there)
from spad.crypt import rand, Mac, mac, hkdf, same, aes, Ctr  # noqa: F401

INFO = b"SongPad pack v1"


# ---- SHA-1, for the six-digit codes only, where the firmware has none ----------
def _sha1(data):
    h = [0x67452301, 0xEFCDAB89, 0x98BADCFE, 0x10325476, 0xC3D2E1F0]
    m = bytearray(data) + b"\x80"
    m += bytes(-(len(m) + 8) % 64) + (8 * len(data)).to_bytes(8, "big")
    for at in range(0, len(m), 64):
        w = [int.from_bytes(m[at + i:at + i + 4], "big") for i in range(0, 64, 4)]
        for i in range(16, 80):
            x = w[i - 3] ^ w[i - 8] ^ w[i - 14] ^ w[i - 16]
            w.append(((x << 1) | (x >> 31)) & 0xFFFFFFFF)
        a, b, c, d, e = h
        for i in range(80):
            if i < 20:
                f, k = (b & c) | (~b & d), 0x5A827999
            elif i < 40:
                f, k = b ^ c ^ d, 0x6ED9EBA1
            elif i < 60:
                f, k = (b & c) | (b & d) | (c & d), 0x8F1BBCDC
            else:
                f, k = b ^ c ^ d, 0xCA62C1D6
            t = (((a << 5) | (a >> 27)) + f + e + k + w[i]) & 0xFFFFFFFF
            a, b, c, d, e = t, a, ((b << 30) | (b >> 2)) & 0xFFFFFFFF, c, d
        h = [(x + y) & 0xFFFFFFFF for x, y in zip(h, (a, b, c, d, e))]
    return b"".join(x.to_bytes(4, "big") for x in h)


class _Sha1:
    def __init__(self, data=b""):
        self.d = bytes(data)

    def update(self, data):
        self.d += data

    def digest(self):
        return _sha1(self.d)


def sha1(data=b""):
    f = getattr(hashlib, "sha1", None)
    return f(data) if f else _Sha1(data)


# ---- the song key ---------------------------------------------------------------
# 24 random characters (120 bits) and one that catches a typing mistake, shown in
# fives: ABCDE-FGHIJ-KLMNO-PQRST-UVWXY. It is kept as a password, in the app that
# also shows the lock's codes.
def _mark(body):
    return B32[hashlib.sha256(body.encode()).digest()[0] & 31]


def new_key():
    body = b32e(rand(15))
    return body + _mark(body)


def key_ok(text):
    """The key as it is kept (25 characters), or None if it cannot be right."""
    k = "".join(c for c in str(text).upper() if c not in " -\t\r\n")
    k = k.replace("0", "O").replace("1", "I").replace("8", "B")
    if len(k) != 25:
        return None
    for c in k:
        if c not in B32:
            return None
    return k if _mark(k[:24]) == k[24] else None


def show_key(k):
    return "-".join(k[i:i + 5] for i in range(0, 25, 5))


def pack_keys(key, salt):
    """(the key that encrypts a pack, the key that signs it)."""
    k = hkdf(key.encode(), salt, INFO, 64)
    return k[:32], k[32:]


# ---- six-digit codes ----------------------------------------------------------------
def totp(secret, step):
    """The code an authenticator app shows in 30-second step `step` (= seconds since
    1970 // 30) for a secret given as bytes."""
    h = mac(secret, step.to_bytes(8, "big"), sha1)
    o = h[19] & 15
    return "%06d" % ((int.from_bytes(h[o:o + 4], "big") & 0x7FFFFFFF) % 1000000)
