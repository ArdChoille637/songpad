# The copy of a track that SongPad plays in its place: louder where the track is quiet,
# and light enough for the PicoCalc to play without falling behind.
#
# Louder. Picoware plays a WAV through 1024 levels (10 bits) and drops whatever lies
# between two of them. A track that peaks at a tenth of full scale gets a hundred of
# those levels: quiet, and gritty where it fades. The copy has the track's loud moments
# just below full scale (hear.py measured where they are; the few peaks above them are
# bent over into the room that is left, not cut), and it is already on those 1024
# levels: rounded with dither, so that what is lost turns into a soft hiss, not grit.
#
# Light. Picoware reads a file 256 samples at a time while it plays. For a track at
# 48000 a second in stereo that is 1024 bytes from a place inside a block of the card:
# three reads each time, some 560 a second, with 43 ms of sound in store. On the
# PicoCalc the sound broke up. The copy has one channel, half the rate from 40000 a
# second up (a quarter from 80000), and its sound starts on a block of the card: 256
# samples are one block, one read, some 90 a second. What half the rate cannot hold
# is filtered out before every second sample is left out (taps), and the sound stays
# where it is in time: the bars heard in the track fit the copy.
#
# Nothing here draws or knows about the app, so it is tested on a computer.
from array import array
try:
    import micropython  # (the compiler looks for exactly "@micropython.viper")
except ImportError:  # a computer's Python (the tests)
    from spad import _viper as micropython
    from spad._viper import ptr8, ptr16, ptr32

BLOCK = 512          # of the card
PIECE = 2048         # frames read from the track at a time, at most (and CHUNK bytes)
CHUNK = 8192
KNEE = 27852         # the track's loud moments go here: 85% of full scale
MOST = 64 * 256      # no more than 36 dB up: beyond that it is the file's own hiss
LEAST = 362          # under 3 dB up the file can be played as it is


def gain(top):
    """How many times louder a track can get whose loud moments reach `top` (of 32767),
    times 256. 0: it is loud enough as it is."""
    g = min(MOST, KNEE * 256 // max(1, top))
    return g if g >= LEAST else 0


def db(g):
    import math
    return 20 * math.log(g / 256) / math.log(10)


def name(path, size):
    """Where the copy of this file goes: next to it, under a short name that the
    PicoCalc can write, made from the file's own name and size."""
    h = size & 0xFFFFFF
    for c in path.lower().encode():
        h = ((h * 33) ^ c) & 0xFFFFFF
    return path[:path.rfind("/") + 1] + "sp%06x.wav" % h


def is_copy(filename):
    n = filename.lower()
    return len(n) == 12 and n[:2] == "sp" and n[8:] == ".wav" and not n[2:8].strip("0123456789abcdef")


def step(r):
    """Of how many samples of a track at this rate the copy keeps one."""
    d = 1
    while r // d >= 40000:
        d *= 2
    return d


def rate(r):
    return r // step(r)


def light(info):
    """True for a file that is as easy to play as its copy would be."""
    r, ch, bits, start, length = info
    return ch == 1 and bits == 16 and step(r) == 1 and start % BLOCK == 0


def size(info):
    """Bytes the copy of this file takes."""
    r, ch, bits, start, length = info
    d = step(r)
    return BLOCK + (length // (bits // 8 * ch) + d - 1) // d * 2


def header(r, frames):
    """One block: after it the sound starts, and every 256 samples are a block too.
    (What fills it up is a chunk that any reader of WAV files skips.)"""
    import struct
    n = frames * 2
    return (b"RIFF" + struct.pack("<I", BLOCK - 8 + n) + b"WAVEfmt "
            + struct.pack("<IHHIIHH", 16, 1, 1, r, r * 2, 2, 16)
            + b"JUNK" + struct.pack("<I", BLOCK - 52) + bytes(BLOCK - 52)
            + b"data" + struct.pack("<I", n))


def taps(d):
    """The filter that goes before one sample in d is kept: its first half and its
    middle (it reads the same from both ends), each 32768 too high, all of it together
    16384. It lets through what the lower rate can hold, whole up to 0.84 of the way,
    and of what it cannot hold about a thousandth is left from 1.16 on."""
    if d == 1:
        return array("H", (49152,))
    import math

    def i0(x):
        s = t = 1.0
        k = 1
        while t > s * 1e-8:
            t *= (x / (2 * k)) ** 2
            s += t
            k += 1
        return s
    h = 12 * d - 1
    out = array("H", bytes(2 * h + 2))
    left = 16384
    for k in range(h):
        x = math.pi * (k - h)
        # (every d-th from the middle is nothing: squeeze leaves those out for d = 2)
        t = 0 if (h - k) % d == 0 else int(round(
            16384 * math.sin(x / d) / x * i0(5.65 * math.sqrt(1 - ((k - h) / h) ** 2)) / i0(5.65)))
        out[k] = t + 32768
        left -= 2 * t
    out[h] = left + 32768
    return out


# ---- the inner loops, compiled to machine code on the PicoCalc. All numbers stay below
# 2^31 there (tests/test_loud.py runs them with 32-bit arithmetic to make sure).
@micropython.viper
def mixdown(src, mix, par):
    """The frames of a piece as one channel, 16 bits, each 32768 too high (64-bit
    machine code reads negative numbers back wrongly), behind what the filter still
    needs of the piece before. par: see Copier."""
    s = ptr8(src)
    m = ptr16(mix)
    q = ptr32(par)
    n = q[0]
    ch = q[1]
    w = q[2]
    o = q[4]
    fb = w * ch
    i = w - 2 if w > 1 else 0
    while n > 0:
        if w == 1:
            x = (s[i] - 128) << 8
        else:
            x = s[i] | (s[i + 1] << 8)
            if x > 32767:
                x -= 65536
        if ch > 1:  # one channel from two: what both have together
            j = i + w
            if w == 1:
                y = (s[j] - 128) << 8
            else:
                y = s[j] | (s[j + 1] << 8)
                if y > 32767:
                    y -= 65536
            x = (x + y) >> 1
        m[o] = x + 32768
        o += 1
        i += fb
        n -= 1


@micropython.viper
def squeeze(mix, taps, out, par):
    """The copy's samples for a piece that mixdown has put into `mix`.

    Sound is worked on at 16 times its 16-bit value. One of the 1024 output levels is
    1024 of that, full scale is 524272, and the copy's samples lie in the middle of a
    level, so that Picoware's rounding down cannot move them."""
    m = ptr16(mix)
    tp = ptr16(taps)
    b = ptr8(out)
    q = ptr32(par)
    n = q[0]
    d = q[3]
    h2 = q[4]
    h = h2 >> 1
    p = q[5]
    g = q[6]
    c1 = q[7]
    lim = q[8]
    s1 = q[9]
    s2 = q[10]
    e = q[11] - 16777216
    r0 = q[12]
    o = q[13]
    z = q[14]
    tc = tp[h] - 32768
    ks = 2 if d == 2 else 1  # (at half the rate every second tap is nothing)
    while p < n:
        # the filter, over the 2h + 1 samples from here on: the one in their middle
        # is the one the copy keeps
        acc = tc * (m[p + h] - 32768)
        k = 0
        while k < h:
            acc += (tp[k] - 32768) * (m[p + k] + m[p + h2 - k] - 65536)
            k += ks
        v = acc >> 10
        if v > lim:  # (far above full scale: it ends at the top either way)
            v = lim
        elif v < 0 - lim:
            v = 0 - lim
        v = (v * g) >> 8
        z = z + 1 if v == 0 else 0
        if z > 32:
            lv = 0  # silence stays silence (no hiss between the takes)
            e = 0
        else:
            # Above KNEE (445632 here) the sound is bent over, so that the few
            # peaks that go higher end below full scale, still round.
            a = v if v >= 0 else 0 - v
            if a > 445632:
                u = (a - 445632) >> 4
                if u > 262144:
                    u = 262144
                a = 445632 + (((u * 4915) // (u + 4915)) << 4)
                v = a if v >= 0 else 0 - a
            # To a level: with dither (the difference of two random numbers, a level
            # wide each), and where the rate leaves room above what is heard best,
            # with what the last rounding left over, which moves the hiss up there.
            t = v + c1 * e
            s1 = (s1 * 171) % 30269
            s2 = (s2 * 172) % 30307
            r = (s1 + s2) & 1023
            lv = (t + r - r0) >> 10
            r0 = r
            if lv > 511:
                lv = 511
                e = 0
            elif lv < -512:
                lv = -512
                e = 0
            else:
                e = t - (lv << 10) - 512
        x = (lv << 6) + 32
        b[o] = x & 255
        b[o + 1] = (x >> 8) & 255
        o += 2
        p += d
    q[5] = p - n
    q[9] = s1
    q[10] = s2
    q[11] = e + 16777216
    q[12] = r0
    q[13] = o
    q[14] = z if z < 99 else 99
    k = 0
    while k < h2:  # what the next piece's first samples need of this one
        m[k] = m[n + k]
        k += 1


@micropython.viper
def front(buf, at: int, n: int):
    """The n bytes from `at` on go to the start."""
    b = ptr8(buf)
    i = 0
    while i < n:
        b[i] = b[at + i]
        i += 1


class Copier:
    """step() does a piece of the copy and returns True when it is whole. `readinto`
    and `skip_to` read the file (as for hear.Listener), `write` takes the next bytes of
    the copy and says whether they went onto the card. `g`: see gain().

    par, for the loops: 0 frames in this piece, 1 the file's channels, 2 its bytes per
    sample, 3 of how many samples one is kept, 4 how many samples of the piece before
    the filter needs, 5 which sample of this piece is kept next, 6 gain (times 256),
    7 how much of the last rounding error goes into the next sample, 8 what the sound
    is held to before the gain, 9 and 10 the dither's seeds, 11 the last rounding error
    (2^24 too high), 12 the last dither, 13 how full `out` is, 14 how many samples
    of silence there were last (99: enough of them)."""

    def __init__(self, readinto, skip_to, write, info, g):
        r, ch, bits, start, length = info
        w = bits // 8
        self.fb = fb = w * ch
        self.readinto, self.write = readinto, write
        d = step(r)
        self.taps = taps(d)
        h = len(self.taps) - 1
        self.frames = self.left = length // fb
        self.todo = (self.frames + d - 1) // d  # samples of the copy still to make
        # (whole blocks of the card at a time, whatever a frame is: they read fastest)
        per = min(PIECE, CHUNK // fb)
        self.per = per = max(1, per - per % 256)
        self.src = bytearray(per * fb)
        self.mix = array("H", b"\x00\x80" * (2 * h + per))
        self.out = bytearray(BLOCK + 2 * (per // d + 2))
        g = g or 256
        # The rounding noise goes up, out of the way, only where there is room above
        # what is heard best: not at 22050 or 24000 a second.
        self.par = array("i", [0, ch, w, d, 2 * h, h, g, 1 if r // d >= 30000 else 0,
                               2147483647 // g, 12345, 23456, 16777216, 0, 0, 99])
        # the first piece ends on a block of the card, wherever the sound starts
        self.first = 0
        for skip in range(-start % BLOCK, BLOCK * fb, BLOCK):
            if skip % fb == 0:
                self.first = skip // fb
                break
        self.pct = 0
        skip_to(start)
        self.put(header(r // d, self.todo))

    def put(self, data):
        if not self.write(data):
            raise OSError("the card stopped writing")

    def step(self):
        q = self.par
        if self.left:
            n = min(self.first or self.per, self.left)
            self.first = 0
            src = self.src if n == self.per else memoryview(self.src)[:n * self.fb]
            if self.readinto(src) < n * self.fb:
                raise OSError("the card stopped reading")
            q[0] = n
            mixdown(src, self.mix, q)
            self.left -= n
        elif self.todo:
            # the track is over, the filter is not: its last samples take in silence
            q[0] = n = (self.todo - 1) * q[3] + q[5] + 1
            for i in range(q[4], q[4] + n):
                self.mix[i] = 32768
        else:
            self.pct = 100
            return True
        was = q[13]
        squeeze(self.mix, self.taps, self.out, q)
        self.todo -= (q[13] - was) // 2
        over = not (self.left or self.todo)
        # onto the card in whole blocks; what is left of one waits for the next piece
        n = q[13] if over else q[13] - q[13] % BLOCK
        if n:
            self.put(memoryview(self.out)[:n])
            front(self.out, n, q[13] - n)
            q[13] -= n
        self.pct = 100 - 100 * self.left // max(1, self.frames)
        return over
