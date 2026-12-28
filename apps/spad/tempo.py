# The second half of listening to a WAV file (hear.py is the first): the tempo and the
# beats, from how hard something starts in every hop. (bars.py: where each bar starts.)
#
# The tempo is the one at which that "onset" curve repeats best, and the beats are the
# chain of hits that fits both the curve and the tempo (dynamic programming, after Ellis
# 2007, "Beat Tracking by Dynamic Programming"). If the beats turn out evenly spaced, as
# in any track made on a computer, one exact grid is laid through all of them, which is
# far finer than a single hop.
#
# Nothing here draws or knows about the app, so it is tested on a computer.
import math
from array import array
try:
    import micropython  # (the compiler looks for exactly "@micropython.viper")
except ImportError:  # a computer's Python (the tests)
    from spad import _viper as micropython
    from spad._viper import ptr8, ptr32
from spad.bars import Bars
from spad.wave import VERSION

LO_BPM, HI_BPM = 55, 190


# ---- the inner loops, compiled to machine code on the PicoCalc. All numbers stay below
# 2^31 there.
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


def loudest(levels, n):
    """How high the track's loud moments reach, of 32767: the level that only 1 hop in
    500 goes over (a lone click or two are not what the track sounds like). `levels`:
    how many of the `n` hops peak at each lg() step."""
    over, i = 0, len(levels) - 1
    while i > 0 and over + levels[i] <= max(2, n // 500):
        over += levels[i]
        i -= 1
    return max(1, min(32767, ((17 + i % 16) << (i // 16)) >> 4))  # (where that step ends)


def taste(bpm):
    """People feel the beat near 100 rather than at half or double that."""
    return math.exp(-0.5 * (math.log(bpm / 95) / math.log(2) / 0.8) ** 2)


class Thinker(Bars):
    """What a Listener (hear.py) does once it has been through the file. It uses the
    Listener's on, kinds, pk, lv, n, hop, rate, off, lead, ms, nb, quick and cuts."""

    # ---- second pass: the numbers. A generator, so that Back always works.
    def think(self):
        self.buf = None
        hs = self.hop / self.rate  # seconds per hop
        r = {"v": VERSION, "ms": self.ms, "q": 1 if self.quick else 0, "col": hs * 1000}
        tempi = [(ms, bpm) for ms, bpm, _ in self.cuts if bpm and ms < self.ms - 1000]
        sigs = [(ms, nb) for ms, _, nb in self.cuts if nb and ms < self.ms - 1000]
        if len(tempi) > 1:
            yield 95
            self.mapped(tempi, sigs, r, hs)
        else:
            p = {"bpm": tempi[0][1] if tempi else 0,
                 "nb": sigs[0][1] if sigs and sigs[0][0] < 250 else 0}
            for pct in self.tempo(hs, p):
                yield pct
            yield 99
            self.finish(p, r, hs, sigs)
        r["bpm"] = 60000 / r["per"]
        r["top"] = loudest(self.lv, self.n)
        self.result = r
        self.peaks = self.pk
        self.on = self.kinds = None

    def tempo(self, hs, part):
        """The tempo and the beats, into `part`. In it: "bpm", the tempo if a mark in
        the file gives it, and "nb", the beats in a bar if a mark gives those."""
        on, n = self.on, self.n
        on[0] = on[1] = on[2] = 0
        mean = sum(on) // n
        q = array("i", [n, 0, mean, 0])
        nb, again = part["nb"] or self.nb, not part["nb"]

        def reach(nb):
            """The longest repeat that is looked at: two bars at the slowest tempo."""
            return min(n // 2, int(2 * nb * 60 / LO_BPM / hs) + 2)
        top = reach(max(nb, 4) if again else nb)  # (4: it may be tried in fours as well)
        lim = reach(nb)
        first = max(1, int(30 / HI_BPM / hs) - 1)  # (1: a very long track has long hops)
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
            return ac[i] + (ac[i + 1] - ac[i]) * (x - i) if i < lim else 0.0

        m, sq = sum(soft) / n, 0
        for v in soft:
            sq += (v - m) ** 2
        hist, par = array("i", [0] * 64), array("i", [n, 0])

        def clear(turn):
            """How far a pattern stands out when the track is folded; 1 = not at all."""
            par[1] = int(16777216 / turn + 0.5)
            fold(soft, hist, par)
            return sum((h - n * m / 64) ** 2 for h in hist) / max(1.0, sq)

        def force(v):
            return sum(w for _, w in v) / max(1, len(v))

        while True:
            yield 95
            # The tempi that repeat best (near the tempo a mark in the file gives)...
            cand = []
            b, last = float(LO_BPM), HI_BPM
            if part["bpm"]:
                b, last = part["bpm"] * 0.96, part["bpm"] * 1.04
            s0 = s1 = 0.0
            while b <= last:
                p = 60 / b / hs
                s = at(p / 2) / 2 + at(p) + at(2 * p) + 2 * at(nb * p) + 1.5 * at(2 * nb * p)
                s = max(s, 0.0) * taste(b)
                if s1 > s0 and s1 >= s:
                    cand.append((s1, p * 1.003))
                s0, s1 = s1, s
                b *= 1.003
            cand.sort(reverse=True)
            if not cand:
                cand = [(1 if part["bpm"] else 0, 60 / (part["bpm"] or 95) / hs)]
            cand = cand[:6]
            # ...are tried on the whole stretch: with the right bar length, every bar lands
            # on the same pattern. This also gives the tempo to a few thousandths of a beat.
            yield 96
            best, bp, bc = 0, cand[0][1], 0
            for s, p in cand:
                turn = nb * p
                fine = turn / n / 20
                c, x = 0, p
                k = int(0.012 / fine) + 1
                for j in range(-k, k + 1):
                    v = clear(turn * (1 + j * fine))
                    if v > c:
                        c, x = v, p * (1 + j * fine)
                # (Two bars tell a wrong 3:2 from the real thing better than one. The weights
                # were fitted on 140 made-up tracks: tests/test_wave.py has the generator.)
                v = s * s * c * math.sqrt(clear(2 * nb * x))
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
            yield 97
            # A chain that is free to follow the player. If it finds clearly stronger hits
            # than the even grid does, the track is not that even after all.
            free, per = self.beats(on, bp if beats else cand[0][1], mean)
            if beats is not None and force(free) <= 1.25 * force(beats):
                break
            beats = free
            # Not even: was that for counting it in fours when it goes in threes (or the
            # other way round)? Then once more, counted the way it sounds.
            other = self.meter(self.accents(on, [b for b, _ in free], per), nb) if again else nb
            if other == nb:
                break
            nb, again = other, False
            lim = reach(nb)
        soft = ac = None
        yield 98
        self.fit(beats, per, hs, part)

    def beats(self, on, p, mean):
        """The chain of beats, in hops (with fractions), and their spacing."""
        # At half the detail: the chain only has to land on the right hit.
        n, z, whole = len(on), 1, len(on)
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
            a, e = max(0, b - r), min(whole, b + r + 2)
            k = max(range(a, e), key=lambda j: on[j])
            fine.append((k, on[k]))
        return fine, p

    def fit(self, beats, per, hs, part):
        """Are the beats evenly spaced? Then they are put on a straight line. Into
        `part`: "ev", "ok", "per" and "t0" (in hops) and "grid", the beats."""
        n = self.n
        # The first and last beats of the chain can lie in silence: leave those out.
        if len(beats) < 8 or per * hs < 0.2 or not sum(w for _, w in beats):
            # Next to nothing to go by: a plain grid, to be set by hand.
            per = 60 / (part["bpm"] or 95) / hs
            beats = [(int(i * per), 1) for i in range(max(8, int(n / per)))]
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
        if even:
            # start with the first beat of the file (one right at its start counts,
            # also when it is found a few milliseconds before that)
            k = int((t0 + self.lead + 0.03 / hs) / slope)
            t0 -= k * slope
            part["ok"] = clear * near // len(solid)
            grid = [t0 + slope * i for i in range(int((n - t0) / slope) + 1)]
        else:
            grid = self.smooth([b for b, _ in beats])
            slope = (grid[-1] - grid[0]) / max(1, len(grid) - 1)
            part["ok"] = min(60, 100 * len(solid) // len(beats))
            t0 = grid[0]
        part["ev"], part["per"], part["t0"], part["grid"] = 1 if even else 0, slope, t0, grid
