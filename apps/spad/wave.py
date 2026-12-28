# Listens to a WAV file: its waveform, its beats and where each bar starts.
#
# The file is read once, front to back, in small pieces. For every hop (about 6 ms) three
# loudness values are taken: low (kick), middle (snare, voice) and high (hats). How much
# they rise from one hop to the next is the "onset" curve. The tempo is the one at which
# that curve repeats best, and the beats are the chain of hits that fits both the curve
# and the tempo (dynamic programming, after Ellis 2007, "Beat Tracking by Dynamic
# Programming"). If the beats turn out evenly spaced, as in any track made on a computer,
# one exact grid is laid through all of them, which is far finer than a single hop.
#
# Nothing here draws or knows about the app, so it is tested on a computer.
import math
from array import array
try:
    import micropython  # (the compiler looks for exactly "@micropython.viper")
except ImportError:  # a computer's Python (the tests)
    from spad import _viper as micropython
    from spad._viper import ptr8, ptr32

VERSION = 1
CHUNK = 8192
MAX_HOPS = 24000     # the longer the song, the longer a hop: memory stays the same
LO_BPM, HI_BPM = 55, 190


class BadWav(Exception):
    pass


def u16(b, i):
    return b[i] | b[i + 1] << 8


def u32(b, i):
    return u16(b, i) | u16(b, i + 2) << 16


def parse(read, size):
    """read(position, count) -> bytes. Returns (rate, channels, bits, data start, data length)."""
    h = read(0, 12)
    if len(h) < 12 or h[:4] != b"RIFF" or h[8:12] != b"WAVE":
        raise BadWav("This is not a WAV file")
    at, fmt = 12, None
    for _ in range(40):
        h = read(at, 8)
        if len(h) < 8:
            break
        n = u32(h, 4)
        if h[:4] == b"fmt ":
            f = read(at + 8, 16)
            if len(f) < 16:
                break
            if u16(f, 0) != 1 or u16(f, 14) not in (8, 16, 24):
                raise BadWav("Save it as a 16-bit PCM WAV")
            fmt = (u32(f, 4), u16(f, 2), u16(f, 14))
            if not (8000 <= fmt[0] <= 96000 and 1 <= fmt[1] <= 2):
                raise BadWav("Save it as 44100 Hz stereo")
        elif h[:4] == b"data":
            if not fmt:
                break
            n = min(n, size - at - 8)  # (a recording that was cut off, or 0 / "unknown")
            if n < fmt[0]:
                raise BadWav("The track is too short")
            return fmt + (at + 8, n)
        at += 8 + n + (n & 1)
    raise BadWav("This WAV file is damaged")


# ---- the inner loops, compiled to machine code on the PicoCalc. All numbers stay below
# 2^31 there (tests/test_wave.py runs them with 32-bit arithmetic to make sure).
@micropython.viper
def scan(src, off: int, par):
    """One hop. par: frames, bytes per frame step, channels, bytes per sample, two filter
    speeds, three filter states, then the results: low, middle, high, peak. (The states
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
        if x < 0:
            x = 0 - x
        if x > pk:
            pk = x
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
def corr(buf, par):
    """Correlation of the onset curve with itself `lag` hops later.
    par: length, lag, mean, result."""
    o = ptr8(buf)
    q = ptr32(par)
    n = q[0] - q[1]
    lag = q[1]
    m = q[2]
    t = 0
    i = 0
    while i < n:
        t += ((o[i] - m) * (o[i + lag] - m)) >> 4
        i += 1
    q[3] = t


@micropython.viper
def chain(buf, score, back, par):
    """Best chain of beats ending at each hop. par: length, shortest and longest step,
    then the penalty for each step from the shortest on."""
    o = ptr8(buf)
    c = ptr32(score)
    k = ptr8(back)
    q = ptr32(par)
    n = q[0]
    lo = q[1]
    hi = q[2]
    i = 0
    while i < n:
        best = 0
        at = 0
        lag = lo
        while lag <= hi and lag <= i:
            v = c[i - lag] - q[3 + lag - lo]
            if v > best:
                best = v
                at = lag
            lag += 1
        c[i] = best + (o[i] << 4)
        k[i] = at
        i += 1


@micropython.viper
def highest(score, a: int, b: int) -> int:
    """Where the best chain ends, from hop a up to hop b."""
    c = ptr32(score)
    k = a
    i = a
    while i < b:
        if c[i] > c[k]:
            k = i
        i += 1
    return k


@micropython.viper
def fold(buf, hist, par):
    """Lays the onset curve around a circle, one turn per `period`, and adds it up in 64
    places. par: length, turn per hop (2^24 = a whole turn)."""
    o = ptr8(buf)
    h = ptr32(hist)
    q = ptr32(par)
    n = q[0]
    inc = q[1]
    i = 0
    while i < 64:
        h[i] = 0
        i += 1
    i = 0
    t = 0
    while i < n:
        h[t >> 18] += o[i]
        t = (t + inc) & 0xFFFFFF
        i += 1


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


def taste(bpm):
    """People feel the beat near 100 rather than at half or double that."""
    return math.exp(-0.5 * (math.log(bpm / 95) / math.log(2) / 0.8) ** 2)


class Listener:
    """step() does a slice of the work and returns True when .result is ready:
    {"v", "ms" length, "bpm", "per" ms per beat, "t0" ms of the first beat, "nb",
    "d" which beat of the first `nb` starts a bar, "ok" how clear the beat is (0-100),
    "ev" 1 = evenly spaced, "bt" the beats in ms when they are not, "q" 1 = quick,
    "col" ms per waveform column}, and .peaks, the waveform (a byte per column)."""

    def __init__(self, readinto, skip_to, info, nb=4, quick=False, most=MAX_HOPS):
        rate, ch, bits, start, length = info
        self.readinto = readinto
        self.nb, self.quick = nb, quick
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
            e1, e2, e3 = now, e1, e2
            self.i = i + 1
        self.e = (e1, e2, e3)

    # ---- second pass: the numbers. A generator, so that Back always works.
    def think(self):
        self.buf = None
        on, n = self.on, self.n
        on[0] = on[1] = on[2] = 0
        hs = self.hop / self.rate  # seconds per hop
        mean = sum(on) // n
        q = array("i", [n, 0, mean, 0])
        top = min(n // 2, int(2 * self.nb * 60 / LO_BPM / hs) + 2)
        first = int(30 / HI_BPM / hs) - 1
        ac = array("f", bytes(4 * top + 4))
        # Widened hits, so that small timing differences still count as a repeat.
        soft = bytearray(on)
        wide = max(1, int(0.012 / hs + 0.5))
        for i in range(n):
            soft[i] = max(on[max(0, i - wide):i + wide + 1])
            if i % 4000 == 0:
                yield 90
        q[2] = sum(soft) // n
        corr(soft, q)
        zero = max(1, q[3]) / n
        for lag in range(first, top + 1):
            q[1] = lag
            corr(soft, q)
            ac[lag] = q[3] / (n - lag) / zero
            if lag % 40 == 0:
                yield 90 + 5 * lag // top

        def at(x):
            i = int(x)
            return ac[i] + (ac[i + 1] - ac[i]) * (x - i) if i < top else 0.0

        yield 95
        # The tempi that repeat best...
        cand = []
        b = float(LO_BPM)
        s0 = s1 = 0.0
        while b <= HI_BPM:
            p = 60 / b / hs
            s = at(p / 2) / 2 + at(p) + at(2 * p) + 2 * at(self.nb * p) + 1.5 * at(2 * self.nb * p)
            s = max(s, 0.0) * taste(b)
            if s1 > s0 and s1 >= s:
                cand.append((s1, p * 1.003))
            s0, s1 = s1, s
            b *= 1.003
        cand.sort(reverse=True)
        cand = cand[:6] or [(0, 60 / 95 / hs)]
        ac = None
        # ...are tried on the whole track: with the right bar length, every bar lands on
        # the same pattern. This also gives the tempo to a few thousandths of a beat.
        m, sq = sum(soft) / n, 0
        for v in soft:
            sq += (v - m) ** 2
        yield 96
        hist, par = array("i", [0] * 64), array("i", [n, 0])

        def clear(turn):
            """How far a pattern stands out when the track is folded; 1 = not at all."""
            par[1] = int(16777216 / turn + 0.5)
            fold(soft, hist, par)
            return sum((h - n * m / 64) ** 2 for h in hist) / max(1.0, sq)

        best, bp, bc = 0, cand[0][1], 0
        for s, p in cand:
            turn = self.nb * p
            fine = turn / n / 20
            c, x = 0, p
            k = int(0.012 / fine) + 1
            for j in range(-k, k + 1):
                v = clear(turn * (1 + j * fine))
                if v > c:
                    c, x = v, p * (1 + j * fine)
            # (Two bars tell a wrong 3:2 from the real thing better than one. The weights
            # were fitted on 140 made-up tracks: tests/test_wave.py has the generator.)
            v = s * s * c * math.sqrt(clear(2 * self.nb * x))
            if v > best:
                best, bp, bc = v, x, c
            yield 97
        beats = None
        if bc > 0.0013 * n:  # (a perfect repeat gives 0.0156)
            clear(bp)  # the beat inside the bar: where most of the hits are
            k = max(range(64), key=lambda i: hist[i - 1] + 2 * hist[i] + hist[(i + 1) % 64])
            b, beats = (k + 0.5) / 64 * bp, []
            while b < n:
                i = max(range(max(0, int(b) - 3), min(n, int(b) + 5)), key=lambda j: on[j])
                beats.append((i, on[i]))
                b += bp
        soft = None
        yield 97
        # A chain that is free to follow the player. If it finds clearly stronger hits
        # than the even grid does, the track is not that even after all.
        free, per = self.beats(on, bp if beats else cand[0][1], mean)

        def force(v):
            return sum(w for _, w in v) / max(1, len(v))
        if beats is None or force(free) > 1.25 * force(beats):
            beats = free
        yield 98
        self.finish(beats, per, hs)

    def beats(self, on, p, mean):
        """The chain of beats, in hops (with fractions), and their spacing."""
        # At half the detail: the chain only has to land on the right hit.
        n, z = self.n, 1
        half = on
        if p > 60:
            z = 2
            n //= 2
            half = bytearray(n)
            for i in range(n):
                half[i] = max(on[2 * i], on[2 * i + 1])
        p2 = p / z
        lo, hi = max(1, int(p2 * 0.8)), min(255, int(p2 * 1.25) + 1)
        sd = 0
        for v in half:
            sd += (v - mean) ** 2
        tight = 100 * 16 * math.sqrt(sd / n)
        par = array("i", [n, lo, hi])
        for lag in range(lo, hi + 1):
            par.append(int(tight * math.log(lag / p2) ** 2))
        # (the scores are 32-bit numbers in plain bytes: a list to start an array from
        # would take as much memory again)
        score, back = bytearray(4 * n), bytearray(n)
        chain(half, score, back, par)
        i = highest(score, max(0, n - hi), n)
        out = []
        while True:
            out.append(i * z)
            if not back[i]:
                break
            i -= back[i]
        out.reverse()
        score = back = half = None
        # each beat on the strongest rise near it
        r = 3 if z == 2 else 2
        fine = []
        for b in out:
            a, e = max(0, b - r), min(self.n, b + r + 2)
            k = max(range(a, e), key=lambda j: on[j])
            fine.append((k, on[k]))
        return fine, p

    def finish(self, beats, per, hs):
        # The first and last beats of the chain can lie in silence: leave those out.
        if len(beats) < 8 or per * hs < 0.2 or not sum(w for _, w in beats):
            # Next to nothing to go by: a plain grid, to be set by hand.
            per = 60 / 95 / hs
            beats = [(int(i * per), 1) for i in range(max(8, int(self.n / per)))]
            clear = 0
        else:
            clear = 100
        cut = max(1, sum(w for _, w in beats) // len(beats) // 4)
        solid = [(i, b, w) for i, (b, w) in enumerate(beats) if w >= cut]
        t0, slope, keep = beats[0][0], per, solid
        for width in (1e9, 6, 3, 2):  # straight line, each time without the strays
            use = [x for x in keep if abs(x[1] - t0 - slope * x[0]) <= width]
            if len(use) < 4:
                break
            sw = sum(w for _, _, w in use)
            mi = sum(i * w for i, _, w in use) / sw
            mb = sum(b * w for _, b, w in use) / sw
            d = sum(w * (i - mi) ** 2 for i, _, w in use)
            if d <= 0:
                break
            slope = sum(w * (i - mi) * (b - mb) for i, b, w in use) / d
            t0 = mb - slope * mi
        near = sum(1 for i, b, _ in solid if abs(b - t0 - slope * i) * hs < 0.025)
        even = near >= 0.7 * len(solid) and len(solid) >= 8
        ms = hs * 1000
        r = {"v": VERSION, "ms": self.ms, "nb": self.nb, "ev": 1 if even else 0,
             "q": 1 if self.quick else 0, "col": ms}
        if even:
            k = int((t0 + self.lead) / slope)  # start with the first beat of the file
            t0 -= k * slope
            r["ok"] = clear * near // len(solid)
            grid = [t0 + slope * i for i in range(int((self.n - t0) / slope) + 1)]
        else:
            grid = self.smooth([b for b, _ in beats])
            slope = (grid[-1] - grid[0]) / max(1, len(grid) - 1)
            r["ok"] = min(60, 100 * len(solid) // len(beats))
            r["bt"] = [int((g + self.lead) * ms) for g in grid]
            t0 = grid[0]
        lead = self.off * 1000 / self.rate + self.lead * ms
        r["per"], r["t0"] = slope * ms, t0 * ms + lead
        r["bpm"] = 60000 / r["per"]
        d = self.downbeat(grid)
        if d % 2:  # the beats found are the "ands": move all of it by half a beat
            if even:
                r["t0"] += r["per"] / 2
            else:
                b = r["bt"]
                r["bt"] = [(b[i] + b[i + 1]) // 2 for i in range(len(b) - 1)]
                r["t0"] = r["bt"][0]
        r["d"] = d // 2
        self.result = r
        self.peaks = self.pk
        self.on = self.kinds = None

    @staticmethod
    def smooth(b):
        """Takes the jitter out of hand-played beats, but follows their tempo."""
        out = []
        for i in range(len(b)):
            w = b[max(0, i - 2):i + 3]
            m = (len(w) - 1) / 2 + max(0, i - 2) - i
            c = sum(w) / len(w)
            d = (w[-1] - w[0]) / max(1, len(w) - 1)
            out.append((b[i] + c - m * d) / 2)
        return out

    def downbeat(self, grid):
        """Which half beat of the first bar is a "1"? A kick lifts the low sounds; a snare
        lifts the middle without them. Kick on 1 and snare on 2 and 4 (or on 3 in half
        time) is what nearly all rap, rock and pop has in common."""
        nb = self.nb
        m = 2 * nb
        kick, snare, hits = [0.0] * m, [0.0] * m, [0, 1]
        for i in range(len(grid) - 1):
            for h in (0, 1):
                a = int(grid[i] + (grid[i + 1] - grid[i]) * h / 2 + 0.5)
                k = self.kinds[max(0, a - 2):a + 3]
                if k:
                    lo, mi = max(x >> 4 for x in k), max(x & 15 for x in k)
                    kick[(2 * i + h) % m] += lo
                    snare[(2 * i + h) % m] += max(0, mi - lo)
                    hits[h] += max(self.on[max(0, a - 2):a + 3])
        usual = sorted(snare)[nb]  # what hats alone look like
        snare = [max(0, v - usual) for v in snare]
        up = max(kick) / max(1, max(snare), max(kick) / 8)  # a snare counts like a kick
        snare = [v * up for v in snare]
        # More is hit on the beats than between them.
        top = max(max(kick), max(snare)) / (hits[0] + hits[1])
        back = [[j for j in range(1, nb) if j % 2]] if nb % 2 == 0 else [list(range(1, nb))]
        if nb == 4:
            back.append([2])
        best, at = -1e9, 0
        for d in range(m):
            for b in back:
                v = kick[d] - snare[d] - 0.5 * kick[(d + nb) % m]
                for j in range(1, nb):
                    w = snare[(d + 2 * j) % m]
                    v += w * 1.5 / len(b) if j in b else -w / nb
                v += top * hits[d % 2]
                if v > best:
                    best, at = v, d
        return at


def usable(r):
    """Is this what a Listener wrote? (It is read back from the card, where anything
    can have happened to it.)"""
    def num(k, lo, hi, kinds=(int, float)):
        return type(r.get(k)) in kinds and lo <= r[k] <= hi
    try:
        bt = r.get("bt") or []
        return (r.get("v") == VERSION and num("ms", 1000, 7200000, (int,))
                and num("nb", 2, 12, (int,)) and num("per", 100, 4000)
                and num("t0", -10000, 10000) and num("d", 0, 11, (int,))
                and num("col", 1, 1000) and num("q", 0, 1, (int,))
                and num("ev", 0, 1, (int,)) and type(bt) is list and len(bt) < 5000
                and all(type(x) is int for x in bt)
                and all(bt[i] < bt[i + 1] for i in range(len(bt) - 1)))
    except Exception:
        return False


# ---- the grid, as the screens use it
class Grid:
    """Times of beats and bars. `half` = -1 half tempo, 1 double, `shift` = beats that
    beat 1 was moved by hand, `nudge` = ms the whole grid was moved."""

    def __init__(self, r, half=0, shift=0, nudge=0):
        self.nb = r["nb"]
        self.bt = r.get("bt")
        self.per, self.t0 = float(r["per"]), float(r["t0"])
        self.half = half
        self.d = r["d"]
        if half > 0:
            self.per /= 2
            self.d *= 2
        elif half < 0:
            self.t0 += (self.d % 2) * self.per
            self.per *= 2
            self.d //= 2
        self.d = (self.d + shift) % self.nb
        self.nudge = nudge
        if self.bt:
            b = self.bt
            if half > 0:
                self.bt = [x for i in range(len(b) - 1) for x in (b[i], (b[i] + b[i + 1]) // 2)]
            elif half < 0:
                self.bt = b[r["d"] % 2::2]
            if len(self.bt) < 2:
                self.bt = None

    def bpm(self):
        return 60000 / self.per

    def beat(self, ms):
        """Position in beats (with fractions) at a time; 0 = the first beat."""
        ms -= self.nudge
        b = self.bt
        if not b or ms <= b[0]:
            return (ms - (b[0] if b else self.t0)) / self.per
        if ms >= b[-1]:
            return len(b) - 1 + (ms - b[-1]) / self.per
        lo, hi = 0, len(b) - 1
        while hi - lo > 1:
            m = (lo + hi) // 2
            if b[m] <= ms:
                lo = m
            else:
                hi = m
        return lo + (ms - b[lo]) / max(1, b[hi] - b[lo])

    def at(self, beat):
        """The time of a position in beats."""
        b = self.bt
        if b and 0 <= beat < len(b) - 1:
            i = int(beat)
            t = b[i] + (b[i + 1] - b[i]) * (beat - i)
        elif b:
            t = b[0] + beat * self.per if beat < 0 else b[-1] + (beat - len(b) + 1) * self.per
        else:
            t = self.t0 + beat * self.per
        return t + self.nudge

    def bar(self, ms):
        """Position in bars. Bar 0 is the first whole one."""
        return (self.beat(ms) - self.d) / self.nb

    def bar_at(self, bar):
        return self.at(bar * self.nb + self.d)
