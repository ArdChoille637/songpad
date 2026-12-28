# The files on the card, encrypted: every song, idea, set, revision and the settings.
# A passphrase that is typed when SongPad opens, and is kept nowhere, gives the key.
# docs/vault.md says how a file is put together, and tools/vault.py opens a card on a
# computer with nothing but the passphrase.
#
# A sealed file is text: "SPV1", then base64 of
#     salt 16 | rounds 4 | wrapped key 32 | its check 16 | start 16 | the text | check 16
# The first four parts are the same in every file of a card, so any one file can be
# opened with the passphrase alone: no file can lock the others out by being lost.
#   passphrase --PBKDF2-HMAC-SHA256(salt, rounds)--> 32 bytes --HKDF--> two keys that
#   unwrap the card's key (AES-256 counter mode, HMAC-SHA256 check) --HKDF--> two keys
#   for the files: AES-256 counter mode from a start that is new for each write, and
#   HMAC-SHA256 over all that comes before the last check.
# Pure logic: the store hands in what reads and writes the card.
import hashlib
from binascii import a2b_base64, b2a_base64
from spad.crypt import Mac, mac, hkdf, same, Ctr, rand

MAGIC = b"SPV1"
HEAD = 68          # bytes that every sealed file of a card begins with
PRE = HEAD + 16    # ... and the 16 that the counting of this one file starts from
AT = 4 + PRE * 4 // 3  # where, in the file's text, the encrypted text begins
CHUNK = 4096       # characters of a file read at a time
STEP = 2304        # characters of text sealed at a time
LOW, HIGH = 6000, 400000  # rounds: no fewer, no more


class Bad(Exception):
    """Not a file of this card's key, or not as it was written."""


class Stretch:
    """The passphrase made into 32 bytes, slowly on purpose: PBKDF2-HMAC-SHA256
    (RFC 8018), a few rounds at a time so that the screen can show how far it is."""

    def __init__(self, phrase, salt, n):
        key = phrase.encode() if isinstance(phrase, str) else phrase
        if len(key) > 64:
            key = hashlib.sha256(key).digest()
        key = key + bytes(64 - len(key))
        self.i = bytes(b ^ 0x36 for b in key)
        self.o = bytes(b ^ 0x5C for b in key)
        self.n = n
        self.left = n
        self.u = salt + b"\x00\x00\x00\x01"
        self.t = 0

    def step(self, rounds=150):
        """True once all rounds are done."""
        sha, i, o, u, t, num = hashlib.sha256, self.i, self.o, self.u, self.t, int.from_bytes
        k = min(rounds, self.left)
        for _ in range(k):
            u = sha(o + sha(i + u).digest()).digest()
            t ^= num(u, "big")
        self.u, self.t = u, t
        self.left -= k
        return self.left <= 0

    def key(self):
        return self.t.to_bytes(32, "big")


def _wrap_keys(kek, salt):
    k = hkdf(kek, salt, b"SongPad vault v1 wrap", 64)
    return k[:32], k[32:]


def make(kek, salt, n):
    """A new key for a card, wrapped with what the passphrase gave: (the 68 bytes that
    every file will begin with, the Box that seals and opens files)."""
    key = rand(32)
    m = bytearray(key)
    ek, mk = _wrap_keys(kek, salt)
    Ctr(ek).run(m)
    body = salt + n.to_bytes(4, "big") + bytes(m)
    head = body + mac(mk, MAGIC + body)[:16]
    return head, Box(head, key)


def unwrap(kek, head):
    """The Box of a card, or None: the passphrase was not the one."""
    ek, mk = _wrap_keys(kek, head[:16])
    if len(head) != HEAD or not same(mac(mk, MAGIC + head[:52])[:16], head[52:]):
        return None
    m = bytearray(head[20:52])
    Ctr(ek).run(m)
    return Box(head, bytes(m))


def rounds(head):
    return int.from_bytes(head[16:20], "big")


def head_of(text):
    """The 68 bytes at the start of a sealed file's text, or None."""
    try:
        if bytes(text[:4]) == MAGIC:
            head = a2b_base64(bytes(text[4:AT]))[:HEAD]
            if len(head) == HEAD and LOW // 6 <= rounds(head) <= HIGH * 4:
                return head
    except Exception:
        pass
    return None


class Box:
    """The keys of an open card. Kept in memory while SongPad runs, never written."""

    def __init__(self, head, key):
        k = hkdf(key, head[:16], b"SongPad vault v1 file", 64)
        self.head = bytes(head)
        self.c = Ctr(k[:32])
        self.mk = k[32:]

    def _from(self, start):
        c = self.c
        c.n, c.ks, c.k = int.from_bytes(start, "big"), b"", 0
        return c

    def seal(self, text, put):
        """Writes `text` sealed: put(piece, first) gets the file's text piece by piece,
        the first as a str (it replaces the file), the others as bytes (they are added).
        False as soon as a piece could not be written."""
        start = rand(16)
        c, m = self._from(start), Mac(self.mk)
        wait = self.head + start
        m.update(wait)
        i, n, first = 0, len(text), True
        while True:
            part = bytearray(text[i:i + STEP].encode())
            i += STEP
            c.run(part)
            m.update(part)
            wait += part
            part = None
            last = i >= n
            if last:
                wait += m.digest()[:16]
            cut = len(wait) if last else len(wait) // 3 * 3
            piece = b2a_base64(memoryview(wait)[:cut], newline=False)
            wait = wait[cut:]
            if first:
                piece = str(MAGIC + piece, "ascii")
            if not put(piece, first):
                return False
            if last:
                return True
            first = piece = False

    def open(self, first, more, size):
        """The text of a sealed file: (a bytearray that begins with it and ends in
        spaces, the text's length). `first` is the file's first CHUNK characters,
        more(at) reads the CHUNK from `at`, `size` is the file's length. Bad when the
        file is not of this card's key, or is not as it was written."""
        if size < AT + 24 or size % 4 or bytes(first[:4]) != MAGIC:
            raise Bad()
        pre = a2b_base64(bytes(first[4:AT]))
        if pre[:HEAD] != self.head:
            raise Bad()
        n = (size - AT) // 4 * 3
        buf = bytearray(n)
        k, at, p = 0, 0, memoryview(first)[AT:]
        while True:
            p = a2b_base64(p)
            if not p or k + len(p) > n:
                raise Bad()
            buf[k:k + len(p)] = p
            k += len(p)
            at += CHUNK
            if at >= size:
                break
            p = None
            p = more(at)
        k -= 16
        if k < 0:
            raise Bad()
        m = Mac(self.mk)
        m.update(pre)
        m.update(memoryview(buf)[:k])
        if not same(m.digest()[:16], buf[k:k + 16]):
            raise Bad()
        self._from(pre[HEAD:]).run(buf, k)
        for i in range(k, n):
            buf[i] = 32
        return buf, k


def check():
    """Does all of this work on this firmware, and as on a computer? Run before any
    file is changed: a known answer of the slow step, a key wrapped and unwrapped,
    and a text sealed and opened in memory."""
    s = Stretch("password", b"salt", 2)
    s.step()
    if s.key()[:8] != b"\xae\x4d\x0c\x95\xaf\x6b\x46\xd3":
        return False
    head, box = make(s.key(), bytes(16), LOW)
    if unwrap(s.key(), head) is None or unwrap(bytes(32), head) is not None:
        return False
    text = "SongPad \u266a 1234567890 " * 140  # (written in two pieces, read in two)
    out = []
    if not box.seal(text, lambda piece, first: out.append(piece.encode() if first else piece) or True):
        return False
    out = b"".join(out)
    buf, n = box.open(out[:CHUNK], lambda at: out[at:at + CHUNK], len(out))
    return len(out) > CHUNK and bytes(buf[:n]) == text.encode()
