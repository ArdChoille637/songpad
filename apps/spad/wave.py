# What SongPad knows about a WAV file: what is in it, the marks a music program left in
# it, and the grid of beats and bars that was heard in it (hear.py listens, once; after
# that the grid is read from the card and this is all that is needed to play along).
#
# Nothing here draws or knows about the app, so it is tested on a computer.
import math

VERSION = 2          # of what a Listener writes (see usable)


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


def hint(name):
    """What a mark's name says: (bpm, beats per bar), 0 for what it does not say.
    "Tempo: 98.0", "100 bpm" and "3/4" are understood."""
    s = "".join([chr(c) if 32 <= c < 127 else " " for c in bytes(name).split(b"\0")[0]]).lower()
    bpm = nb = 0
    i, n = 0, len(s)
    while i < n:
        if not s[i].isdigit():
            i += 1
            continue
        j = i
        while j < n and (s[j].isdigit() or s[j] == "."):
            j += 1
        try:
            v = float(s[i:j])
        except ValueError:
            v = 0
        if s[j:j + 1] == "/":
            k = j + 1
            while k < n and s[k].isdigit():
                k += 1
            if s[j + 1:k] in ("2", "4", "8", "16") and v in (2, 3, 4, 5, 6, 7, 9, 12):
                nb = int(v)
            j = k
        elif not bpm and ("tempo" in s[:i] or s[j:].lstrip()[:3] == "bpm") and 40 <= v <= 250:
            bpm = v
        i = j
    return bpm, nb


def marks(read, size, rate, most=200):
    """Where the file itself says its tempo or time signature changes:
    [(ms, bpm, beats per bar)], 0 for what a mark does not say. Programs for making
    music write such marks (Logic: one named "Tempo: 98.0" at every change)."""
    cues, names = {}, {}
    try:
        at = 12
        for _ in range(40):
            h = read(at, 8)
            if len(h) < 8:
                break
            n = u32(h, 4)
            if h[:4] == b"cue ":
                c = read(at + 8, min(n, 4 + 24 * most))
                if u32(c, 0) > most:  # (half a map of the tempo is worse than none)
                    return []
                for i in range(min(u32(c, 0), (len(c) - 4) // 24)):
                    cues[u32(c, 4 + 24 * i)] = u32(c, 24 + 24 * i)
            elif h[:4] == b"LIST" and n >= 4:
                c = read(at + 8, min(n, 12288))
                i = 4 if c[:4] == b"adtl" else len(c)
                while i + 12 <= len(c):
                    m = u32(c, i + 4)
                    if c[i:i + 4] == b"labl":
                        names[u32(c, i + 8)] = c[i + 12:i + 8 + min(m, 68)]
                    i += 8 + m + (m & 1)
            at += 8 + n + (n & 1)
            if at >= size:
                break
    except Exception:
        return []
    out = []
    for k in cues:
        bpm, nb = hint(names.get(k, b""))
        if bpm or nb:
            out.append((cues[k] * 1000 // rate, bpm, nb))
    out.sort()
    return out


def usable(r):
    """Is this what a Listener wrote? (It is read back from the card, where anything
    can have happened to it.)"""
    def num(k, lo, hi, kinds=(int, float)):
        return type(r.get(k)) in kinds and lo <= r[k] <= hi
    try:
        bt, bars = r.get("bt") or [], r.get("bar")
        if bars is not None:
            if not (type(bars) is list and 0 < len(bars) <= 24):
                return False
            at = -1
            for e in bars:
                if not (type(e) is list and len(e) == 3 and all(type(x) is int for x in e)
                        and at < e[0] < (len(bt) or 20000) and 2 <= e[1] <= 12 and 0 <= e[2] < e[1]):
                    return False
                at = e[0]
        return (r.get("v") == VERSION and num("ms", 1000, 7200000, (int,))
                and num("nb", 2, 12, (int,)) and num("per", 100, 4000)
                and num("t0", -10000, 10000) and num("d", 0, 11, (int,))
                and num("col", 1, 1000) and num("q", 0, 1, (int,))
                and num("top", 1, 32767, (int,))
                and num("ev", 0, 1, (int,)) and type(bt) is list and len(bt) < 5000
                and all(type(x) is int for x in bt)
                and all(bt[i] < bt[i + 1] for i in range(len(bt) - 1)))
    except Exception:
        return False


def rescale(tab, half, off=0):
    """A table of bars ([[first beat of a part, beats per bar, which of them is a "1"]])
    for a grid with twice (half = 1) or half as many beats. `off`: the beat of the
    full grid that the halved one starts on."""
    out = []
    for s, n, d in tab:
        if half > 0:
            out.append([2 * s + off, n, 2 * d % n])
        else:
            s2 = max(0, (s - off + 1) // 2)
            out.append([s2, n, ((s + d - off + 1) // 2 - s2) % n])
    return out


# ---- the grid, as the screens use it
class Grid:
    """Times of beats and bars. `half` = -1 half tempo, 1 double; `table` = how the bars
    go when that was set by hand (as "bar" in a result, for the beats as `half` leaves
    them); `nudge` = ms the whole grid was moved."""

    def __init__(self, r, half=0, table=None, nudge=0):
        self.bt = r.get("bt")
        self.per, self.t0 = float(r["per"]), float(r["t0"])
        self.half, self.nudge = half, nudge
        heard = r.get("bar") or [[0, r["nb"], r["d"]]]
        self.off = off = heard[0][2] % 2
        if half > 0:
            self.per /= 2
        elif half < 0:
            self.t0 += off * self.per
            self.per *= 2
        if self.bt:
            b = self.bt
            if half > 0:
                self.bt = [x for i in range(len(b) - 1) for x in (b[i], (b[i] + b[i + 1]) // 2)]
            elif half < 0:
                self.bt = b[off::2]
            if len(self.bt) < 2:
                self.bt = None
        if half:
            heard = rescale(heard, half, off if half < 0 else 0)
        self.set(table or heard)
        if not self.tab:
            self.set(heard)

    def set(self, table):
        """Take the bars from a table. What cannot be right in it is left out."""
        self.tab = t = []  # (beat of the part's first "1", beats per bar, its first bar, its first beat)
        bar = 0
        for e in table:
            s, n, d = e
            if not (2 <= n <= 12 and s >= 0):
                continue
            one = s + d % n
            if t:
                gap = one - t[-1][0]
                if gap <= 0 or s <= t[-1][3]:
                    continue
                bar += (gap + t[-1][1] - 1) // t[-1][1]
            t.append((one, n, bar, s))
        if t:
            self.nb, self.d = t[0][1], t[0][0]
        # the tempo of each part
        self.tempi = []
        b = self.bt
        for k, e in enumerate(t):
            per = self.per
            if b and len(t) > 1:
                lo = min(len(b) - 2, e[0] if k else 0)
                hi = min(len(b) - 1, t[k + 1][0]) if k + 1 < len(t) else len(b) - 1
                if hi > lo:
                    per = (b[hi] - b[lo]) / (hi - lo)
            self.tempi.append(60000 / per)

    def table(self):
        """The bars as a table, to change and hand back."""
        return [[s, n, one - s] for one, n, _, s in self.tab]

    def part(self, beat):
        """Which part a beat is in."""
        t = self.tab
        k = len(t) - 1
        while k > 0 and t[k][0] > beat:
            k -= 1
        return k

    def bpm(self, ms=None):
        """The tempo: of the part a time is in, when the parts have their own."""
        if ms is None or len(self.tab) < 2:
            return 60000 / self.per
        return self.tempi[self.part(self.beat(ms))]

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

    def where(self, beat):
        """(bar, beat in that bar, beats in that bar) of a beat. Bar 0 is the first
        whole one; the last bar of a part is as long as the part leaves it."""
        t = self.tab
        b = math.floor(beat)
        k = self.part(b)
        one, n, first, _ = t[k]
        j = (b - one) // n
        size = n
        if k + 1 < len(t) and one + (j + 1) * n > t[k + 1][0]:
            size = t[k + 1][0] - one - j * n
        return first + j, b - one - j * n, size

    def bar(self, ms):
        """Position in bars (with fractions)."""
        t = self.tab
        b = self.beat(ms)
        k = self.part(b)
        one, n, first, _ = t[k]
        x = (b - one) / n
        if k + 1 < len(t):
            last = t[k + 1][2] - first - 1  # the part's last bar can be a short one
            if x > last:
                p = one + last * n
                x = last + (b - p) / (t[k + 1][0] - p)
        return first + x

    def bar_beat(self, bar):
        """The beat a bar starts on."""
        t = self.tab
        k = len(t) - 1
        while k > 0 and t[k][2] > bar:
            k -= 1
        one, n, first, _ = t[k]
        j = bar - first
        if k + 1 < len(t):
            last = t[k + 1][2] - first - 1
            if j > last:
                p = one + last * n
                return p + (j - last) * (t[k + 1][0] - p)
        return one + j * n

    def bar_at(self, bar):
        return self.at(self.bar_beat(bar))
