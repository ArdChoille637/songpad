# The cryptography of song packs and the lock. Nothing here is home-made: it is
# SHA-256 and HMAC (RFC 2104), HKDF (RFC 5869), AES-256 in counter mode (FIPS 197,
# SP 800-38A), the six-digit codes of authenticator apps (TOTP, RFC 6238) and base32
# (RFC 4648), so any other program can do the same with its own library. docs/song-pack.md
# says how the pieces are put together. Pure logic: the tests run it against the
# examples in those standards.
import hashlib

B32 = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"
INFO = b"SongPad pack v1"


def rand(n):
    """n bytes nobody can guess (the PicoCalc's chip has a noise source for this)."""
    from os import urandom
    return urandom(n)


# ---- base32, without the "=" at the end ---------------------------------------
def b32e(data):
    out, acc, n = [], 0, 0
    for b in data:
        acc = (acc << 8) | b
        n += 8
        while n >= 5:
            n -= 5
            out.append(B32[(acc >> n) & 31])
        acc &= (1 << n) - 1
    if n:
        out.append(B32[(acc << (5 - n)) & 31])
    return "".join(out)


def b32d(text):
    acc = n = 0
    out = bytearray()
    for c in text:
        v = B32.find(c)
        if v < 0:
            raise ValueError("not base32")
        acc = (acc << 5) | v
        n += 5
        if n >= 8:
            n -= 8
            out.append((acc >> n) & 255)
            acc &= (1 << n) - 1
    return bytes(out)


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


# ---- HMAC and HKDF ---------------------------------------------------------------
class Mac:
    """HMAC, fed piece by piece. SHA-256 unless another hash is given."""

    def __init__(self, key, sha=None):
        self.sha = sha = sha or hashlib.sha256
        if len(key) > 64:
            key = sha(key).digest()
        key = key + bytes(64 - len(key))
        self.o = bytes(b ^ 0x5C for b in key)
        self.h = sha(bytes(b ^ 0x36 for b in key))

    def update(self, data):
        self.h.update(data)

    def digest(self):
        return self.sha(self.o + self.h.digest()).digest()


def mac(key, data, sha=None):
    m = Mac(key, sha)
    m.update(data)
    return m.digest()


def hkdf(key, salt, info, n):
    """n bytes of key material from a key (RFC 5869, with SHA-256)."""
    prk = mac(salt, key)
    out, t, i = b"", b"", 1
    while len(out) < n:
        t = mac(prk, t + info + bytes((i,)))
        out += t
        i += 1
    return out[:n]


def same(a, b):
    """Compares two checks without stopping at the first difference."""
    if len(a) != len(b):
        return False
    x = 0
    for i in range(len(a)):
        x |= a[i] ^ b[i]
    return x == 0


# ---- AES-256 ------------------------------------------------------------------
# Picoware's firmware has AES built in (cryptolib). The few lines below do the same
# in plain Python, slowly, for a firmware without it and for a computer.
_SB = _X2 = None


def _tables():
    global _SB, _X2
    sb, p, q = bytearray(256), 1, 1
    while True:
        p = (p ^ (p << 1) ^ (0x1B if p & 0x80 else 0)) & 0xFF
        q ^= q << 1
        q ^= q << 2
        q ^= q << 4
        q &= 0xFF
        if q & 0x80:
            q ^= 0x09
        x = q ^ (q << 1 | q >> 7) ^ (q << 2 | q >> 6) ^ (q << 3 | q >> 5) ^ (q << 4 | q >> 4)
        sb[p] = (x ^ 0x63) & 0xFF
        if p == 1:
            break
    sb[0] = 0x63
    _SB = bytes(sb)
    _X2 = bytes(((a << 1) ^ (0x1B if a & 0x80 else 0)) & 0xFF for a in range(256))


class _Aes:
    def __init__(self, key):
        if _SB is None:
            _tables()
        w, sb, rc = bytearray(key) + bytearray(208), _SB, 1
        for i in range(32, 240, 4):
            t = w[i - 4:i]
            if i % 32 == 0:
                t = bytes((sb[t[1]] ^ rc, sb[t[2]], sb[t[3]], sb[t[0]]))
                rc = _X2[rc]
            elif i % 32 == 16:
                t = bytes(sb[x] for x in t)
            for j in range(4):
                w[i + j] = w[i - 32 + j] ^ t[j]
        self.w = bytes(w)

    def encrypt(self, data):
        out = bytearray(data)
        w, sb, x2 = self.w, _SB, _X2
        for at in range(0, len(out), 16):
            s = [out[at + i] ^ w[i] for i in range(16)]
            for r in range(16, 240, 16):
                t = (sb[s[0]], sb[s[5]], sb[s[10]], sb[s[15]], sb[s[4]], sb[s[9]], sb[s[14]],
                     sb[s[3]], sb[s[8]], sb[s[13]], sb[s[2]], sb[s[7]], sb[s[12]], sb[s[1]],
                     sb[s[6]], sb[s[11]])
                if r == 224:
                    s = [t[i] ^ w[r + i] for i in range(16)]
                    break
                for c in (0, 4, 8, 12):
                    a, b, d, e = t[c], t[c + 1], t[c + 2], t[c + 3]
                    x = a ^ b ^ d ^ e
                    s[c] = a ^ x ^ x2[a ^ b] ^ w[r + c]
                    s[c + 1] = b ^ x ^ x2[b ^ d] ^ w[r + c + 1]
                    s[c + 2] = d ^ x ^ x2[d ^ e] ^ w[r + c + 2]
                    s[c + 3] = e ^ x ^ x2[e ^ a] ^ w[r + c + 3]
            out[at:at + 16] = bytes(s)
        return bytes(out)


def aes(key, plain=False):
    """Something with encrypt(whole 16-byte blocks) for a 32-byte key."""
    if not plain:
        try:
            from cryptolib import aes as native
            return native(key, 1)  # 1 = each block by itself; the counting is done here
        except ImportError:
            pass
    return _Aes(key)


class Ctr:
    """AES-256 in counter mode: run() both encrypts and decrypts. The counter is a
    16-byte number, highest byte first, that goes up by one for every block."""

    def __init__(self, key, start=0, plain=False):
        self.aes = aes(key, plain)
        self.n = start
        self.ks, self.k = b"", 0

    def run(self, buf):
        """Changes the bytearray `buf` in place."""
        n, ks, k, i = len(buf), self.ks, self.k, 0
        while i < n:
            if k == len(ks):
                blocks = min(32, (n - i + 15) // 16)
                ks = self.aes.encrypt(b"".join(
                    ((self.n + j) & ((1 << 128) - 1)).to_bytes(16, "big") for j in range(blocks)))
                self.n += blocks
                k = 0
            m = min(n - i, len(ks) - k)
            for j in range(m):
                buf[i + j] ^= ks[k + j]
            i += m
            k += m
        self.ks, self.k = ks, k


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
