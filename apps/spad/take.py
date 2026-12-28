# Takes the lines of a song pack (pack.py reads them out of the file) and makes songs
# of them. Nothing in a pack is trusted: every field is checked and cut to size, a
# song is always added as a new one, under names that are made here, and only once
# all of it has been read. Pure logic, tested on a computer.
from spad import mend
from spad.mend import text, whole
from spad.pack import BadPack, WAV_KEYS
from spad.store import _rid, ok_id, FULL, Store
from spad.ui import KEYS, SIGS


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
    return mend.section(o) if isinstance(o, dict) and ok_id(o.get("id")) else None


def clean_tab(o):
    return mend.tab(o) if isinstance(o, dict) and ok_id(o.get("id")) else None


# ---- taking songs in -----------------------------------------------------------------
class Taker:
    """add() takes the lines of a pack one by one, end() the last song. Each song is
    added to the card as a new one once all of it has been read and checked.
    .made: the (id, title) of the songs that were added. From a backup also come
    sets and ideas (.sets, .ideas: how many) and .cfg, the settings it held."""

    def __init__(self, store):
        self.store, self.made, self.cur, self.kind = store, [], None, None
        self.ids, self.sets, self.ideas, self.cfg = {}, 0, 0, None
        self.month = None  # ideas of one month that are still to be written: (month, [(text, ts)])

    def add(self, o):
        if self.kind is None:
            if o.get("songpad") != 1:
                raise BadPack("This pack is from a newer SongPad")
            self.kind = o.get("kind") or "songs"
        elif "song" in o:
            self.song_end()
            s = clean_song(o["song"])
            self.cur = (s, {}, {}, o["song"].get("id"), o["song"].get("pin")) if s else None
        elif self.kind == "backup" and ("set" in o or "idea" in o or "settings" in o):
            self.song_end()
            self.other(o)
        elif self.cur:
            for kind, clean, into in (("section", clean_section, self.cur[1]),
                                      ("tab", clean_tab, self.cur[2])):
                if kind in o and len(into) < FULL:
                    got = clean(o[kind])
                    if got:
                        into[got["id"]] = got

    def flush(self):
        """Write the ideas that are waiting."""
        m, self.month = self.month, None
        if m and not self.store.add_ideas(m[0], m[1]):
            raise OSError("the card stopped writing")

    def end(self):
        """The pack is over: its last song, and the ideas that are still waiting."""
        self.song_end()
        self.flush()

    def song_end(self):
        if not self.cur:
            return
        (s, secs, tbs, old, pin), self.cur = self.cur, None
        st = self.store
        new = st.new_song(s["title"], s["key"], s["mode"])
        if not new:
            raise OSError("the card stopped writing")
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
                # (kept until the month is over: a write for every idea would write the
                # month's file as many times as it has ideas)
                if self.month and (self.month[0] != ym or len(self.month[1]) >= 50):
                    self.flush()
                self.month = self.month or (ym, [])
                self.month[1].append((words, whole(x.get("ts"), 0, 1 << 40, 0)))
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
