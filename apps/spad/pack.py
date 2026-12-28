# A song pack: songs in one file, to give to a co-writer or to keep somewhere else.
# docs/song-pack.md describes the file, so that any program can read and write it.
#
# What comes out of a pack is never trusted: the file has to be whole (and, when it is
# encrypted, made with the right key) before a line of it is looked at, every field is
# checked and cut to size, and a song is always added as a new one, under names that
# are made here. Pure logic, tested on a computer.
import hashlib
from spad import seal, squeeze, tabs
from spad.fmt import SECTION_TYPES
from spad.store import _js, ok_id, FULL, Store
from spad.ui import KEYS, SIGS

MAGIC = b"SPK1"
HEAD = 21             # the magic, a byte of flags and 16 bytes of salt
TAG = 32
MOST = 4 << 20        # the largest pack, and the most that one may unpack to
LINE = 1 << 16        # the longest line in it
WAV_KEYS = "pqmbrnhsxk"  # the track settings that travel (not the louder copy)
CELLS = "-xoXOgfd@#"     # what a step of a drum tab can hold
FRETS = "0123456789hp/\\br~x"


class BadPack(Exception):
    pass


class NeedKey(BadPack):
    pass


# ---- writing -----------------------------------------------------------------------
class Writer:
    """out(bytes) takes the file's next bytes. With a song key the pack is encrypted."""

    def __init__(self, out, key=None, salt=None):
        self.out, self.ctr, self.size = out, None, 0
        if key:
            salt = salt or seal.rand(16)
            ek, mk = seal.pack_keys(key, salt)
            self.ctr, self.sum = seal.Ctr(ek), seal.Mac(mk)
        else:
            salt, self.sum = bytes(16), hashlib.sha256()
        self.put(MAGIC + bytes([1 if key else 0]) + salt, True)
        self.z = squeeze.Squeezer(self.put)

    def put(self, data, plain=False):
        if self.ctr and not plain:
            data = bytearray(data)
            self.ctr.run(data)
        self.sum.update(data)
        self.size += len(data)
        if self.out(bytes(data)) is False:
            raise OSError("the card stopped writing")

    def line(self, obj):
        self.z.add((_js().dumps(obj) + "\n").encode())

    def end(self):
        self.z.end()
        self.size += TAG
        if self.out(self.sum.digest()) is False:
            raise OSError("the card stopped writing")


def give(store, sids, w, kind="songs", made=""):
    """Writes the songs `sids` into the Writer `w`. A generator: percent done."""
    w.line({"songpad": 1, "kind": kind, "made": made, "songs": len(sids)})
    for n, sid in enumerate(sids):
        s = store.load_song(sid)
        if not s:
            continue
        o = {}
        for k in ("title", "key", "mode", "tempo", "time", "capo", "tags", "order", "tabs"):
            if k in s:
                o[k] = s[k]
        wv = s.get("wav")
        if wv:
            o["wav"] = {k: wv[k] for k in wv if k in WAV_KEYS}
        w.line({"song": o})
        seen = []
        for cid in s["order"]:
            if cid not in seen:
                seen.append(cid)
                sec = store.load_section(sid, cid)
                if sec:
                    w.line({"section": sec})
                yield 100 * n // len(sids)
        for tid in s["tabs"]:
            t = store.load_tab(sid, tid)
            if t:
                w.line({"tab": t})
            yield 100 * n // len(sids)
        if wv:  # the beats and bars that were heard in its track, for other programs
            got = store.load_track(sid)
            if got and isinstance(got[0], dict):
                w.line({"grid": got[0]})
        yield 100 * (n + 1) // len(sids)
    w.end()


# ---- reading -----------------------------------------------------------------------
class Reader:
    """read(at, n) gives bytes of the file, `size` is its length. First check(), then
    lines(): both are generators, so that a long pack can be stopped. .pct = how far."""

    def __init__(self, read, size, key=None):
        if size > MOST:
            raise BadPack("This pack is too large")
        h = bytes(read(0, HEAD)) if size >= HEAD + TAG else b""
        if h[:4] != MAGIC:
            raise BadPack("This is not a song pack")
        if h[4] > 1:
            raise BadPack("This pack is from a newer SongPad")
        self.read, self.size, self.pct = read, size, 0
        self.enc, self.salt, self.key = h[4] == 1, h[5:], key

    def check(self):
        """Is the file whole and, if encrypted, made with this key? BadPack if not."""
        if self.enc:
            if not self.key:
                raise NeedKey("This pack needs its song key")
            s = seal.Mac(seal.pack_keys(self.key, self.salt)[1])
        else:
            s = hashlib.sha256()
        at, end = 0, self.size - TAG
        while at < end:
            b = self.read(at, min(2048, end - at))
            if not b:
                raise BadPack("The file cannot be read")
            s.update(b)
            at += len(b)
            self.pct = 50 * at // end
            yield
        if not seal.same(s.digest(), bytes(self.read(end, TAG))):
            raise BadPack("Wrong song key, or the file is damaged" if self.enc
                          else "This pack is damaged")

    def lines(self):
        """What is in a pack that passed check(): its lines, each a dict."""
        ctr = seal.Ctr(seal.pack_keys(self.key, self.salt)[0]) if self.enc else None
        pos, end = [HEAD], self.size - TAG

        def src():
            b = bytearray(self.read(pos[0], min(2048, end - pos[0]))) if pos[0] < end else b""
            pos[0] += len(b)
            self.pct = 50 + 50 * (pos[0] - HEAD) // max(1, end - HEAD)
            if ctr and b:
                ctr.run(b)
            return bytes(b)
        rest = b""
        try:
            for piece in squeeze.unsqueeze(src, MOST):
                rest += piece
                i = rest.find(b"\n")
                while i >= 0:
                    o = _js().loads(rest[:i].decode()) if i else None
                    rest = rest[i + 1:]
                    if isinstance(o, dict):
                        yield o
                    i = rest.find(b"\n")
                if len(rest) > LINE:
                    raise ValueError("a line is too long")
        except MemoryError:
            raise
        except Exception as e:
            raise BadPack("This pack cannot be read (%s)" % type(e).__name__)


# ---- what a pack may hold ------------------------------------------------------------
def text(v, most, default=""):
    """A string without control characters, no longer than `most`."""
    if not isinstance(v, str):
        return default
    return "".join(c for c in v if c >= " " and c != "\x7f")[:most] or default


def whole(v, lo, hi, default):
    return v if type(v) is int and lo <= v <= hi else default


def ids(v, most):
    out = []
    for x in v if isinstance(v, list) else ():
        if ok_id(x) and len(out) < most:
            out.append(x)
    return out


def clean_song(o):
    if not isinstance(o, dict):
        return None
    s = {"title": text(o.get("title"), 40, "Untitled"),
         "key": o.get("key") if o.get("key") in KEYS else "C",
         "mode": "minor" if o.get("mode") == "minor" else "major",
         "tempo": whole(o.get("tempo"), 30, 260, 100),
         "time": o.get("time") if o.get("time") in SIGS else "4/4",
         "capo": whole(o.get("capo"), 0, 12, 0),
         "tags": [text(t, 20) for t in o.get("tags", []) if isinstance(t, str)][:12]
         if isinstance(o.get("tags"), list) else [],
         "order": ids(o.get("order"), 200), "tabs": ids(o.get("tabs"), FULL)}
    wv = o.get("wav")
    if isinstance(wv, dict):
        wv = {k: wv[k] for k in wv if k in WAV_KEYS}
        if Store._wav_ok(wv):
            s["wav"] = wv
    return s


def clean_section(o):
    if not isinstance(o, dict) or not ok_id(o.get("id")) or not isinstance(o.get("lines"), list):
        return None
    lines = []
    for ln in o["lines"][:200]:
        if not isinstance(ln, dict):
            continue
        t, cs = text(ln.get("t"), 200), []
        for c in ln.get("c") if isinstance(ln.get("c"), list) else ():
            if (isinstance(c, list) and len(c) == 2 and type(c[0]) is int and 0 <= c[0] <= 200
                    and isinstance(c[1], str) and len(c[1]) <= 12 and text(c[1], 12)
                    and len(cs) < 40):
                cs.append([c[0], text(c[1], 12)])
        cs.sort()
        lines.append({"t": t, "c": cs})
    typ = o.get("type") if o.get("type") in SECTION_TYPES else "verse"
    return {"id": o["id"], "type": typ, "lines": lines or [{"t": "", "c": []}],
            "label": text(o.get("label"), 40, typ[:1].upper() + typ[1:])}


def clean_tab(o):
    if not isinstance(o, dict) or not ok_id(o.get("id")) or not isinstance(o.get("bars"), list):
        return None
    inst, steps = o.get("inst"), whole(o.get("steps"), 1, 32, 0)
    if not steps or inst not in ("guitar", "bass", "drums"):
        return None
    t = {"id": o["id"], "inst": inst, "steps": steps, "bars": [],
         "name": text(o.get("name"), 30, inst[:1].upper() + inst[1:])}
    if inst == "drums":
        rows = []
        for r in o.get("rows") if isinstance(o.get("rows"), list) else ():
            if r in tabs.DRUM_ROWS and r not in rows:
                rows.append(r)
        if not rows:
            return None
        t["rows"] = rows
    else:
        tun = tabs.BASS if inst == "bass" else tabs.GUITAR
        t["strings"], t["tuning"] = len(tun), list(tun)
    for b in o["bars"][:100]:
        if not isinstance(b, dict):
            return None
        if inst == "drums":
            bar = {}
            for r in t["rows"]:
                v = b.get(r)
                ok = isinstance(v, str) and len(v) == steps
                for c in v if ok else ():
                    ok = ok and c in CELLS
                bar[r] = v if ok else "-" * steps
        else:
            notes = []
            for x in b.get("n") if isinstance(b.get("n"), list) else ():
                ok = (isinstance(x, list) and len(x) == 3 and type(x[0]) is int and type(x[1]) is int
                      and 0 <= x[0] < steps and 0 <= x[1] < t["strings"]
                      and isinstance(x[2], str) and 0 < len(x[2]) <= 8 and len(notes) < 200)
                for c in x[2] if ok else ():
                    ok = ok and c in FRETS
                if ok and max(tabs.frets(x[2]) or [0]) <= 36:
                    notes.append([x[0], x[1], x[2]])
            notes.sort()
            bar = {"n": notes}
        t["bars"].append(bar)
    return t


# ---- taking songs in -----------------------------------------------------------------
class Taker:
    """add() takes the lines of a pack one by one, end() the last song. Each song is
    added to the card as a new one once all of it has been read and checked.
    .made: the (id, title) of the songs that were added."""

    def __init__(self, store):
        self.store, self.made, self.cur, self.kind = store, [], None, None

    def add(self, o):
        if self.kind is None:
            if o.get("songpad") != 1:
                raise BadPack("This pack is from a newer SongPad")
            self.kind = o.get("kind") or "songs"
        elif "song" in o:
            self.end()
            s = clean_song(o["song"])
            self.cur = (s, {}, {}) if s else None
        elif self.cur:
            for kind, clean, into in (("section", clean_section, self.cur[1]),
                                      ("tab", clean_tab, self.cur[2])):
                if kind in o and len(into) < FULL:
                    got = clean(o[kind])
                    if got:
                        into[got["id"]] = got

    def end(self):
        if not self.cur:
            return
        (s, secs, tbs), self.cur = self.cur, None
        st = self.store
        new = st.new_song(s["title"], s["key"], s["mode"])
        try:
            for k in ("tempo", "time", "capo", "tags"):
                new[k] = s[k]
            names = {}  # the ids in the pack say which is which, never where it goes
            for cid in s["order"]:
                if cid in secs and cid not in names:
                    fresh = st._new_id(new["id"], "sections", "c")
                    if not fresh:
                        break
                    secs[cid]["id"] = names[cid] = fresh
                    if not st.save_section(new["id"], secs[cid]):
                        raise OSError("the card stopped writing")
            new["order"] = [names[c] for c in s["order"] if c in names]
            for tid in s["tabs"]:
                fresh = st._new_id(new["id"], "tabs", "t") if tid in tbs else None
                if fresh:
                    tbs[tid]["id"] = fresh
                    if not st.save_tab(new["id"], tbs.pop(tid)):
                        raise OSError("the card stopped writing")
                    new["tabs"].append(fresh)
            if "wav" in s:
                new["wav"] = s["wav"]
            if not st.save_song(new) or new["id"] not in [e["id"] for e in st.index()]:
                raise OSError("the card stopped writing")
        except Exception:
            st.delete_song(new["id"])  # half a song is no song
            raise
        self.made.append((new["id"], new["title"]))
