# Listens to a WAV file: its waveform, its beats and where each bar starts.
#
# The file is read once, front to back, in small pieces. For every hop (about 6 ms) three
# loudness values are taken: low (kick), middle (snare, voice) and high (hats). How much
# they rise from one hop to the next is the "onset" curve. What the tempo is and where
# the beats and bars lie is worked out from that curve in tempo.py and bars.py.
#
# The three are files of their own because the PicoCalc has to have room for a whole
# file at a time while it loads it. The Track screen loads them when it starts to listen
# and lets go of them when that is done.
#
# Nothing here draws or knows about the app, so it is tested on a computer.
import math
from array import array
try:
    import micropython  # (the compiler looks for exactly "@micropython.viper")
except ImportError:  # a computer's Python (the tests)
    from spad import _viper as micropython
    from spad._viper import ptr8, ptr32
from spad.tempo import Thinker

CHUNK = 8192
MAX_HOPS = 24000     # the longer the song, the longer a hop: memory stays the same


# ---- the inner loops, compiled to machine code on the PicoCalc. All numbers stay below
# 2^31 there (tests/test_wave.py runs them with 32-bit arithmetic to make sure).
@micropython.viper
def scan(src, off: int, par):
    """One hop. par: frames, bytes per frame step, channels, bytes per sample, two filter
    speeds, three filter states, then the results: low, middle, high, and the peak of
    the louder channel (as the sound output gets it, 32768 at most). (The states
    are kept 2^24 too high: 64-bit machine code reads negative numbers back wrongly.)"""
    s = ptr8(src)
    q = ptr32(par)
    n = q[0]
    step = q[1]
    w = q[3]
    kl = q[4]
    kh = q[5]
    a = q[6] - 16777216
    b = q[7] - 16777216
    c = q[8] - 16777216
    r = w if q[2] > 1 else 0
    i = off + (w - 2 if w > 1 else 0)
    lo = 0
    mi = 0
    hi = 0
    pk = 0
    while n > 0:
        if w == 1:
            x = (s[i] - 128) << 8
            y = (s[i + r] - 128) << 8
        else:
            x = s[i] | (s[i + 1] << 8)
            if x > 32767:
                x -= 65536
            y = s[i + r] | (s[i + r + 1] << 8)
            if y > 32767:
                y -= 65536
        if x > pk:
            pk = x
        elif 0 - x > pk:
            pk = 0 - x
        if y > pk:
            pk = y
        elif 0 - y > pk:
            pk = 0 - y
        x = (x + y) >> 1
        a += (((x << 6) - a) * kl) >> 12
        b += ((a - b) * kl) >> 12
        c += (((x << 3) - c) * kh) >> 12
        y = b >> 6
        lo += y if y >= 0 else 0 - y
        y = (c >> 3) - y
        mi += y if y >= 0 else 0 - y
        y = x - (c >> 3)
        hi += y if y >= 0 else 0 - y
        i += step
        n -= 1
    q[6] = a + 16777216
    q[7] = b + 16777216
    q[8] = c + 16777216
    q[9] = lo
    q[10] = mi
    q[11] = hi
    q[12] = pk


@micropython.viper
def lg(v: int) -> int:
    """16 * log2(v), v > 0."""
    n = 0
    x = v
    while x > 255:
        x >>= 8
        n += 8
    while x > 1:
        x >>= 1
        n += 1
    return n * 16 + (((v << 4) >> n) & 15)


class Listener(Thinker):
    """step() does a slice of the work and returns True when .result is ready:
    {"v", "ms" length, "bpm", "per" ms per beat, "t0" ms of the first beat, "nb",
    "d" which beat of the first `nb` starts a bar, "ok" how clear the beat is (0-100),
    "ev" 1 = evenly spaced, "bt" the beats in ms when they are not, "q" 1 = quick,
    "col" ms per waveform column, "bar" how the bars go if that changes on the way
    (see mapped)}, and .peaks, the waveform (a byte per column)."""

    def __init__(self, readinto, skip_to, info, nb=4, quick=False, most=MAX_HOPS, cuts=()):
        """`nb`: the beats in a bar that the song has. `cuts`: what marks() found."""
        rate, ch, bits, start, length = info
        self.readinto = readinto
        self.nb, self.quick, self.cuts = nb, quick, cuts
        w = bits // 8
        fb = w * ch
        self.fb, self.rate = fb, rate
        self.ms = length // fb * 1000 // rate
        # Start on a 512-byte block of the card: whole blocks are the fastest to read.
        skip = -start % 512
        self.off = skip // fb if skip % fb == 0 else 0
        self.frames = length // fb - self.off
        # Quick listens to half of each (longer) hop. It cannot leave out reading the
        # rest: to jump ahead, the card driver goes through the file from its start.
        hop, least = (256, 10) if quick else (128, 5)
        while self.frames // hop > most or hop * 1000 < least * rate:
            hop += 128
        self.hop = hop
        self.use = hop // 2 if quick else hop
        self.n = self.frames // hop
        # where an attack lies in the hop that shows it, on average (in hops)
        self.lead = -0.05 if quick else 0.2
        self.on = bytearray(self.n)     # how hard something starts here
        self.kinds = bytearray(self.n)  # low rise in the upper half, middle in the lower
        self.pk = bytearray(self.n)
        self.lv = array("H", [0] * 242)  # how many hops peak at each level (see loudest)
        self.per = max(1, CHUNK // (hop * fb))
        self.buf = bytearray(self.per * hop * fb)
        dt = 1.0 / rate
        k1 = int(4096 * (1 - math.exp(-2 * math.pi * 150 * dt)))
        k2 = int(4096 * (1 - math.exp(-2 * math.pi * 4000 * dt)))
        self.par = array("i", [self.use, fb, ch, w, max(1, k1), k2,
                                16777216, 16777216, 16777216, 0, 0, 0, 0])
        self.e = [(0, 0, 0)] * 3  # loudness of the last three hops
        self.i = 0
        self.pct = 0
        self.result = self.peaks = None
        self.work = None
        skip_to(start + self.off * fb)

    def step(self):
        if self.i < self.n:
            self.listen()
            self.pct = 90 * self.i // self.n
            return False
        if self.work is None:
            self.work = self.think()
        try:
            self.pct = next(self.work)
            return False
        except StopIteration:
            self.work = None
            return True

    # ---- first pass: the file
    def listen(self):
        got = self.readinto(self.buf)
        size = self.hop * self.fb
        k = got // size
        if not k:
            raise OSError("the card stopped reading")
        q, off, u = self.par, 0, self.use
        e1, e2, e3 = self.e
        for _ in range(min(k, self.per, self.n - self.i)):
            scan(self.buf, off, q)
            off += size
            # (512 = silence: hiss must not look like music)
            now = (lg(512 + q[9] * 16 // u), lg(512 + q[10] * 16 // u), lg(512 + q[11] * 16 // u))
            i = self.i
            # A low note swings slower than a hop, so it is compared by its loudest
            # hop of three. The others: against the louder of the last two.
            lo = max(0, now[0] - max(e1[0], e2[0], e3[0]))
            mi = max(0, now[1] - max(e1[1], e2[1]))
            hi = max(0, now[2] - max(e1[2], e2[2]))
            self.on[i] = min(255, lo + mi + hi // 2)
            self.kinds[i] = min(15, lo // 3) << 4 | min(15, mi // 3)
            self.pk[i] = min(255, q[12] >> 7)
            self.lv[lg(q[12] + 1)] += 1
            e1, e2, e3 = now, e1, e2
            self.i = i + 1
        self.e = (e1, e2, e3)
