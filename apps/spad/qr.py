# Makes a QR code (ISO/IEC 18004) from text, for the backup to a phone. Only what
# that needs: capital letters, digits and " $%*+-./:" (the "alphanumeric" kind, which
# packs 2 characters into 11 bits), the lowest error correction (a screen has no dirt
# or tears; density is what matters), and one fixed mask, which is as good as any for
# text that looks random. Any other text (the lock's set-up link) goes in as bytes.
# Pure logic: the tests compare every square with a reference.
ALNUM = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ $%*+-./:"
# for versions 1 to 40 at level L: check bytes per block, and how many blocks
_EC = b"\x07\x0a\x0f\x14\x1a\x12\x14\x18\x1e\x12\x14\x18\x1a\x1e\x16\x18\x1c\x1e\x1c\x1c" \
      b"\x1c\x1c\x1e\x1e\x1a\x1c\x1e\x1e\x1e\x1e\x1e\x1e\x1e\x1e\x1e\x1e\x1e\x1e\x1e\x1e"
_NB = b"\x01\x01\x01\x01\x01\x02\x02\x02\x02\x04\x04\x04\x04\x04\x06\x06\x06\x06\x07\x08" \
      b"\x08\x09\x09\x0a\x0c\x0c\x0c\x0d\x0e\x0f\x10\x11\x12\x13\x13\x14\x15\x16\x18\x19"
MASK = 0  # (column + row) even


def _raw(v):
    """How many squares of version v carry data or check bits."""
    n = (16 * v + 128) * v + 64
    if v >= 2:
        a = v // 7 + 2
        n -= (25 * a - 10) * a - 55
        if v >= 7:
            n -= 36
    return n


def _count_bits(v):
    return 9 if v < 10 else 11 if v < 27 else 13


def data_bytes(v):
    return _raw(v) // 8 - _EC[v - 1] * _NB[v - 1]


def capacity(v):
    """How many characters a code of version v holds."""
    bits = data_bytes(v) * 8 - 4 - _count_bits(v)
    return bits // 11 * 2 + (1 if bits % 11 >= 6 else 0)


def size(v):
    return 17 + 4 * v


def _aligns(v):
    if v == 1:
        return []
    a = v // 7 + 2
    step = 26 if v == 32 else (v * 4 + a * 2 + 1) // (a * 2 - 2) * 2
    return [6] + [size(v) - 7 - i * step for i in range(a - 2, -1, -1)]


def _codewords(text, v, raw=False):
    """The text as data bytes: what kind, how long, 11 bits for 2 characters (or, raw,
    8 bits for each byte), padding."""
    out = bytearray()
    if raw:
        text = text.encode()
        cb = 8 if v < 10 else 16
        if len(text) > (data_bytes(v) * 8 - 4 - cb) // 8:
            raise ValueError("too long for this code")
        acc, n = (4 << cb) | len(text), 4 + cb  # 0100 = bytes
        for b in text:
            acc, n = (acc << 8) | b, n + 8
            while n >= 8:
                n -= 8
                out.append((acc >> n) & 255)
            acc &= (1 << n) - 1
        text = ""
    elif len(text) > capacity(v):
        raise ValueError("too long for this code")
    else:
        acc, n = 2, 4  # 0010 = alphanumeric
        acc, n = (acc << _count_bits(v)) | len(text), n + _count_bits(v)
    find = ALNUM.find
    for i in range(0, len(text) - 1, 2):
        a, b = find(text[i]), find(text[i + 1])
        if a < 0 or b < 0:
            raise ValueError("not a character a code can hold")
        acc, n = (acc << 11) | (a * 45 + b), n + 11
        while n >= 8:
            n -= 8
            out.append((acc >> n) & 255)
        acc &= (1 << n) - 1
    if len(text) & 1:
        a = find(text[-1])
        if a < 0:
            raise ValueError("not a character a code can hold")
        acc, n = (acc << 6) | a, n + 6
    want = data_bytes(v)
    acc, n = acc << 4, n + 4  # the end mark (as much of it as fits)
    acc, n = acc << (-n % 8), n + (-n % 8)
    while n >= 8:
        n -= 8
        if len(out) < want:
            out.append((acc >> n) & 255)
    pad = 0xEC
    while len(out) < want:
        out.append(pad)
        pad ^= 0xFD  # 0xEC, 0x11, 0xEC ...
    return out


def _tables():
    exp, log = bytearray(510), bytearray(256)
    x = 1
    for i in range(255):
        exp[i] = exp[i + 255] = x
        log[x] = i
        x <<= 1
        if x & 256:
            x ^= 0x11D
    return exp, log


def _generator(deg, exp, log):
    """The polynomial the check bytes are the remainder of (highest power left out)."""
    g = bytearray(deg)
    g[deg - 1] = 1
    root = 1
    for _ in range(deg):
        for j in range(deg):
            g[j] = exp[log[g[j]] + log[root]] if g[j] else 0
            if j + 1 < deg:
                g[j] ^= g[j + 1]
        root = exp[log[root] + 1]
    return g


def _check(data, start, count, gen, exp, log):
    """The check bytes (Reed-Solomon) of data[start:start + count]."""
    deg = len(gen)
    rem = bytearray(deg)
    glog = bytes(log[c] for c in gen)  # (no coefficient of a generator is 0)
    for k in range(start, start + count):
        f = data[k] ^ rem[0]
        for i in range(deg - 1):
            rem[i] = rem[i + 1]
        rem[deg - 1] = 0
        if f:
            lf = log[f]
            for i in range(deg):
                rem[i] ^= exp[glog[i] + lf]
    return rem


def _all_codewords(data, v):
    """Data and check bytes in the order they go into the code: block by block, a
    byte of each in turn."""
    nb, ec = _NB[v - 1], _EC[v - 1]
    total = _raw(v) // 8
    short = total // nb - ec          # data bytes in a short block
    n_short = nb - total % nb         # the first blocks are the short ones
    exp, log = _tables()
    gen = _generator(ec, exp, log)
    starts, lens, checks, at = [], [], [], 0
    for b in range(nb):
        ln = short + (0 if b < n_short else 1)
        starts.append(at)
        lens.append(ln)
        checks.append(_check(data, at, ln, gen, exp, log))
        at += ln
    out = bytearray()
    for i in range(short + 1):
        for b in range(nb):
            if i < lens[b]:
                out.append(data[starts[b] + i])
    for i in range(ec):
        for b in range(nb):
            out.append(checks[b][i])
    return out


def make(text, v, raw=False):
    """The code of version v for `text`: (n, stride, rows). It is n squares wide and
    high; square (x, y) is dark when rows[y * stride + (x >> 3)] has bit (x & 7) set.
    raw: the text goes in as bytes, whatever its characters."""
    n = size(v)
    stride = (n + 7) >> 3
    m, f = bytearray(n * stride), bytearray(n * stride)  # dark squares; squares with a set job

    def put(x, y, dark):
        i, bit = y * stride + (x >> 3), 1 << (x & 7)
        f[i] |= bit
        if dark:
            m[i] |= bit
        else:
            m[i] &= ~bit

    for i in range(n):  # the two dotted lines
        put(6, i, not i & 1)
        put(i, 6, not i & 1)
    for cx, cy in ((3, 3), (n - 4, 3), (3, n - 4)):  # the three corner marks
        for dy in range(-4, 5):
            for dx in range(-4, 5):
                x, y = cx + dx, cy + dy
                if 0 <= x < n and 0 <= y < n:
                    d = max(abs(dx), abs(dy))
                    put(x, y, d != 2 and d != 4)
    al = _aligns(v)
    for i, cy in enumerate(al):  # the small marks
        for j, cx in enumerate(al):
            if (i == 0 and j == 0) or (i == 0 and j == len(al) - 1) or (i == len(al) - 1 and j == 0):
                continue
            for dy in range(-2, 3):
                for dx in range(-2, 3):
                    put(cx + dx, cy + dy, max(abs(dx), abs(dy)) != 1)
    # which mask and which error correction: 5 bits, 10 check bits, twice
    d = (1 << 3) | MASK  # 01 = level L
    r = d
    for _ in range(10):
        r = (r << 1) ^ ((r >> 9) * 0x537)
    bits = ((d << 10) | r) ^ 0x5412
    for i in range(15):
        b = (bits >> i) & 1
        if i < 6:
            put(8, i, b)
        elif i < 8:
            put(8, i + 1, b)
        elif i == 8:
            put(7, 8, b)
        else:
            put(14 - i, 8, b)
        if i < 8:
            put(n - 1 - i, 8, b)
        else:
            put(8, n - 15 + i, b)
    put(8, n - 8, 1)
    if v >= 7:  # the version, 6 bits and 12 check bits, twice
        r = v
        for _ in range(12):
            r = (r << 1) ^ ((r >> 11) * 0x1F25)
        bits = (v << 12) | r
        for i in range(18):
            b = (bits >> i) & 1
            put(n - 11 + i % 3, i // 3, b)
            put(i // 3, n - 11 + i % 3, b)
    # the bytes, in a zigzag of two columns from the bottom right corner
    cw = _all_codewords(_codewords(text, v, raw), v)
    k, nbits, right = 0, len(cw) * 8, n - 1
    while right >= 1:
        if right == 6:
            right = 5
        up = not (right + 1) & 2
        for vert in range(n):
            y = n - 1 - vert if up else vert
            row = y * stride
            for x in (right, right - 1):
                i, bit = row + (x >> 3), 1 << (x & 7)
                if not f[i] & bit:
                    dark = (cw[k >> 3] >> (7 - (k & 7))) & 1 if k < nbits else 0
                    k += 1
                    if dark ^ (not (x + y) & 1):  # mask 0 turns every other square
                        m[i] |= bit
        right -= 2
    return n, stride, m


def paint(fill, V, code, px, x0, y0, col):
    """Draws a code that make() gave, px pixels to a square, its corner at (x0, y0):
    every run of dark squares in a row is one fill(V(x, y), V(w, h), col)."""
    n, stride, rows = code
    for y in range(n):
        base, x = y * stride, 0
        while x < n:
            if not rows[base + (x >> 3)] >> (x & 7):  # nothing dark in the rest of this byte
                x = (x | 7) + 1
                continue
            if not (rows[base + (x >> 3)] >> (x & 7)) & 1:
                x += 1
                continue
            s = x
            while x < n and (rows[base + (x >> 3)] >> (x & 7)) & 1:
                x += 1
            fill(V(x0 + s * px, y0 + y * px), V((x - s) * px, px), col)
