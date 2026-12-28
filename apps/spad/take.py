# Takes the lines of a song pack (pack.py reads them out of the file) and makes songs
# of them. Nothing in a pack is trusted: every field is checked and cut to size, a
# song is always added as a new one, under names that are made here, and only once
# all of it has been read. Pure logic, tested on a computer.
from spad import tabs
from spad.fmt import SECTION_TYPES
from spad.pack import BadPack, WAV_KEYS
from spad.store import _rid, ok_id, FULL, Store
from spad.ui import KEYS, SIGS

CELLS = "-xoXOgfd@#"     # what a step of a drum tab can hold
FRETS = "0123456789hp/\\br~x"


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
    .made: the (id, title) of the songs that were added. From a backup also come
    sets and ideas (.sets, .ideas: how many) and .cfg, the settings it held."""

    def __init__(self, store):
        self.store, self.made, self.cur, self.kind = store, [], None, None
        self.ids, self.sets, self.ideas, self.cfg = {}, 0, 0, None

    def add(self, o):
        if self.kind is None:
            if o.get("songpad") != 1:
                raise BadPack("This pack is from a newer SongPad")
            self.kind = o.get("kind") or "songs"
        elif "song" in o:
            self.end()
            s = clean_song(o["song"])
            self.cur = (s, {}, {}, o["song"].get("id"), o["song"].get("pin")) if s else None
        elif self.kind == "backup" and ("set" in o or "idea" in o or "settings" in o):
            self.end()
            self.other(o)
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
        (s, secs, tbs, old, pin), self.cur = self.cur, None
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
        if self.kind == "backup":
            if ok_id(old):
                self.ids[old] = new["id"]
            if pin:
                st.set_pin(new["id"], True)

    def other(self, o):
        """What only a backup holds: a set, an idea, the settings."""
        st, x = self.store, o.get("set")
        if isinstance(x, dict) and self.sets < 50:
            songs = [self.ids[i] for i in x.get("songs") or () if ok_id(i) and i in self.ids]
            sets = st.sets()
            sets.append({"id": "l" + _rid(2), "name": text(x.get("name"), 40, "Set"),
                         "songs": songs[:200]})
            if not st.save_sets(sets):
                raise OSError("the card stopped writing")
            self.sets += 1
        x = o.get("idea")
        if isinstance(x, dict) and self.ideas < 2000:
            ym, words = x.get("ym"), text(x.get("text"), 200)
            ok = isinstance(ym, str) and len(ym) == 7 and ym[4] == "-"
            for c in (ym[:4] + ym[5:]) if ok else ():
                ok = ok and c in "0123456789"
            if ok and words:
                if not st.add_idea(words, whole(x.get("ts"), 0, 1 << 40, 0), ym):
                    raise OSError("the card stopped writing")
                self.ideas += 1
        x = o.get("settings")
        if isinstance(x, dict):
            c = {}
            if x.get("anim") in ("smooth", "quick", "off"):
                c["anim"] = x["anim"]
            for k, hi in (("theme", 2), ("uisound", 1), ("click", 1), ("inst", 1)):
                if type(x.get(k)) is int and 0 <= x[k] <= hi:
                    c[k] = x[k]
            self.cfg = c
