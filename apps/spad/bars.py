# The last part of listening to a WAV file (after hear.py and tempo.py): how many beats
# make a bar, which beat is the "1", and how the bars go in a track whose tempo or time
# signature changes on the way.
#
# Nothing here draws or knows about the app, so it is tested on a computer.
import math

MIN_PART = 5         # seconds a tempo has to hold, for bars to be counted from its mark
METER = 6, 4         # how clearly the accents must come in threes, or in twos, to say so


class Bars:
    """Part of a Listener (see tempo.Thinker)."""

    def finish(self, p, r, hs, sigs):
        """The result for a track that was heard: "bpm", "per", "t0", "nb", "d" and
        "bt" as the class says, and "bar" if marks in the file change the time signature."""
        ms = hs * 1000
        lead = self.off * 1000 / self.rate + self.lead * ms
        grid = p["grid"]
        nb = p["nb"] or self.meter(self.accents(self.on, grid, p["per"]), self.nb)
        r["nb"], r["ev"], r["ok"] = nb, p["ev"], p["ok"]
        r["per"], r["t0"] = p["per"] * ms, p["t0"] * ms + lead
        if not p["ev"]:
            r["bt"] = [int(g * ms + lead) for g in grid]
        d = self.downbeat(grid, nb)
        if self.cuts and self.cuts[0][0] < 50:
            # A file with marks comes from a program for making music, and such a file
            # starts on a "1" as a rule: so if a beat is there, that is the "1".
            at = grid[0] + lead / ms
            k = math.floor(at / p["per"] + 0.5)
            if abs(at - k * p["per"]) < p["per"] / 6:
                d = -2 * k % (2 * nb)
        if d % 2:  # the beats found are the "ands": move all of it by half a beat
            if p["ev"]:
                r["t0"] += r["per"] / 2
            else:
                b = r["bt"]
                r["bt"] = [(b[i] + b[i + 1]) // 2 for i in range(len(b) - 1)]
                r["t0"] = r["bt"][0]
        r["d"] = d // 2
        # Marks that give a time signature: the bars are counted from each of them.
        tab, b = [[0, nb, r["d"]]], r.get("bt")
        for t, n in sigs:
            if b:
                i = min(range(len(b)), key=lambda j: abs(b[j] - t))
            else:
                i = int((t - r["t0"]) / r["per"] + 0.5)
            if i > tab[-1][0] and len(tab) < 24:
                tab.append([i, n, 0])
        if len(tab) > 1:
            tab[0][2] = r["d"] = tab[1][0] % nb  # (counted back from the first of them)
            r["bar"] = tab

    def mapped(self, tempi, sigs, r, hs):
        """The result for a file with a map of its tempo (two or more marks that name
        one): every beat ("bt") comes from the map and none is heard. A mark after
        which the tempo holds for a while is taken as the start of a bar, and the beats
        are counted from there. "bar" says how the bars go: [[the first beat of a part,
        beats in a bar, which of them is a "1"]]. How many beats a bar has is heard
        from the accents, unless a mark gives the time signature."""
        ms = hs * 1000
        lead = self.off * 1000 / self.rate + self.lead * ms
        if tempi[0][0] > 50:
            tempi = [(0, tempi[0][1])] + tempi
        at = [0] + [t for t, _ in tempi[1:]]          # where each stretch starts (ms),
        per = [60000 / bpm for _, bpm in tempi]       # its ms per beat,
        end = at[1:] + [self.ms - 1]                  # and where it ends
        n = len(at)
        firsts = [0] + [i for i in range(1, n) if end[i] - at[i] >= MIN_PART * 1000][:23]
        bt, starts = [], []
        for gi, i0 in enumerate(firsts):
            i1 = firsts[gi + 1] if gi + 1 < len(firsts) else n
            beats = sum([(end[i] - at[i]) / per[i] for i in range(i0, i1)])
            first, step = 0.0, 1.0
            if i1 < n:  # up to a mark where a bar starts: a whole number of beats
                whole = int(beats + 0.5)
                if not whole:
                    continue
                if gi or abs(beats - whole) < 0.06:
                    step = beats / whole
                else:  # the track starts inside a beat: counted back from the mark
                    first = beats - int(beats)
            starts.append(len(bt))
            gone, k = 0.0, 0  # beats gone by when a stretch starts, beats put down
            for i in range(i0, i1):
                span = (end[i] - at[i]) / per[i]
                while first + k * step < gone + span - 1e-6:
                    bt.append(int(at[i] + (first + k * step - gone) * per[i] + 0.5))
                    k += 1
                gone += span
        said = {}
        for t, nb in sigs:
            said[min(range(len(bt)), key=lambda j: abs(bt[j] - t))] = nb
        cuts = sorted(set([0] + starts + list(said)))[:24]
        bars, nb = [], 0
        for k, s in enumerate(cuts):
            e = cuts[k + 1] if k + 1 < len(cuts) else len(bt)
            g = bt[s:e]
            if s in said:
                nb = said[s]
            mine = nb or self.meter(
                self.accents(self.on, [(x - lead) / ms for x in g],
                             (g[-1] - g[0]) / max(1, len(g) - 1) / ms if len(g) > 1 else 100),
                self.nb, e - s if e < len(bt) else 0)
            # (the first part is counted back from its end, the others start on a "1")
            bars.append([s, mine, (e - s) % mine if k == 0 and e < len(bt) else 0])
        r["bt"], r["bar"], r["ev"], r["ok"] = bt, bars, 1, 100
        r["nb"], r["d"], r["t0"] = bars[0][1], bars[0][2], bt[0]
        r["per"] = (bt[-1] - bt[0]) / max(1, len(bt) - 1)

    def accents(self, on, at, per):
        """How much starts on each beat (at hops `at` of `on`, `per` hops apart): all
        of it from just before the beat to a little after, because a strummed chord
        or a slow attack comes late."""
        a = int(0.02 * self.rate / self.hop + 0.5)
        b = int(min(0.08 * self.rate / self.hop, per / 5) + 0.5) + 1
        top = len(on)
        return [sum(on[max(0, x - a):x + b]) for x in [int(v + 0.5) for v in at] if 0 <= x < top]

    def meter(self, seq, usual, whole=0):
        """Beats per bar, from how hard each beat is hit: `usual` (what the song says),
        unless the accents clearly come in threes where that has twos and fours, or the
        other way round. `whole`: that many beats are known to be whole bars."""
        n = len(seq)
        three = two = 0.0
        if n >= 12:
            m = sum(seq) / n
            tot = sum((v - m) ** 2 for v in seq)

            def stands_out(nb):
                """How much the beats of a bar differ from each other, against chance."""
                between = 0.0
                for k in range(nb):
                    c = seq[k::nb]
                    between += len(c) * (sum(c) / len(c) - m) ** 2
                return between / (nb - 1) / max(1e-9, (tot - between) / (n - nb))
            three, two = stands_out(3), max(stands_out(2), stands_out(4))
        triple = usual % 3 == 0
        if not triple and three > METER[0] and three > 3 * two:
            return 3
        if triple and two > METER[1] and two > 2.5 * three:
            return 4
        if whole and whole % usual:  # the song's own bars do not fit between the marks
            for nb in ((4, 2) if triple else (3,)):
                if whole % nb == 0 and (three, two)[triple] >= (two, three)[triple]:
                    return nb
        return usual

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

    def downbeat(self, grid, nb):
        """Which half beat of the first bar is a "1"? A kick lifts the low sounds; a snare
        lifts the middle without them. Kick on 1 and snare on 2 and 4 (or on 3 in half
        time) is what nearly all rap, rock and pop has in common."""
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
