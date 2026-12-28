# Bytes as text that survives being copied: base32 (RFC 4648), and a file cut into
# numbered parts of text, each small enough for one QR code. The backup to a phone is
# such parts. Any order, line breaks inside a part and other text between parts do not
# matter when they are put together again. Pure logic.
import hashlib

B32 = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"
MARK = "SPB1"  # how a part begins. The 1 is not a base32 character: no part contains it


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


# ---- parts ----------------------------------------------------------------------
# A part is  SPB1 iiii nn NN data cccc  without the spaces: which backup (4
# characters, from the file's last bytes), which part and of how many (2 characters
# each: 32 * first + second), the bytes in base32, and 4 characters that check the rest.
OVER = 16  # characters of a part that are not data


def _two(n):
    return B32[n >> 5] + B32[n & 31]


def _check(body):
    return b32e(hashlib.sha256(body.encode()).digest()[:3])[:4]


def room(chars):
    """How many bytes fit a part of at most `chars` characters. Whole fives: 5 bytes
    are 8 characters."""
    return (chars - OVER) // 8 * 5


def count(size, per):
    return max(1, (size + per - 1) // per)


def ident(tail):
    """Which backup: from the last bytes of the file (a pack ends with its check sum)."""
    return b32e(tail[-3:])[:4]


def part(data, which, k, total):
    """The text of part k (from 1) of `total`, holding the bytes `data`."""
    if not 1 <= k <= total <= 1023:
        raise ValueError("too many parts")
    body = which + _two(k) + _two(total) + b32e(data)
    return MARK + body + _check(body)


def _whole(body):
    """Is this everything of a part after its mark? Then (which, k, total)."""
    if len(body) < OVER - 4 + 2 or _check(body[:-4]) != body[-4:]:
        return None
    k = B32.find(body[4]) * 32 + B32.find(body[5])
    total = B32.find(body[6]) * 32 + B32.find(body[7])
    return (body[:4], k, total) if 1 <= k <= total else None


class Parts:
    """The parts of one file, found in text. read(at, n) gives bytes of the text and
    `size` is its length. scan() looks for the parts (a generator, so that it can be
    stopped; .pct = how far). After it, get(at, n) gives bytes of the file they hold
    and .out is its length. ValueError, with words for the screen, when parts are
    missing or do not belong together."""

    def __init__(self, read, size):
        self.read, self.size, self.pct = read, size, 0
        self.found = {}  # (which backup, of how many) -> {part: (start, end, characters)}
        self.at, self.total = {}, 0
        self.per = self.out = self.bad = 0
        self.last = (0, b"")  # the part that was unpacked last, and its bytes

    def _take(self, start, end, body):
        """What may be a part, from `start` to `end` in the text. True if it is one."""
        got = _whole(bytes(body).decode())
        if not got:
            return False
        which, k, total = got
        have = self.found.get((which, total))
        if have is None:
            if len(self.found) >= 8:
                return True  # (parts of more backups than anyone keeps in a note)
            have = self.found[(which, total)] = {}
        if k not in have:
            have[k] = (start, end, len(body) - 12)
        return True

    def scan(self):
        mark, letters = MARK.encode(), B32.encode()
        pos = m = at = 0             # m = how much of a mark was just seen, at = where it began
        start, body = -1, bytearray()  # the part being read: where it starts, its characters
        while pos < self.size:
            raw = self.read(pos, min(1024, self.size - pos))
            if not raw:
                break
            for i in range(len(raw)):
                b = raw[i]
                if b <= 32:  # a space or a line break may be the end of a part, or nothing
                    if b and body and self._take(start, pos + i, body):
                        start, body = -1, bytearray()
                    continue
                if b >= 97:
                    b -= 32  # small letters count as capitals
                if b == mark[m]:
                    if not m:
                        at = pos + i
                    m += 1
                    if m == 4:  # a new part begins; the last three letters were its mark
                        m = 0
                        if start >= 0 and not self._take(start, at, body[:-3]):
                            self.bad += 1
                        start, body = at, bytearray()
                        continue
                else:
                    m = 1 if b == mark[0] else 0
                    if m:
                        at = pos + i
                if start >= 0:
                    if b in letters:
                        body.append(b)
                    elif body and self._take(start, pos + i, body):
                        start, body = -1, bytearray()  # whole: what follows is not ours
            pos += len(raw)
            self.pct = 100 * pos // max(1, self.size)
            yield
        if start >= 0 and not self._take(start, self.size, body):
            self.bad += 1
        if not self.found:
            raise ValueError("No backup parts in this file")
        # Parts of an older backup may be in the same note: the one that is whole counts
        whole = [w for w in self.found if len(self.found[w]) == w[1]]
        if len(whole) > 1:
            raise ValueError("Two backups in this file: keep one")
        best = whole[0] if whole else max(self.found, key=lambda w: len(self.found[w]))
        self.at, self.total = self.found[best], best[1]
        self.found = None
        miss = [k for k in range(1, self.total + 1) if k not in self.at]
        if miss:
            raise ValueError("Missing: part%s %s of %d" % (
                "" if len(miss) == 1 else "s", ", ".join(str(k) for k in miss[:5]) +
                (" ..." if len(miss) > 5 else ""), self.total))
        chars = self.at[1][2]
        for k in range(2, self.total):
            if self.at[k][2] != chars:
                raise ValueError("These parts do not fit together")
        if self.total > 1 and (chars % 8 or self.at[self.total][2] > chars):
            raise ValueError("These parts do not fit together")
        self.per = chars * 5 // 8
        self.out = self.per * (self.total - 1) + self.at[self.total][2] * 5 // 8

    def _bytes(self, k):
        if self.last[0] != k:
            start, end, chars = self.at[k]
            letters = B32.encode()
            body = bytearray()
            for b in self.read(start, end - start):
                if b >= 97:
                    b -= 32
                if b in letters:
                    body.append(b)
            # (the mark's S, P and B are letters too: the first three)
            self.last = (k, b32d(bytes(body[11:11 + chars]).decode()))
        return self.last[1]

    def get(self, at, n):
        out = b""
        while n > 0 and at < self.out:
            k = at // self.per + 1
            piece = self._bytes(k)[at % self.per:at % self.per + n]
            if not piece:
                break
            out += piece
            at += len(piece)
            n -= len(piece)
        return out
