#!/usr/bin/env python3
"""Build the rhyme and thesaurus banks: apps/spad/bank/*.txt (they are kept in git).

    python3 tools/make_words.py      download the sources, then build (half a minute)

Needs numpy. Sources (about 180 MB, kept in ~/.cache/songpad-words, never copied to the card):
  CMU Pronouncing Dictionary  how words sound                 BSD-style licence
  Open English WordNet 2025   synonyms, opposites             CC BY 4.0
  Moby Thesaurus (G. Ward)    related words                   public domain
  GloVe 6B, 100 numbers       which words are used alike       PDDL (public domain)
  FrequencyWords 2018         how common a word is in speech  CC BY-SA 4.0
apps/spad/bank/SOURCES.txt carries the credits those licences ask for.

Four banks, all plain text, one record per line, sorted by key (see apps/spad/words.py
for the reader and the file layout):
  sounds  word -> its rhyme group(s), each with a syllable count in front; after a tab,
          its themes with a strength from 1 to 3 ("L3N1")
          "-ight" -> the usual group of that spelling, for words not in the dictionary
  rhymes  rhyme group -> near group, then the words, most common first, by syllables;
          capital letters after a word are its themes ("nightN")
  near    near group -> words whose endings sound alike without being the same
  syns    word -> n/v/a/r: synonyms per word class, ~: related words, !: opposites
"""
import gzip
import hashlib
import math
import os
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "apps", "spad", "bank")
CACHE = os.path.expanduser("~/.cache/songpad-words")
RAW = "https://raw.githubusercontent.com/"
SOURCES = {
    "cmudict.dict": RAW + "cmusphinx/cmudict/master/cmudict.dict",
    "moby.txt": RAW + "words/moby/master/words.txt",
    "freq.txt": RAW + "hermitdave/FrequencyWords/master/content/2018/en/en_full.txt",
    "glove.txt.gz": "https://github.com/piskvorky/gensim-data/releases/download/"
                    "glove-wiki-gigaword-100/glove-wiki-gigaword-100.gz",
    "wordnet.xml.gz": "https://github.com/globalwordnet/english-wordnet/releases/download/"
                      "2025-edition/english-wordnet-2025.xml.gz",
}
# What the banks were built from. A download that differs is refused: three of the links
# follow a branch, so what is behind them can change.
SHA256 = {
    "cmudict.dict": "81917843c7f44ce2b094ac63873c2c7a4cf802040792c455ba3ca406891c3d22",
    "moby.txt": "63fcdcec2efe34414825945c7837f4381c7df7344ae34fdf1e8368eda19d59f3",
    "freq.txt": "7fea67ab954e2c01df6c608c9826e594cf36f8823b3243554f88245fb75dc506",
    "glove.txt.gz": "4934d4708bf3d65f28fc984dbbfa18af9cbd2505d166a7258a1a957808559b43",
    "wordnet.xml.gz": "9ca6d1dcb75f822fdd66617f7d9da48142ace38dd544d6ad5e2feca1674ad3fe",
}
CHUNK = 3000        # bytes of records behind one index entry: what one lookup reads
INDEX = 32          # index lines behind one line of the top index
KNOWN = 12          # a word heard at least this often can be looked up...
COMMON = 150        # ...and from this often it is worth suggesting
MAX_RHYMES = 200    # per group. Not smaller than MAX_NEAR: the reader takes the exact
MAX_NEAR = 160      # rhymes out of the near list, which needs them all to be listed
MAX_SYN, MAX_REL, MAX_OPP = 16, 24, 8

WORD = re.compile(r"^[a-z][a-z']*$")

# Words the thesauri do not list, but that lines end on all the time.
EXTRA = set("""me you he she him her it us we they them my your our their mine yours ours theirs
this these those who whom whose what which where why how when while than then there here
until since because though although unless whether nor or for from with without into onto upon
toward towards beside among against could would should might must shall gonna wanna gotta kinda
outta lemme gimme cannot everybody somebody nobody anybody everyone someone anyone everything
something nothing anything myself yourself himself herself itself ourselves themselves
yeah ooh oh hey whoa la na baby babe ya yo monday tuesday wednesday thursday friday saturday
sunday january february april june july august september october november december christmas
halfway hallelujah amen lord heaven jesus don't won't can't ain't i'm i'll you'll we'll
they'll you're we're they're""".split())
# Words WordNet marks as crude that are everyday words first.
CLEAN = set("""behind jack screw blame blamed dump rotten lousy crashing blasted buns flaming
blooming damn damned bloody darn darned goof cuckoo filth firecracker stinking illegitimate
mongrel shucks catty posterior goofball disgusting foul butcher spicy guinea colored
hillbilly redneck taco shrimp runt ragtag peewee greaser ligature""".split())
# Slurs that WordNet lists only in a harmless sense, or not at all.
NEVER = set("""gook negro negroes tranny retard retards retarded homo homos lesbo sambo towelhead raghead
paki polack beaner yid chinaman pikey golliwog jigaboo heeb gyp gypped spaz nigga niggas niggaz
japs wetbacks pickaninny rape raped raping rapist""".split())
# Never offered on their own: they carry no stress, so nobody rhymes on them.
WEAK = set("a an the of and to was were as at but is are am be been has had having".split())

# ---- themes: letter -> (name, seed words). The app's side is in apps/spad/muse.py.
THEMES = {
    "L": ("love", "love lover darling sweetheart kiss embrace tender beloved adore romance passion affection caress cherish valentine"),
    "B": ("heartbreak", "heartbreak heartache goodbye betrayed jealous cheating tears regret apologize divorce heartbroken crying unfaithful lonely"),
    "G": ("loss", "grief funeral grave mourning death died buried sorrow coffin mourn widow farewell cemetery ashes"),
    "J": ("joy", "joy happy laughter smile laughing cheerful delight celebrate fun glad giggle merry bliss"),
    "D": ("dancing", "dance dancing party disco groove rhythm dancer music beat club band swing song"),
    "H": ("hope", "hope dream believe faith courage promise brighter inspire strength overcome tomorrow rise wish"),
    "S": ("spirit", "god prayer heaven angel soul holy lord blessed salvation praise church sin mercy jesus"),
    "R": ("the road", "road highway train travel journey miles ride driving wander truck wheels railroad drifter bus station"),
    "O": ("home", "home family mother father porch kitchen childhood house daddy mama brother sister hometown children"),
    "N": ("night", "night midnight moon stars darkness moonlight shadows dusk dark sleep twilight evening"),
    "W": ("water", "river ocean sea waves rain storm shore sail tide harbor flood boat drown lake"),
    "E": ("nature", "mountain tree forest flower meadow wind sky birds valley garden leaves sunshine summer grass"),
    "K": ("work", "work job factory boss labor wages sweat tired money poor coal hammer paycheck miner bills"),
    "F": ("fight", "fight war soldier battle gun blood enemy weapon army kill bullet sword violence rage"),
    "T": ("time", "memories remember yesterday years ago old forever forgotten past young nostalgia days once youth"),
    "C": ("drinking", "whiskey drunk wine beer bottle drinking bar smoke liquor cigarette bourbon booze saloon glass"),
}


# ------------------------------------------------------------------ sources
def fetch():
    os.makedirs(CACHE, exist_ok=True)
    for name, url in SOURCES.items():
        path = os.path.join(CACHE, name)
        if not os.path.exists(path):
            print("downloading", name)
            urllib.request.urlretrieve(url, path + ".part")
            os.replace(path + ".part", path)
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for part in iter(lambda: f.read(1 << 20), b""):
                h.update(part)
        if h.hexdigest() != SHA256[name]:
            sys.exit("%s is not the file the banks were made from. Look at what changed in %s,\n"
                     "then update SHA256 here, or delete it from %s." % (name, url, CACHE))


def source(name):
    path = os.path.join(CACHE, name)
    if name.endswith(".gz"):
        return gzip.open(path, "rb")
    return open(path, encoding="utf-8")


def load_freq():
    out = {}
    with source("freq.txt") as f:
        for ln in f:
            w, n = ln.rsplit(" ", 1)
            if int(n) < KNOWN:
                break  # sorted, most common first
            out[w] = int(n)
    return out


def add_joined(freq, words):
    """The subtitles split "don't" into "don" and "'t". Give the whole word the smaller
    count of its two parts."""
    for w in words:
        if "'" in w[1:-1] and w not in freq:
            i = w.rindex("'")
            n = min(freq.get(w[:i], 0), freq.get(w[i:], 0))
            if n >= KNOWN:
                freq[w] = n


class Vectors:
    """GloVe: words used in the same company get similar vectors."""
    def __init__(self, words):
        self.at, rows = {}, []
        with source("glove.txt.gz") as f:
            next(f)
            for ln in f:
                w, nums = ln.decode().split(" ", 1)
                if w in words:
                    self.at[w] = len(rows)
                    rows.append(np.array(nums.split(), dtype=np.float32))
        v = np.array(rows)
        v -= v.mean(axis=0)  # what all words share says nothing about any of them,
        _, top = np.linalg.eigh(v.T @ v)  # nor do the three main directions, which
        for d in top.T[-3:]:              # mostly tell common words from rare ones
            v -= np.outer(v @ d, d)
        self.v = v / np.linalg.norm(v, axis=1, keepdims=True)

    def like(self, a, b):
        if a in self.at and b in self.at:
            return float(self.v[self.at[a]] @ self.v[self.at[b]])
        return 0.0


def theme_words(vec, freq):
    """word -> [(theme letter, strength 1-3)], strongest first."""
    letters = list(THEMES)
    sim = []
    for t in letters:  # close to a few of the seed words is enough
        near = vec.v @ vec.v[[vec.at[s] for s in THEMES[t][1].split()]].T
        sim.append(np.sort(near, axis=1)[:, -4:].mean(axis=1))
    sim = np.array(sim).T
    sim -= sim.mean(axis=1, keepdims=True) * 0.5  # a word close to every theme has none
    rank = {w: k for k, w in enumerate(freq)}
    known = np.array([i for w, i in vec.at.items() if freq[w] >= COMMON])
    z = (sim - sim[known].mean(axis=0)) / sim[known].std(axis=0)
    seeds = {(s, t) for t in letters for s in THEMES[t][1].split()}
    out = {}
    for w, i in vec.at.items():
        if (w in EXTRA or rank[w] < 250) and not any((w, t) in seeds for t in letters):
            continue
        got = []
        best = max(z[i])
        for k, t in enumerate(letters):
            s = 3 if (w, t) in seeds else 0 if z[i][k] < best - 0.9 else \
                3 if z[i][k] > 3.6 else 2 if z[i][k] > 2.9 else 1 if z[i][k] > 2.3 else 0
            if (w, t) not in seeds and rank[w] < 1500:
                s -= 1  # everyday words turn up in songs about anything
            if s > 0:
                got.append((-s, -z[i][k], t))
        if got:
            out[w] = [(t, -s) for s, _, t in sorted(got)[:2]]
    return out


def load_sounds():
    """word -> list of pronunciations (lists of phonemes with stress digits)."""
    out = defaultdict(list)
    with source("cmudict.dict") as f:
        for ln in f:
            w, ph = ln.split("#")[0].split(None, 1)
            w = re.sub(r"\(\d+\)$", "", w)
            if WORD.match(w.lstrip("'")):
                out[w].append(ph.split())
    return out


def load_moby():
    out = defaultdict(set)
    with source("moby.txt") as f:
        for ln in f:
            ws = [w for w in ln.strip().split(",") if WORD.match(w)]
            head = ln.split(",", 1)[0]
            if ws and WORD.match(head):
                out[head].update(w for w in ws if w != head)
    return out


class WordNet:
    def __init__(self):
        self.senses = defaultdict(list)   # (word, class) -> synset ids, most usual first
        self.members = defaultdict(list)  # synset id -> words
        self.links = defaultdict(list)    # synset id -> [(relation, synset id)]
        self.anti = defaultdict(list)     # (word, synset id) -> opposite words
        self.irregular = {}               # "went" -> "go"
        self.rude = set()                 # words marked as slurs in their main sense
        sense_word, opp, text = {}, [], {}
        with source("wordnet.xml.gz") as f:
            for _, e in ET.iterparse(f):
                if e.tag == "LexicalEntry":
                    lem = e.find("Lemma")
                    w, pos = lem.get("writtenForm"), lem.get("partOfSpeech")
                    pos = "a" if pos == "s" else pos
                    for fm in e.findall("Form"):
                        self.irregular.setdefault(fm.get("writtenForm"), w)
                    for s in e.findall("Sense"):
                        syn = s.get("synset")
                        sense_word[s.get("id")] = w
                        self.senses[(w, pos)].append(syn)
                        self.members[syn].append(w)
                        for r in s.findall("SenseRelation"):
                            if r.get("relType") == "antonym":
                                opp.append((w, syn, r.get("target")))
                    e.clear()
                elif e.tag == "Synset":
                    text[e.get("id")] = e.findtext("Definition") or ""
                    for r in e.findall("SynsetRelation"):
                        self.links[e.get("id")].append((r.get("relType"), r.get("target")))
                    e.clear()
        for w, syn, t in opp:
            if t in sense_word:
                self.anti[(w, syn)].append(sense_word[t])
        crude = set(x for t in ("ethnic slur", "dirty word") for x in self.senses[(t, "n")])
        group = (r"(Black|African|African-American|Jewish|Jew|Irish|Italian|Mexican|Hispanic|Chinese|"
                 r"Japanese|Asian|Vietnamese|Korean|Polish|Arab|Indian|white|homosexual|gay)")
        hurt = re.compile(r"\boffensive (term|name|word)|\bslur\b|\binsulting|disparaging|derogatory|"
                          r"of %s (person|people|descent)|%s (person|people|man|woman|men)|"
                          r"(person|someone) of %s" % (group, group, group))
        for syn in list(self.members):
            tags = [t for r, t in self.links.get(syn, ()) if r == "exemplifies"]
            bad = re.search("offensive (term|name|word)|slur|disparaging|derogatory", text[syn])
            if bad or any(t in crude for t in tags) or tags and hurt.search(text[syn]):
                for w in self.members[syn]:
                    if any(self.senses.get((w, p), [None])[0] == syn for p in "nvar"):
                        self.rude.add(w.lower())
        self.rude -= CLEAN
        self.crude = self.rude | set("bang hump".split())  # a sense shared with these is one too


# ------------------------------------------------------------------ rhymes
VOWELS = "AA AE AH AO AW AY EH ER EY IH IY OW OY UH UW".split()
CONS = "B CH D DH F G HH JH K L M N NG P R S SH T TH V W Y Z ZH".split()
# one letter per sound: vowels lower case, consonants upper case, so that keys stay short
CODE = dict(zip(VOWELS, "abcdefghijklmno"))
CODE.update(zip(CONS, "ABCDEFGHIJKLMNOPQRSTUVWX"))
# sounds that pass for each other in a near rhyme
ALIKE = {}
for _group in ("P T K B D G", "F TH S SH V DH Z ZH", "CH JH", "M N NG"):
    for _c in _group.split():
        ALIKE[_c] = CODE[_group.split()[0]]


def syllables(ph):
    return sum(p[-1].isdigit() for p in ph)


def tail(ph):
    """The part that has to match in a rhyme: from the last stressed vowel on. A second
    stress counts (butterfLY rhymes with sky), as it does when sung."""
    at = [i for i, p in enumerate(ph) if p[-1] in "12"] or \
         [i for i, p in enumerate(ph) if p[-1] == "0"]
    if not at:
        return None
    t = [p.rstrip("012") for p in ph[at[-1]:]]
    if len(t) > 1 and t[0] in ("AY", "AW") and t[1] == "ER":
        t[1] = "R"  # the dictionary writes fire both ways, and it rhymes with higher
    for i, p in enumerate(t):  # and it cannot decide between the vowels of dog and fog
        if p == "AO" and t[i + 1:i + 2] != ["R"]:
            t[i] = "AA"
    return t


def group(t):
    return "".join(CODE[p] for p in t)


def near_group(t):
    """Like group(), but with similar sounds made the same."""
    first = {"AO": "AA"}.get(t[0], t[0])
    rest = t[1:]
    # a last S/Z, and a last T/D after another consonant, hardly count: hearts/dark, mind/time
    if len(rest) > 1 and rest[-1] in ("S", "Z") and rest[-2] in CONS:
        rest = rest[:-1]
    if len(rest) > 1 and rest[-1] in ("T", "D") and rest[-2] in CONS:
        rest = rest[:-1]
    out = CODE[first]
    for p in rest:
        if p in VOWELS:
            out += CODE[p] if p in ("IY", "ER", "OW") else CODE["AH"]
        else:
            out += ALIKE.get(p, CODE[p])
    return out


def by_syllables(words):
    """[(word, syllables)] -> "1:light,night|2:tonight", the order inside kept."""
    d = defaultdict(list)
    for w, n in words:
        d[min(n, 9)].append(w)
    return "|".join("%d:%s" % (n, ",".join(d[n])) for n in sorted(d))


def rhyme_banks(sounds, freq, good, themes):
    """good = words worth suggesting."""
    look, groups, near, near_of = {}, defaultdict(dict), defaultdict(dict), {}
    ends = defaultdict(Counter)
    for w, prons in sounds.items():
        if freq.get(w, 0) < KNOWN:
            continue
        refs = []
        for nth, ph in enumerate(prons):
            t = tail(ph)
            if not t:
                continue
            g, n = group(t), syllables(ph)
            near_of[g] = near_group(t)
            if g not in [r[1] for r in refs]:
                refs.append((n, g))
            if w in good and nth == 0 and w not in WEAK:  # other ways to say it: look-up only
                groups[g].setdefault(w, n)
                near[near_of[g]].setdefault(w, n)
        if refs:
            look[w] = " ".join("%d%s" % (min(n, 9), g) for n, g in refs)
            if w in themes:
                look[w] += "\t" + "".join("%s%d" % x for x in themes[w])
            for k in range(1, 6):
                if len(w) > k:
                    ends[w[-k:]][refs[0][1]] += 1

    def top(d, n):
        ws = sorted(d.items(), key=lambda x: (-freq[x[0]], x[0]))[:n]
        return [(w + "".join(t for t, _ in themes.get(w, ())), k) for w, k in ws]
    rhymes = {g: near_of[g] + "\t" + by_syllables(top(groups.get(g, {}), MAX_RHYMES))
              for g in near_of}
    nears = {k: by_syllables(top(d, MAX_NEAR)) for k, d in near.items()}

    def usual(end):  # the group most words with this spelling belong to
        c = ends.get(end)
        if not c:
            return None
        g, n = c.most_common(1)[0]
        return g if len(end) == 1 or (n >= 4 and n * 2 >= sum(c.values())) else None
    for e in ends:
        g = usual(e)
        shorter = next((usual(e[i:]) for i in range(1, len(e)) if usual(e[i:])), None)
        if g and g != shorter:  # the reader tries the longest ending first
            look["-" + e] = "0" + g
    return look, rhymes, nears


# ------------------------------------------------------------------ thesaurus
def syn_bank(wn, moby, freq, good, vec):
    def known(x):
        """A word to suggest, or a phrase made of nothing but very common words."""
        if x in good:
            return True
        ps = x.split(" ")
        return 1 < len(ps) <= 3 and len(x) <= 22 and all(freq.get(p, 0) > 2000 for p in ps) \
            and x == x.lower() and not any(p in wn.rude or p in NEVER for p in ps + [x])

    size = {w: math.sqrt(len(s)) for w, s in moby.items()}

    def related(w, skip):
        mine = moby.get(w)
        if not mine:
            return []
        scored = []
        for x in mine:
            if x in skip or x not in good:
                continue
            theirs = moby.get(x)
            # Moby's long lists stray far. Words are close when their lists overlap and
            # when they are used alike. A little weight goes to common words.
            s = len(mine & theirs) / (size[w] * size[x]) if theirs else 0.0
            s += vec.like(w, x)
            scored.append((s * (1 + math.log10(freq[x]) / 12), x))
        scored.sort(key=lambda t: (-t[0], t[1]))
        return [x for s, x in scored[:MAX_REL] if s > 0.3]

    bank = {}
    for w in sorted(good):
        parts, seen, opp = [], {w}, []
        senses = {pos: [s for s in wn.senses.get((w, pos), ())[:5]
                        if not any(x in wn.crude for x in wn.members[s])] for pos in "nvar"}
        for pos in sorted("nvar", key=lambda p: -len(wn.senses.get((w, p), ()))):
            mine, wider = [], []  # (what the word mostly is comes first)
            for syn in senses[pos]:
                mine += wn.members[syn]
                opp += wn.anti.get((w, syn), ())
                for rel, t in wn.links[syn]:
                    if rel == "similar":
                        wider += wn.members[t]
                        if pos == "a":  # "chilly" has no opposite, but "cold" next to it has
                            for m in wn.members[t]:
                                opp += wn.anti.get((m, t), ())
            got = []
            for x in mine + wider:
                if x not in seen and known(x):
                    seen.add(x)
                    got.append(x)
            if got:
                parts.append(pos + ":" + ",".join(got[:MAX_SYN]))
        opp = [x for x in dict.fromkeys(opp) if known(x) and x != w][:MAX_OPP]
        rel = related(w, seen | set(opp))
        if rel:
            parts.append("~:" + ",".join(rel))
        if opp:
            parts.append("!:" + ",".join(opp))
        if parts:
            bank[w] = "|".join(parts)
    for form, base in wn.irregular.items():
        if form not in bank and base in bank and WORD.match(form) and freq.get(form, 0) >= KNOWN:
            bank[form] = "=" + base
    return bank


# ------------------------------------------------------------------ files
def write_bank(name, records):
    """Header, top index, index, records. The header is "SPW1 aaaaaa bbbbbb\\n" (19 bytes):
    the sizes of the top index and the index. Both hold lines "first key\\toffset": the
    index has one per chunk of records, the top index one per INDEX lines of the index.
    Offsets count from the start of the part they point into."""
    chunks, cur, size = [], [], 0
    for k in sorted(records, key=lambda s: s.encode()):
        ln = ("%s\t%s\n" % (k, records[k])).encode("ascii")
        if cur and size + len(ln) > CHUNK:
            chunks.append(cur)
            cur, size = [], 0
        cur.append(ln)
        size += len(ln)
    chunks.append(cur)
    top, index, off = b"", b"", 0
    for i, c in enumerate(chunks):
        key = c[0].split(b"\t")[0]
        if i % INDEX == 0:
            top += key + b"\t%d\n" % len(index)
        index += key + b"\t%d\n" % off
        off += sum(map(len, c))
    data = b"SPW1 %06d %06d\n" % (len(top), len(index)) + top + index + b"".join(map(b"".join, chunks))
    with open(os.path.join(OUT, name + ".txt"), "wb") as f:
        f.write(data)
    print("%-7s %6d records %8d bytes, top %4d, index %5d, largest read %5d" % (
        name, len(records), len(data), len(top), len(index), max(sum(map(len, c)) for c in chunks)))


def suggestable(freq, wn, moby):
    """Words fit to offer: real words (not names), common enough, no slurs."""
    base = set(w for (w, _p) in wn.senses if WORD.match(w)) | set(moby)
    for ws in moby.values():
        base |= ws
    base |= set(wn.irregular)
    names = set(w.lower() for (w, _p) in wn.senses if w[:1].isupper()) - base

    def real(w):
        if w in base:
            return True
        for end, puts in (("s", ("",)), ("es", ("",)), ("ies", ("y",)), ("ed", ("", "e")),
                          ("ied", ("y",)), ("ing", ("", "e")), ("er", ("", "e")),
                          ("est", ("", "e")), ("ier", ("y",)), ("iest", ("y",)), ("ly", ("",))):
            if w.endswith(end) and len(w) - len(end) > 1:
                stem = w[:-len(end)]
                if any(stem + p in base for p in puts):
                    return True
                if len(stem) > 3 and stem[-1] == stem[-2] and stem[:-1] in base:
                    return True
        return False
    bad = set(wn.rude) | NEVER
    bad |= set(b + e for b in bad for e in ("s", "es", "ed", "ing", "er", "ers", "y"))
    out = set()
    for w, n in freq.items():
        if n < COMMON or w in bad or w in names or not WORD.match(w) or w.endswith("'"):
            continue
        if len(w) < 2 and w not in ("a", "i"):
            continue
        if w in EXTRA or "'" not in w and real(w):
            out.add(w)
    return out


def build():
    fetch()
    freq, sounds = load_freq(), load_sounds()
    moby, wn = load_moby(), WordNet()
    add_joined(freq, sounds)
    good = suggestable(freq, wn, moby)
    vec = Vectors(set(freq))
    themes = theme_words(vec, freq)
    os.makedirs(OUT, exist_ok=True)
    look, rhymes, near = rhyme_banks(sounds, freq, good, themes)
    write_bank("sounds", look)
    write_bank("rhymes", rhymes)
    write_bank("near", near)
    write_bank("syns", syn_bank(wn, moby, freq, good, vec))
    return freq, sounds, wn, moby, good, themes, vec


if __name__ == "__main__":
    build()
