# Makes text smaller and big again, in the format everything else calls zlib (RFC 1950
# around "deflate", RFC 1951), so that a pack can be opened with any zlib library.
# The firmware can unpack zlib itself but cannot pack it, hence this file. It works
# piece by piece: a whole backup never has to be in memory at once.
#
# Squeezer packs with the fixed code table and looks back at most 8 KB, which is fast
# enough in plain Python and makes songs about a third of their size. unsqueeze()
# reads anything a zlib library writes.
from array import array

WINDOW = 8192
DEPTH = 24  # how many earlier places are tried for a repeat
_LB = (3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 15, 17, 19, 23, 27, 31, 35, 43, 51, 59, 67, 83, 99, 115,
       131, 163, 195, 227, 258)
_LX = b"\x00\x00\x00\x00\x00\x00\x00\x00\x01\x01\x01\x01\x02\x02\x02\x02\x03\x03\x03\x03" \
      b"\x04\x04\x04\x04\x05\x05\x05\x05\x00"
_DB = (1, 2, 3, 4, 5, 7, 9, 13, 17, 25, 33, 49, 65, 97, 129, 193, 257, 385, 513, 769, 1025, 1537,
       2049, 3073, 4097, 6145, 8193, 12289, 16385, 24577)
_DX = b"\x00\x00\x00\x00\x01\x01\x02\x02\x03\x03\x04\x04\x05\x05\x06\x06\x07\x07\x08\x08" \
      b"\x09\x09\x0a\x0a\x0b\x0b\x0c\x0c\x0d\x0d"
_ORDER = b"\x10\x11\x12\x00\x08\x07\x09\x06\x0a\x05\x0b\x04\x0c\x03\x0d\x02\x0e\x01\x0f"


def _rev(v, n):
    r = 0
    for _ in range(n):
        r = (r << 1) | (v & 1)
        v >>= 1
    return r


def adler(data, a=1, b=0):
    """The zlib check sum, carried on from (a, b)."""
    for at in range(0, len(data), 256):
        for x in data[at:at + 256]:
            a += x
            b += a
        a %= 65521
        b %= 65521
    return a, b


class Squeezer:
    """Packs what add() is given and hands the result to out(bytes) as it comes."""

    def __init__(self, out):
        self.out = out
        self.acc = self.n = 0
        self.buf = bytearray()
        self.sum = (1, 0)
        # Three things of a fixed size, made once and without a copy in between: the
        # PicoCalc's memory is in small pieces by now, and large ones are hard to find.
        self.blk, self.fill = bytearray(WINDOW), 0  # the block that is being filled
        self.tab = array("H", range(4096))  # where each three bytes were last seen...
        self.prev = array("H", range(WINDOW))  # ...and where before that
        # the fixed code table, each code turned around (codes go out highest bit first)
        self.lit = array("H", [_rev(0x30 + v, 8) for v in range(144)] +
                         [_rev(0x190 + v - 144, 9) for v in range(144, 256)])
        self.sym = bytearray(259)  # which length code a match length takes
        for i in range(29):
            for ln in range(_LB[i], _LB[i + 1] if i < 28 else 259):
                self.sym[ln] = i
        self.sym[258] = 28
        self.started = False

    def _put(self, v, bits):
        self.acc |= v << self.n
        self.n += bits
        while self.n >= 8:
            self.buf.append(self.acc & 255)
            self.acc >>= 8
            self.n -= 8

    def add(self, data):
        """More to pack. It is packed 8 KB at a time: the more there is in a block,
        the more of it repeats something."""
        if not self.started:
            self.buf += b"\x58\x09"  # zlib, looks back up to 8 KB
            self.started = True
        at, n, blk = 0, len(data), self.blk
        while at < n:
            k = min(n - at, WINDOW - self.fill)
            blk[self.fill:self.fill + k] = data[at:at + k]
            self.fill += k
            at += k
            if self.fill == WINDOW:
                self._block(WINDOW)
                self.fill = 0

    def _match(self, d, i, n):
        """The longest stretch before place i that repeats what starts at i: (length,
        where). Looks at the last few places that began with the same three bytes."""
        h = ((d[i] << 8) ^ (d[i + 1] << 4) ^ d[i + 2]) & 4095
        j = self.tab[h] - 1
        best, at, lim, prev = 2, 0, min(258, n - i), self.prev
        for _ in range(DEPTH):
            if j < 0:
                break
            if d[j + best] == d[i + best]:
                m = 0
                while m < lim and d[j + m] == d[i + m]:
                    m += 1
                if m > best:
                    best, at = m, j
                    if m == lim:
                        break
            j = prev[j] - 1
        prev[i] = self.tab[h]
        self.tab[h] = i + 1
        return best, at

    def _block(self, n):
        """The first n bytes of blk as one block. It only looks back inside itself,
        so nothing is kept between blocks."""
        d, tab, lit, sym, put, match = self.blk, self.tab, self.lit, self.sym, self._put, self._match
        self.sum = adler(memoryview(d)[:n], *self.sum)
        for i in range(4096):
            tab[i] = 0
        put(2, 3)  # not the last block; fixed codes
        i, m, j = 0, 0, 0
        while i < n:
            if not m and i + 2 < n:
                m, j = match(d, i, n)
            if m >= 3 and m < 24 and i + 3 < n:
                # a longer repeat may start one byte on: then this byte goes out as it is
                m2, j2 = match(d, i + 1, n)
                if m2 > m:
                    v = d[i]
                    put(lit[v], 8 if v < 144 else 9)
                    i, m, j = i + 1, m2, j2
                    continue
                k = i + 2
            else:
                k = i + 1
            if m < 3:
                v = d[i]
                put(lit[v], 8 if v < 144 else 9)
                i, m = i + 1, 0
                continue
            s = sym[m]
            if s < 23:
                put(_rev(s + 1, 7), 7)
            else:
                put(_rev(0xC0 + s - 23, 8), 8)
            if _LX[s]:
                put(m - _LB[s], _LX[s])
            dist = i - j
            c = 29
            while _DB[c] > dist:
                c -= 1
            put(_rev(c, 5), 5)
            if _DX[c]:
                put(dist - _DB[c], _DX[c])
            prev = self.prev
            for k in range(k, min(i + m, n - 2)):  # remember what the repeat covered
                h = ((d[k] << 8) ^ (d[k + 1] << 4) ^ d[k + 2]) & 4095
                prev[k] = tab[h]
                tab[h] = k + 1
            i, m = i + m, 0
        put(0, 7)  # end of block
        if len(self.buf) > 512:
            self.out(bytes(self.buf))
            self.buf = bytearray()

    def end(self):
        self.add(b"")
        if self.fill:
            self._block(self.fill)
            self.fill = 0
        self._put(3, 3)  # a last, empty block
        self._put(0, 7)
        if self.n:
            self._put(0, 8 - self.n)
        a, b = self.sum
        self.out(bytes(self.buf) + ((b << 16) | a).to_bytes(4, "big"))
        self.buf = bytearray()


# ---- unpacking -------------------------------------------------------------------
class _Codes:
    """A code table: how many codes there are of each length, and the symbols in
    the order of their codes."""

    def __init__(self, lens):
        self.count = c = [0] * 16
        for n in lens:
            c[n] += 1
        c[0] = 0
        left = 1
        for i in range(1, 16):
            left = (left << 1) - c[i]
            if left < 0:
                raise ValueError("bad code table")
        offs = [0] * 16
        for i in range(1, 15):
            offs[i + 1] = offs[i] + c[i]
        self.sym = s = [0] * len(lens)
        for i, n in enumerate(lens):
            if n:
                s[offs[n]] = i
                offs[n] += 1


_FIXED = None


def unsqueeze(src, most=4 << 20):
    """Unpacks a zlib stream. src() gives its next piece (b"" at the end); the
    contents come back in pieces. ValueError for anything that is not a sound stream,
    or one that unpacks to more than `most` bytes."""
    global _FIXED
    st = [b"", 0, 0, 0]  # piece, place in it, bits waiting, how many

    def need(n):
        while st[3] < n:
            if st[1] >= len(st[0]):
                st[0], st[1] = src(), 0
                if not st[0]:
                    raise ValueError("cut short")
            st[2] |= st[0][st[1]] << st[3]
            st[1] += 1
            st[3] += 8

    def bits(n):
        if not n:
            return 0
        need(n)
        v = st[2] & ((1 << n) - 1)
        st[2] >>= n
        st[3] -= n
        return v

    def sym(t):
        code = first = index = 0
        count = t.count
        for ln in range(1, 16):
            if not st[3]:
                need(1)
            code |= st[2] & 1
            st[2] >>= 1
            st[3] -= 1
            c = count[ln]
            if code - c < first:
                return t.sym[index + code - first]
            index += c
            first = (first + c) << 1
            code <<= 1
        raise ValueError("bad code")

    cmf, flg = bits(8), bits(8)
    if cmf & 15 != 8 or (cmf << 8 | flg) % 31 or flg & 32 or cmf >> 4 > 7:
        raise ValueError("not zlib")
    size = 256 << (cmf >> 4)
    win, mask, wp, total = bytearray(size), size - 1, 0, 0
    out, a, b = bytearray(), 1, 0
    last = 0
    while not last:
        last, kind = bits(1), bits(2)
        if kind == 0:  # stored as it is
            bits(st[3] & 7)
            n = bits(16)
            if n ^ bits(16) != 0xFFFF:
                raise ValueError("bad block")
            for _ in range(n):
                c = bits(8)
                win[wp] = c
                wp = (wp + 1) & mask
                out.append(c)
                total += 1
                if len(out) >= 1024:  # (handed on in pieces here too: a block is up to 64 KB)
                    if total > most:
                        raise ValueError("too big")
                    a, b = adler(out, a, b)
                    yield bytes(out)
                    out = bytearray()
        elif kind == 3:
            raise ValueError("bad block")
        else:
            if kind == 1:
                if _FIXED is None:
                    _FIXED = (_Codes([8] * 144 + [9] * 112 + [7] * 24 + [8] * 8), _Codes([5] * 30))
                lc, dc = _FIXED
            else:
                nl, nd, nc = bits(5) + 257, bits(5) + 1, bits(4) + 4
                if nl > 286 or nd > 30:
                    raise ValueError("bad block")
                lens = [0] * 19
                for i in range(nc):
                    lens[_ORDER[i]] = bits(3)
                cc, lens = _Codes(lens), []
                while len(lens) < nl + nd:
                    s = sym(cc)
                    if s < 16:
                        lens.append(s)
                    elif s == 16:
                        if not lens:
                            raise ValueError("bad block")
                        lens += [lens[-1]] * (3 + bits(2))
                    else:
                        lens += [0] * (3 + bits(3) if s == 17 else 11 + bits(7))
                if len(lens) > nl + nd or not lens[256]:
                    raise ValueError("bad block")
                lc, dc = _Codes(lens[:nl]), _Codes(lens[nl:])
            while True:
                s = sym(lc)
                if s < 256:
                    win[wp] = s
                    wp = (wp + 1) & mask
                    out.append(s)
                    total += 1
                elif s == 256:
                    break
                else:
                    s -= 257
                    if s > 28:
                        raise ValueError("bad length")
                    n = _LB[s] + bits(_LX[s])
                    s = sym(dc)
                    if s > 29:
                        raise ValueError("bad distance")
                    dist = _DB[s] + bits(_DX[s])
                    if dist > total or dist > size:
                        raise ValueError("looks back too far")
                    for _ in range(n):
                        c = win[(wp - dist) & mask]
                        win[wp] = c
                        wp = (wp + 1) & mask
                        out.append(c)
                    total += n
                if len(out) >= 1024:
                    if total > most:
                        raise ValueError("too big")
                    a, b = adler(out, a, b)
                    yield bytes(out)
                    out = bytearray()
        if total > most:
            raise ValueError("too big")
    a, b = adler(out, a, b)
    bits(st[3] & 7)
    yield bytes(out)
    out = None
    got = 0
    for _ in range(4):
        got = got << 8 | bits(8)
    if got != (b << 16 | a):
        raise ValueError("check sum wrong")
