# Reader for the rhyme and thesaurus banks in spad/bank/ (made by tools/make_words.py).
# A bank is far too big for memory, so a look-up reads three small pieces of it: the top
# index (kept), 32 lines of the index, and the 3 KB of records that hold the word.
from spad import sylls

DIR = "/picoware/apps/spad/bank/"
HEAD = 19  # bytes of "SPW1 aaaaaa bbbbbb\n"


def _span(part, key):
    """In lines "first key\toffset", sorted by key: (offset, next offset or None) of the
    last line whose key is not after `key`. None when `key` is before them all."""
    lo = None
    for ln in part.split(b"\n"):
        i = ln.find(b"\t")
        if i < 0:
            continue
        off = int(ln[i + 1:])
        if ln[:i] > key:
            return None if lo is None else (lo, off)
        lo = off
    return None if lo is None else (lo, None)


class Bank:
    def __init__(self, st, name, root=DIR):
        self.st = st
        self.path = root + name + ".txt"
        h = self._read(0, HEAD)
        if h[:5] != b"SPW1 ":
            raise OSError("no word bank " + name)
        self.nt, self.ni = int(h[5:11]), int(h[12:18])
        self.top = self._read(HEAD, self.nt)
        self.iat = self.idx = None  # the piece of index read last, and where it is from
        self.cat = self.rec = None  # the records read last

    def _read(self, at, n):
        got = self.st.read(self.path, "rb", at, n)
        return got if isinstance(got, bytes) else bytes(got or b"")

    def get(self, word):
        """The record of a word as text, or None."""
        try:
            key = word.encode()
        except Exception:
            return None
        s = _span(self.top, key)
        if not s:
            return None
        if s[0] != self.iat:
            self.idx = self.rec = None  # free the old pieces first
            self.idx = self._read(HEAD + self.nt + s[0], (s[1] or self.ni) - s[0])
            self.iat, self.cat = s[0], None
            # the next piece starts where this one's last chunk ends
            self.end = None
            if s[1] is not None:
                nx = self._read(HEAD + self.nt + s[1], 64)
                self.end = int(nx[nx.find(b"\t") + 1:nx.find(b"\n")])
        c = _span(self.idx, key)
        if not c:
            return None
        if c[0] != self.cat:
            self.rec = None
            end = c[1] if c[1] is not None else self.end
            # (3000 is the most a chunk holds: tools/make_words.py CHUNK)
            self.rec = self._read(HEAD + self.nt + self.ni + c[0], end - c[0] if end else 3000)
            self.cat = c[0]
        r = self.rec
        k = key + b"\t"
        i = 0 if r[:len(k)] == k else r.find(b"\n" + k) + 1
        if i == 0 and r[:len(k)] != k:
            return None
        j = r.find(b"\n", i)
        return r[i + len(k):j if j >= 0 else len(r)].decode()


def clean(w):
    """A word as the banks spell it: lower case, letters and apostrophes only."""
    w = w.lower().replace("\u2019", "'")
    w = "".join(c for c in w if "a" <= c <= "z" or c == "'")
    while w[:1] == "'" and w[:2] != "'":
        w = w[1:]
    return w


def spans(text):
    """[(start, end)] of the words in a line. A hyphen or a space ends a word."""
    out = []
    a = None
    for i, c in enumerate(text + " "):
        ok = c.isalpha() or c == "'" or c == "\u2019"
        if ok and a is None:
            a = i
        elif not ok and a is not None:
            if clean(text[a:i]).strip("'"):
                out.append((a, i))
            a = None
    return out


def words_in(text):
    return [clean(text[a:b]) for a, b in spans(text)]


def unpack(rec):
    """"1:nightN,light|2:tonight" -> [(word, syllables, theme letters)]."""
    out = []
    for part in rec.split("|"):
        if ":" not in part:
            continue
        n, ws = part.split(":")
        for w in ws.split(","):
            j = len(w)
            while j and "A" <= w[j - 1] <= "Z":
                j -= 1
            out.append((w[:j], int(n), w[j:]))
    return out


class Lexicon:
    """The four banks, each opened when it is first needed."""
    def __init__(self, st, root=DIR):
        self.st = st
        self.root = root
        self.banks = {}
        self.seen = {}  # word -> sound(), for the few words asked about again and again

    def bank(self, name):
        b = self.banks.get(name)
        if b is None:
            b = self.banks[name] = Bank(self.st, name, self.root)
        return b

    def sound(self, word):
        """(syllables, [rhyme groups], [(theme, strength)], known). A word that is not in
        the dictionary gets the rhyme its spelling suggests and a counted guess."""
        got = self.seen.get(word)
        if got:
            return got
        b = self.bank("sounds")
        w = word
        rec = b.get(w)
        if rec is None and w[-3:] == "in'":  # lovin'
            w = w[:-1] + "g"
            rec = b.get(w)
        if rec is None and "'" in w:
            w = w[:w.rfind("'")] + (w[w.rfind("'") + 1:] if w[-2:] == "'s" else "")
            rec = b.get(w) if w else None
        known = rec is not None
        if not known:
            for k in range(min(5, len(w)), 0, -1):
                rec = b.get("-" + w[-k:])
                if rec:
                    break
        parts = (rec or "").split("\t")
        refs = parts[0].split()
        n = int(refs[0][0]) if refs else 0
        th = parts[1] if len(parts) > 1 else ""
        got = (n or sylls.word_syllables(word), [r[1:] for r in refs],
               [(th[i], int(th[i + 1])) for i in range(0, len(th), 2)], known)
        if len(self.seen) > 60:
            self.seen = {}
        self.seen[word] = got
        return got

    def line_syllables(self, text):
        return sum(self.sound(w)[0] for w in words_in(text))

    def rhymes(self, word):
        """[(word, syllables, themes, how)], how: 0 exact, 1 near, 2 only the last sound."""
        out, have = [], set([word])

        def add(rec, how):
            for w, n, th in unpack(rec or ""):
                if w not in have:
                    have.add(w)
                    out.append((w, n, th, how))
        rb = self.bank("rhymes")
        groups = self.sound(word)[1]
        nears = []
        for g in groups:
            rec = rb.get(g)
            if rec:
                k, ws = rec.split("\t")
                add(ws, 0)
                if k not in nears:
                    nears.append(k)
        for k in nears:
            add(self.bank("near").get(k), 1)
        # memory, family, easy: few full rhymes, but a last long E or O is one you can sing
        for g in groups:
            if len(out) < 40 and g[-1:] in ("k", "l") and len(g) > 1:
                rec = rb.get(g[-1])
                add(rec.split("\t")[1] if rec else "", 2)
        return out

    def similar(self, word):
        """[(word, kind)], kind: n v a r (word class), ~ related, ! opposite."""
        b = self.bank("syns")
        rec = None
        for w in self.stems(word):
            rec = b.get(w)
            if rec and rec[0] == "=":
                rec = b.get(rec[1:])
            if rec:
                break
        out = []
        for part in (rec or "").split("|"):
            if ":" in part:
                kind, ws = part.split(":")
                out += [(w, kind) for w in ws.split(",")]
        return out

    def stems(self, w):
        """The word itself, then what it may be a form of."""
        out = [w]
        if "'" in w:
            out.append(w[:w.rfind("'")] + ("g" if w[-3:] == "in'" else ""))
            w = out[-1]
        for end, puts in (("ies", ("y",)), ("ied", ("y",)), ("es", ("", "e")), ("s", ("",)),
                          ("ed", ("", "e")), ("ing", ("", "e")), ("ly", ("",))):
            if w[-len(end):] == end and len(w) - len(end) > 1:
                st = w[:-len(end)]
                out += [st + p for p in puts]
                if st[-1] == st[-2]:
                    out.append(st[:-1])
        return out
