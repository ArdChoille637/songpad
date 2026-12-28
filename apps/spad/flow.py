# Lays lyrics over a beat grid: when each line starts and on which 16th each syllable falls.
# Pure code, tested on a computer. (wave.py finds the grid, scr_wave.py shows all of it.)
from spad import sylls

# Words that are seldom stressed.
WEAK = set("a an the of and to in on at for with from as is are was were be am it its i me my "
           "you your he she we us our they them his her or but so if than that this i'm it's "
           "do does did have has had can will by up out into".split())
# How much each 16th of a beat pair wants a stressed syllable: 1, "and" and the rest.
PULL = (8, 0, 3, 0, 5, 0, 3, 0, 7, 0, 3, 0, 6, 0, 3, 0)


def lines(order, secs):
    """Every sung line in playing order: [(section label or "", text)]; the label stands
    at the first line of its section only."""
    out = []
    for sid in order:
        sc = secs.get(sid)
        if not sc:
            continue
        name = sc.get("label", "")
        for ln in sc["lines"]:
            t = ln.get("t", "").strip()
            if t:
                out.append((name, t))
                name = ""
    return out


def pieces(word):
    """A word cut into its syllables, roughly: "running" -> ["run", "ning"]."""
    n = sylls.word_syllables(word)
    if n < 2:
        return [word]
    low = word.lower()
    starts = []  # where each group of vowels begins and ends
    i = 0
    while i < len(low):
        if low[i] in sylls._V:
            j = i
            while j < len(low) and low[j] in sylls._V:
                j += 1
            starts.append((i, j))
            i = j
        else:
            i += 1
    starts = starts[:n]
    out, at = [], 0
    for k in range(len(starts) - 1):
        a, b = starts[k][1], starts[k + 1][0]
        cut = b - 1 if b - a >= 1 else b  # one consonant goes with the next syllable...
        if b - a >= 2 and low[b - 2:b] in ("th", "ch", "sh", "ph", "tr", "br", "dr", "gr", "bl", "pl"):
            cut = b - 2  # ...and so do pairs that belong together
        out.append(word[at:cut])
        at = cut
    out.append(word[at:])
    return out


def cut(text):
    """A line as syllables: [(start, end, stress 0-2)], positions in the text."""
    out, at = [], 0
    for w in text.replace("-", " ").split():
        i = text.find(w, at)
        at = i + len(w)
        if not any(c.isalpha() or c.isdigit() for c in w):
            continue
        weak = "".join(c for c in w.lower() if c.isalpha() or c == "'") in WEAK
        p = pieces(w)
        for k, s in enumerate(p):
            out.append((i, i + len(s), 0 if weak else 2 if k == 0 else 0))
            i += len(s)
    return out


def place(stress, steps=16):
    """One step (16th) for each syllable, in order: stressed ones on strong steps, the
    last stressed one near the bar's last beat, small gaps. More syllables than fit are
    spread evenly, in fractions of a step."""
    n = len(stress)
    if not n:
        return []
    last = steps - 2  # room to breathe
    if n > last:
        return [i * (steps - 1) / n for i in range(n)]
    big = 1e9
    rhyme = n - 1
    while rhyme > 0 and not stress[rhyme]:
        rhyme -= 1
    goal = steps - 4
    if n * 2 < steps - 4:  # a short line need not be stretched over the bar
        goal = max(4, (n * 2 + 3) // 4 * 4)
    old, back = None, []
    for i in range(n):
        row, bk = [big] * steps, [0] * steps
        for p in range(i, last - (n - 1 - i) + 1):
            w = PULL[p % 16]
            c = (8 - w) * stress[i] if stress[i] else w * 0.35
            if i == rhyme:
                c += abs(p - goal) * 4
            if old is None:
                row[p] = c + p * 0.6
                continue
            for q in range(max(0, p - 4), p):
                g = p - q
                v = old[q] + c + (0.4 if g == 1 else (g - 2) * 1.5)
                if v < row[p]:
                    row[p], bk[p] = v, q
        back.append(bk)
        old = row
    p = min(range(steps), key=lambda k: old[k])
    out = [p]
    for i in range(n - 1, 0, -1):
        p = back[i][p]
        out.append(p)
    out.reverse()
    return out


class Plan:
    """When each line and syllable comes. cfg is the song's "wav" entry: "b" the bar the
    first line starts in, "r" bars per line, "m" the times (ms) tapped for the lines."""

    def __init__(self, grid, rows, cfg):
        self.g, self.rows = grid, rows
        self.first, self.bars = cfg.get("b", 0), max(1, cfg.get("r", 1))
        self.marks = cfg.get("m") or []
        self.kept = {}

    def start(self, i):
        """The time at which line i starts, in ms."""
        m = self.marks
        if i < len(m):
            return m[i]
        g = self.g
        if m:  # after the last tap: on in the usual steps, from the nearest bar
            bar = int(g.bar(m[-1]) + 0.5) + (i - len(m) + 1) * self.bars
        else:
            bar = self.first + i * self.bars
        return g.bar_at(bar)

    def at(self, ms):
        """The line being sung at a time, or -1 before the first."""
        lo, hi = -1, len(self.rows)
        while hi - lo > 1:
            m = (lo + hi) // 2
            if self.start(m) <= ms:
                lo = m
            else:
                hi = m
        return lo

    def sylls(self, i):
        """The syllables of line i: [(start, end in the text, time in ms)]."""
        got = self.kept.get(i)
        if got is None:
            g = self.g
            cs = cut(self.rows[i][1])
            b0 = g.beat(self.start(i))
            room = g.beat(self.start(i + 1)) - b0  # beats until the next line
            steps = max(4, min(16 * self.bars, int(room * 4 + 0.5)))
            pos = place([c[2] for c in cs], steps)
            got = [(c[0], c[1], g.at(b0 + p / 4)) for c, p in zip(cs, pos)]
            if len(self.kept) > 6:
                self.kept.clear()
            self.kept[i] = got
        return got

    def crowded(self, i):
        """Syllables per second when that is more than most people can say, else 0."""
        n = len(cut(self.rows[i][1]))
        sec = (self.start(i + 1) - self.start(i)) / 1000
        rate = n / max(0.1, sec)
        return rate if rate > 8 else 0
