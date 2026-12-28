# A louder, cleaner copy of a quiet WAV file, for the PicoCalc's sound output.
#
# Picoware plays a WAV through 1024 levels (10 bits) and drops whatever lies between two
# of them. A track that peaks at a tenth of full scale gets a hundred of those levels:
# quiet, and gritty where it fades. The copy has the track's loud moments just below
# full scale (hear.py measured where they are; the few peaks above them are bent over
# into the room that is left, not cut), and it is already on those 1024 levels: rounded with dither, so that what is lost turns
# into a soft hiss instead of grit, and with that hiss moved up to where the ear and a
# small speaker pick up the least of it (noise shaping). Same rate, same length, 16 bits.
#
# Nothing here draws or knows about the app, so it is tested on a computer.
from array import array
try:
    import micropython  # (the compiler looks for exactly "@micropython.viper")
except ImportError:  # a computer's Python (the tests)
    from spad import _viper as micropython
    from spad._viper import ptr8, ptr32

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


def size(info, mono=False):
    """Bytes the copy of this file takes."""
    rate, ch, bits, start, length = info
    return 44 + length // (bits // 8 * ch) * (1 if mono else ch) * 2


def header(rate, ch, frames):
    import struct
    n = frames * ch * 2
    return (b"RIFF" + struct.pack("<I", 36 + n) + b"WAVEfmt "
            + struct.pack("<IHHIIHH", 16, 1, ch, rate, rate * ch * 2, ch * 2, 16)
            + b"data" + struct.pack("<I", n))


# ---- the inner loop, compiled to machine code on the PicoCalc. All numbers stay below
# 2^31 there (tests/test_loud.py runs it with 32-bit arithmetic to make sure).
@micropython.viper
def louder(src, dst, par):
    """One piece. par: frames, the file's channels, bytes per sample, channels of the
    copy, gain (times 256), how much of the last rounding error is added to the next
    sample and how much of the one before is taken off it, two dither seeds, then for
    each channel: those two errors and the last dither. (The errors are kept 2^24 too
    high: 64-bit machine code reads negative numbers back wrongly.)

    Sound is worked on at 16 times its 16-bit value. One of the 1024 output levels is
    1024 of that, full scale is 524272, and the copy's samples lie in the middle of a
    level, so that Picoware's rounding down cannot move them."""
    s = ptr8(src)
    d = ptr8(dst)
    q = ptr32(par)
    n = q[0]
    ch = q[1]
    w = q[2]
    oc = q[3]
    g = q[4]
    c1 = q[5]
    c2 = q[6]
    s1 = q[7]
    s2 = q[8]
    fb = w * ch
    i = w - 2 if w > 1 else 0
    o = 0
    while n > 0:
        k = 0
        while k < oc:
            j = i + k * w
            if w == 1:
                x = (s[j] - 128) << 8
            else:
                x = s[j] | (s[j + 1] << 8)
                if x > 32767:
                    x -= 65536
            if oc < ch:  # one channel from two: what both have together
                j += w
                if w == 1:
                    y = (s[j] - 128) << 8
                else:
                    y = s[j] | (s[j + 1] << 8)
                    if y > 32767:
                        y -= 65536
                x = (x + y) >> 1
            v = (x * g) >> 4
            b = 9 + 3 * k
            if v == 0 and q[b] == 16777216:
                # silence stays silence (no hiss between the takes)
                lv = 0
                q[b + 1] = 16777216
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
                # To a level: with what the last roundings left over, and with dither
                # (the difference of two random numbers, a level wide each).
                e1 = q[b] - 16777216
                t = v + c1 * e1 - c2 * (q[b + 1] - 16777216)
                s1 = (s1 * 171) % 30269
                s2 = (s2 * 172) % 30307
                r = (s1 + s2) & 1023
                lv = (t + r - q[b + 2]) >> 10
                q[b + 2] = r
                q[b + 1] = e1 + 16777216
                if lv > 511:
                    lv = 511
                    q[b] = 16777216
                elif lv < -512:
                    lv = -512
                    q[b] = 16777216
                else:
                    q[b] = t - (lv << 10) - 512 + 16777216
            x = (lv << 6) + 32
            d[o] = x & 255
            d[o + 1] = (x >> 8) & 255
            o += 2
            k += 1
        i += fb
        n -= 1
    q[7] = s1
    q[8] = s2


class Copier:
    """step() does a piece of the copy and returns True when it is whole. `readinto`
    and `skip_to` read the file (as for hear.Listener), `write` takes the next bytes of
    the copy and says whether they went onto the card. `g`: see gain()."""

    def __init__(self, readinto, skip_to, write, info, g, mono=False):
        rate, ch, bits, start, length = info
        w = bits // 8
        self.fb = fb = w * ch
        oc = 1 if mono else ch
        self.ob = oc * 2
        self.readinto, self.write = readinto, write
        self.frames = self.left = length // fb
        self.per = per = max(1, CHUNK // fb)
        self.src = bytearray(per * fb)
        self.dst = bytearray(per * self.ob)
        # The rounding noise goes up, out of the way, where there is room above what
        # is heard best: far up at 44100 a second and more, less far below that.
        c1, c2 = (2, 1) if rate >= 40000 else (1, 0) if rate >= 30000 else (0, 0)
        self.par = array("i", [0, ch, w, oc, g, c1, c2, 12345, 23456,
                                16777216, 16777216, 0, 16777216, 16777216, 0])
        # the first piece ends on a 512-byte block of the card: whole blocks read fastest
        skip = -start % 512
        self.first = skip // fb if skip % fb == 0 else 0
        self.pct = 0
        skip_to(start)
        self.put(header(rate, oc, self.frames))

    def put(self, data):
        if not self.write(data):
            raise OSError("the card stopped writing")

    def step(self):
        if self.left:
            n = min(self.first or self.per, self.left)
            self.first = 0
            src = self.src if n == self.per else memoryview(self.src)[:n * self.fb]
            if self.readinto(src) < n * self.fb:
                raise OSError("the card stopped reading")
            self.par[0] = n
            louder(src, self.dst, self.par)
            self.put(self.dst if n == self.per else memoryview(self.dst)[:n * self.ob])
            self.left -= n
            self.pct = 100 - 100 * self.left // max(1, self.frames)
        return not self.left
