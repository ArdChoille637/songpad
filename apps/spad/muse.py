# What a song is about, and which rhymes suit it. Pure logic on top of the word banks:
# no screen code, no network, no writing to the card.
#
# Study reads the whole song once, a few words at a time so a progress bar can move:
# themes from the words (title and repeated sections count more), mood from the chords,
# key, mode and tempo, and for each kind of section its rhyme scheme and line lengths.
# suggest() then ranks the rhymes for one line with all of that.
from spad import theory
from spad.words import words_in, spans

# letter: (name, how bright the theme is, -1 to 1). Letters as in tools/make_words.py.
THEMES = {
    "L": ("love", 0.6), "B": ("heartbreak", -0.8), "G": ("loss", -1.0), "J": ("joy", 1.0),
    "D": ("dancing", 0.8), "H": ("hope", 0.7), "S": ("spirit", 0.2), "R": ("the road", 0.1),
    "O": ("home", 0.4), "N": ("night", -0.3), "W": ("water", 0.0), "E": ("nature", 0.3),
    "K": ("work", -0.2), "F": ("fight", -0.7), "T": ("time", -0.2), "C": ("drinking", 0.0),
}
VERSION = 1      # stored with a study: a newer reader studies the song again
ENOUGH = 8       # theme points a song needs before its themes mean anything


def mood(song, chords):
    """(brightness -1..1, energy 0..1) from chords, mode and tempo. `chords` may repeat."""
    up = down = 0
    for ch in chords:
        q = theory.split_chord(ch)[1]
        if q[:3] in ("dim", "aug") or q[:1] == "m" and q[:3] != "maj":
            down += 1
        elif q[:3] != "sus" and q[:1] != "5":  # those are neither major nor minor
            up += 1
    base = 0.5 if song.get("mode", "major") == "major" else -0.5
    if up + down:
        # a major key brings three minor chords along, a minor key as many major ones:
        # the share counts, but the key's own mode always has a say
        base = base * 0.6 + 0.7 * (up - down) / (up + down)
    energy = (song.get("tempo", 100) - 60) / 100
    return max(-1.0, min(1.0, base)), max(0.0, min(1.0, energy))


def usable(r):
    """Is this a study as finish() makes it? It is read from a file on the card, which
    can be damaged, and three screens count on what is in it."""
    try:
        ok = (r["v"] == VERSION and isinstance(r["sig"], str) and len(r["mood"]) == 2
              and isinstance(r["shape"], dict) and isinstance(r["th"], list))
        for v in r["mood"]:
            ok = ok and type(v) in (int, float)
        for t, p in r["th"]:
            ok = ok and t in THEMES and type(p) is int and p > 0
        for k in r["shape"]:
            letters, lens, sid = r["shape"][k]
            ok = ok and isinstance(k, str) and isinstance(letters, str) and isinstance(lens, list)
            for n in lens:
                ok = ok and type(n) is int
        return bool(ok)
    except Exception:
        return False


def mood_name(m):
    b, e = m
    tone = "bright" if b > 0.3 else "dark" if b < -0.3 else "bittersweet"
    return tone + (" and driving" if e > 0.65 else " and steady" if e > 0.3 else " and slow")


def last_word(text):
    ws = words_in(text)
    return ws[-1] if ws else ""


def scheme(ends, sound):
    """Rhyme letters of some lines: "ABAB". `ends` are their last words, "" = no words
    (shown as "-"). Lines with an exact rhyme, or the same word, share a letter."""
    out, seen = "", []  # seen: [(word, groups)] per letter
    for w in ends:
        if not w:
            out += "-"
            continue
        gs = sound(w)[1]
        for i, (sw, sg) in enumerate(seen):
            if sw == w or any(g in sg for g in gs):
                out += chr(65 + i)
                break
        else:
            seen.append((w, gs))
            out += chr(64 + min(26, len(seen)))
    return out


def signature(song, secs):
    """Changes when anything a study reads changes."""
    import hashlib
    h = hashlib.sha256()
    for k in ("title", "mode", "tempo"):
        h.update(str(song.get(k)).encode())
    for sid in song["order"]:
        sc = secs.get(sid)
        if sc:
            h.update(sc["type"].encode())
            for ln in sc["lines"]:
                h.update((ln["t"] + "|" + " ".join(c for _, c in ln["c"]) + "\n").encode())
    return "".join("%02x" % b for b in h.digest()[:8])


class Study:
    """step() until it returns True; pct says how far it is; then `result` is a dict that
    can be saved as JSON."""
    def __init__(self, song, secs, lex):
        self.song, self.secs, self.lex = song, secs, lex
        self.sig = signature(song, secs)
        count = {}
        for w in words_in(song.get("title", "")):
            count[w] = count.get(w, 0) + 3
        for sid in song["order"]:  # a repeated section counts each time it is sung
            for ln in secs[sid]["lines"] if sid in secs else ():
                for w in words_in(ln["t"]):
                    count[w] = count.get(w, 0) + 1
        self.count = count
        self.words = sorted(count)  # in the bank's own order: neighbours share a read
        self.ids = []
        for sid in song["order"]:
            if sid in secs and sid not in self.ids:
                self.ids.append(sid)
        self.i = 0
        self.points = {}
        self.shapes = {}
        self.result = None
        self.pct = 0

    def step(self, n=4):
        """Do a small piece of the work. True = finished."""
        if self.result:
            return True
        nw = len(self.words)
        total = nw + 2 * len(self.ids) + 1
        if self.i < nw:
            for w in self.words[self.i:self.i + n]:
                self.word(w)
            self.i = min(nw, self.i + n)
        elif self.i < total - 1:
            sid = self.ids[(self.i - nw) // 2]
            self.section(sid, self.secs[sid])
            self.i += 2
        else:
            self.finish()
            self.i = total
        self.pct = 100 * self.i // total
        return self.result is not None

    def word(self, w):
        _n, _g, th, known = self.lex.sound(w)
        if not known:
            return
        # a word sung ten times is a hook, not ten times the meaning
        c = self.count[w]
        c = c if c < 3 else 3 + (c - 3) / 4
        for t, s in th:
            self.points[t] = self.points.get(t, 0) + c * s * s / 2

    def section(self, sid, sc):
        """Remember the fullest section of each type as the pattern for the others."""
        lines = [ln["t"] for ln in sc["lines"]]
        ends = [last_word(t) for t in lines]
        full = sum(1 for e in ends if e)
        old = self.shapes.get(sc["type"])
        if full > 1 and (old is None or full > old[2]):
            self.shapes[sc["type"]] = [scheme(ends, self.lex.sound),
                                       [self.lex.line_syllables(t) for t in lines], full, sid]

    def finish(self):
        chords = [c for sid in self.song["order"] if sid in self.secs
                  for ln in self.secs[sid]["lines"] for _, c in ln["c"]]
        m = mood(self.song, chords)
        # chords and words together: a dark progression lifts loss over joy, and so on
        pts = {}
        for t, p in self.points.items():
            if t in THEMES:
                pts[t] = p * (1 + 0.35 * THEMES[t][1] * m[0])
        total = sum(pts.values())
        top = []
        if total >= ENOUGH:
            best = max(pts.values())
            top = sorted(((p, t) for t, p in pts.items() if p >= best * 0.4), reverse=True)[:4]
        self.result = {"v": VERSION, "sig": self.sig,
                       "th": [[t, int(100 * p / total)] for p, t in top],
                       "mood": [round(m[0], 2), round(m[1], 2)],
                       "shape": {k: [v[0], v[1], v[3]] for k, v in self.shapes.items()}}


# ------------------------------------------------------------------ one line
def pattern(sec, study):
    """(rhyme letters, syllables per line, is it a sister) for this section: those of the
    fullest section of the same type, which may be this very section."""
    got = (study or {}).get("shape", {}).get(sec["type"])
    return (got[0], got[1], got[2] != sec.get("id")) if got else ("", [], False)


def partner(sec, i, study, lex):
    """The line that line i should rhyme with, or None. A sister section's pattern
    decides. Without one it is the nearest line above that has no rhyme yet."""
    ends = [last_word(ln["t"]) for ln in sec["lines"][:i]]
    letters, _, sister = pattern(sec, study)
    if sister and i < len(letters) and letters[i] != "-":
        for j in range(i - 1, -1, -1):
            if letters[j] == letters[i] and ends[j]:
                return j
    own = scheme(ends, lex.sound)
    first = None
    for j in range(i - 1, -1, -1):
        if ends[j]:
            if own.count(own[j]) == 1:
                return j
            first = j if first is None else first
    return first


def room(sec, i, j, study, lex):
    """(syllables line i should have, or 0 if nothing says so; how many it has now).
    The same line of a sister section says so, else the line it rhymes with."""
    now = lex.line_syllables(sec["lines"][i]["t"])
    _, lens, sister = pattern(sec, study)
    want = lens[i] if sister and i < len(lens) else 0
    if not want and j is not None:
        want = lex.line_syllables(sec["lines"][j]["t"])
    return want, now


def suggest(word, lex, study=None, left=0, used=(), most=60):
    """Rhymes for `word`, best for this song first: [(word, syllables, theme letter or "",
    how)]. left = syllables still free in the line (0 = not known), used = words that
    already end a line."""
    share = {}
    th = (study or {}).get("th") or ()
    for t, p in th:
        share[t] = p / th[0][1]  # the strongest theme = 1
    scored = []
    for k, (w, n, themes, how) in enumerate(lex.rhymes(word)):
        s = 40 - 34 * k / (k + 40)      # common words come first in the banks
        s -= (0, 14, 22)[how]
        best = ""
        for t in themes:
            if t in share and (not best or share[t] > share[best]):
                best = t
        if best:
            s += 10 + 12 * share[best]
        if left:
            s += 30 if n == left else 0 if n < left else -30
        if w in used:
            s -= 30
        scored.append((-s, k, w, n, best, how))
    scored.sort()
    return [x[2:] for x in scored[:most]]


def ends_used(secs):
    out = set()
    for sc in secs.values():
        for ln in sc["lines"]:
            w = last_word(ln["t"])
            if w:
                out.add(w)
    return out


def put(line, a, b, word):
    """Replace line["t"][a:b] with a word. Chords behind it keep their place in the words."""
    t = line["t"]
    if t[a:a + 1].isupper():
        word = word[:1].upper() + word[1:]
    line["t"] = t[:a] + word + t[b:]
    d = len(word) - (b - a)
    for c in line["c"]:
        if c[0] >= b:
            c[0] += d
        elif c[0] > a + len(word):
            c[0] = a + len(word)


def end_with(line, word, replace):
    """Put a rhyme at the end of a line: added, or in place of its last word."""
    sp = spans(line["t"])
    if replace and sp:
        put(line, sp[-1][0], sp[-1][1], word)
        return
    t = line["t"].rstrip()
    line["t"] = t + (" " if t else "") + (word if t else word[:1].upper() + word[1:])


def word_at(text, col):
    """(start, end) of the word at the cursor, or the nearest one before it, or None."""
    best = None
    for a, b in spans(text):
        if a <= col or best is None:
            best = (a, b)
    return best
