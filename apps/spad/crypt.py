# The building blocks of SongPad's encryption, for song packs (seal.py) and for the
# files on the card (vault.py). Nothing here is home-made: SHA-256 and HMAC (RFC 2104),
# HKDF (RFC 5869) and AES-256 in counter mode (FIPS 197, SP 800-38A), so any other
# program can do the same with its own library. Pure logic: the tests run it against
# the examples in those standards.
import hashlib


def rand(n):
    """n bytes nobody can guess (the PicoCalc's chip has a noise source for this)."""
    from os import urandom
    return urandom(n)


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


# ---- AES-256 in counter mode ----------------------------------------------------
def aes(key, plain=False):
    """Something with encrypt(whole 16-byte blocks) for a 32-byte key."""
    if not plain:
        try:
            from cryptolib import aes as native
            return native(key, 1)  # 1 = each block by itself; the counting is done here
        except ImportError:
            pass
    from spad.aes_py import Aes  # (plain Python, slow: a firmware without AES, a computer)
    return Aes(key)


class Ctr:
    """AES-256 in counter mode: run() both encrypts and decrypts. The counter is a
    16-byte number, highest byte first, that goes up by one for every block."""

    def __init__(self, key, start=0, plain=False):
        self.aes = aes(key, plain)
        self.n = start
        self.ks, self.k = b"", 0

    def run(self, buf, n=-1):
        """Changes the bytearray `buf` in place (its first n bytes, when n is given)."""
        if n < 0:
            n = len(buf)
        ks, k, i, num = self.ks, self.k, 0, int.from_bytes
        while i < n:
            if k == len(ks):
                blocks = min(32, (n - i + 15) // 16)
                ks = self.aes.encrypt(b"".join(
                    ((self.n + j) & ((1 << 128) - 1)).to_bytes(16, "big") for j in range(blocks)))
                self.n += blocks
                k = 0
            m = min(n - i, len(ks) - k)
            # (as two long numbers: the firmware does that at once, not byte by byte)
            buf[i:i + m] = (num(buf[i:i + m], "big") ^ num(ks[k:k + m], "big")).to_bytes(m, "big")
            i += m
            k += m
        self.ks, self.k = ks, k
