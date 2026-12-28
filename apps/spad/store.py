# Plain-JSON song storage on the SD card. `st` is picoware's Storage (or a fake in tests).
#
# Two habits of the PicoCalc's card driver shape this file. The desktop simulator has
# neither, so tests/devicecard.py imitates both:
#  - A folder the PicoCalc creates is only set up for 16 slots. "." and ".." take
#    two, and every file or folder in it takes two more (three if its name is over 13
#    characters). With 6 short-named entries two slots stay empty, and the first of
#    them is the folder's end mark. A 7th entry uses that up: the driver then reads
#    on into whatever old data lies behind, and files can be lost. So whatever a song
#    can grow (sections, tabs, history) is spread over numbered sub-folders of at most
#    6 files each. songs/, ideas/ and exports/ hold more than that, so they must be
#    made on a computer (tools/install-to-sd.sh does it).
#  - Listing a folder also returns "." and "..", and removing ".." empties the
#    parent folder. Nothing a listing returns is removed unchecked: see _ls().
ROOT = "/picoware/songpad"
PER = 6             # entries a folder made by the PicoCalc holds safely
BUCKETS = "012345"  # sub-folders of a song's sections/ and tabs/ folders
FULL = PER * len(BUCKETS)  # sections, and tabs, one song can hold
DEFAULTS = {"anim": "smooth", "theme": 0, "uisound": 0, "click": 1, "inst": 1}


def _js():
    try:
        import ujson as js
    except ImportError:
        import json as js
    return js


def _rid(n=3):
    try:
        from os import urandom
        return "".join("%02x" % b for b in urandom(n))
    except Exception:
        import random
        return "".join("%02x" % random.randint(0, 255) for _ in range(n))


def ok_id(x):
    """Ids become file names, so nothing but short plain ones is let through: an id
    like "../../x" in a damaged or doctored file must never lead out of the songs."""
    if not isinstance(x, str) or not 2 <= len(x) <= 12:
        return False
    for c in x:
        if c not in "0123456789abcdefghijklmnopqrstuvwxyz":
            return False
    return True


def _sig(text):
    import hashlib
    h = hashlib.sha256(text.encode()).digest()
    return "".join("%02x" % b for b in h[:8])


class Store:
    def __init__(self, st, root=ROOT):
        self.st = st
        self.root = root
        self.rescued = False  # a file was unreadable and its history was used instead
        self.bad = False      # a write failed: the app says so, and clears this
        self.lost_cfg = False  # settings.json is there and could not be read
        self._last = {}  # path -> mark of the last JSON written there (see write_json)
        self.box = None       # the keys, while the files on the card are encrypted (vault.py)
        self.plain = False    # ... and being changed back: read with the keys, written plain
        self.need = False     # the card is encrypted: without the keys nothing is written
        self._mk(root)
        self._mk(root + "/songs")
        self._mk(root + "/ideas")
        self._mk(root + "/exports")

    def _mk(self, path):
        if not self.st.exists(path):
            parts = path.strip("/").split("/")
            cur = ""
            for p in parts:
                cur += "/" + p
                if not self.st.exists(cur):
                    self.st.mkdir(cur)

    def read_json(self, path, default=None):
        """What a file holds, or `default` when it is missing or damaged. Running out of
        memory is neither: that is raised, or the file would be taken for damaged and
        written over."""
        for again in (True, False):
            try:
                if not self.st.exists(path):
                    return default
                raw = self.unsealed(path)[0] if self.box else self.st.read(path)
                if isinstance(raw, bytes):
                    raw = raw.decode()
                if raw:
                    return _js().loads(raw)
            except MemoryError:
                if not again:
                    raise
                import gc
                gc.collect()
            except Exception:
                pass
        return default

    def write_json(self, path, obj):
        """Write a file - unless it is what was last written there, which spares the
        card. Only a short mark of each text is kept, and of no more than 24 files:
        keeping the texts themselves used up memory with every file of a long session."""
        s = _js().dumps(obj)
        sig = _sig(s)
        if self._last.get(path) == sig:
            return True
        if not self.write_data(path, s):
            return False
        if len(self._last) >= 24:
            self._last = {}
        self._last[path] = sig
        return True

    def write_text(self, path, text):
        try:
            ok = not (self.need and not self.box) and bool(self.st.write(path, text))
        except MemoryError:
            raise
        except Exception:
            ok = False
        if not ok:
            self.bad = True
            self._last.pop(path, None)
        return ok

    # ---- encrypted files (vault.py: its Box seals and opens) ----
    def shut(self):
        """A file that tells that this card is encrypted, "" when it is not. Looked at
        before there are keys: the settings, or the song list when those are lost."""
        for name in ("/settings.json", "/index.json"):
            try:
                if (self.st.exists(self.root + name)
                        and bytes(self.st.read(self.root + name, "rb", 0, 4)) == b"SPV1"):
                    return self.root + name
            except Exception:
                pass
        return ""

    def unsealed(self, path):
        """(the text of a file as bytes, its length), whether it is sealed or plain:
        both are on the card while it is changed over."""
        st = self.st
        first = st.read(path, "rb", 0, 4096)
        if bytes(first[:4]) != b"SPV1":
            if len(first) == 4096:
                first = st.read(path, "rb")
            return first, len(first)
        size = len(first) if len(first) < 4096 else st.size(path)
        return self.box.open(first, lambda at: st.read(path, "rb", at, 4096), size)

    def write_data(self, path, text):
        """Write one of SongPad's own files: sealed, when the card is encrypted."""
        if not self.box or self.plain:
            return self.write_text(path, text)
        st = self.st
        try:
            ok = self.box.seal(text, lambda piece, first: st.write(path, piece, "w" if first else "b"))
        except MemoryError:
            raise
        except Exception:
            ok = False
        if not ok:
            self.bad = True
            self._last.pop(path, None)
        return ok

    def _ls(self, path):
        """Names in a folder, without the "." and ".." the PicoCalc lists as well."""
        return [n for n in self.st.listdir(path) if n != "." and n != ".."]

    def _drop(self, path):
        """Remove one file (fine if it is not there)."""
        try:
            self.st.remove(path)
        except Exception:
            pass
        self._last.pop(path, None)

    def _wipe(self, d):
        """Remove one of a song's folders with all that is in it: files, and numbered
        sub-folders of files (nothing lies deeper)."""
        if not self.st.exists(d):
            return
        for name in self._ls(d):
            p = d + "/" + name
            if "." in name:  # a file: every file here ends in .json
                self._drop(p)
            else:
                for f in self._ls(p):
                    self._drop(p + "/" + f)
                self._rmdir(p)
        self._rmdir(d)

    def _rmdir(self, d):
        try:
            self.st.rmdir(d)
        except Exception:
            pass  # (not empty after all, or the card will not: the rest still goes)

    # ---- songs -------------------------------------------------------
    def _sd(self, sid):
        if not ok_id(sid):
            raise ValueError("bad song id")
        return "%s/songs/%s" % (self.root, sid)

    def index(self):
        """The song list: [{"id", "t": title, "p": pinned}]."""
        got = self.read_json(self.root + "/index.json")
        if isinstance(got, list):
            return [e for e in got if isinstance(e, dict) and ok_id(e.get("id"))
                    and isinstance(e.get("t"), str)]
        return self._reindex()

    def _reindex(self):
        """The list is missing or damaged (the power went while it was being written):
        make it again from the song folders, or every song would seem to be gone."""
        idx = []
        for sid in sorted(self._ls(self.root + "/songs")):
            if ok_id(sid):
                s = self.load_song(sid)
                if s:
                    idx.append({"id": sid, "t": s["title"]})
        if idx:
            self._save_index(idx)
        return idx

    def _save_index(self, idx):
        self.write_json(self.root + "/index.json", idx)

    def songs(self):
        """Index in display order: pinned songs first, then oldest to newest."""
        idx = self.index()
        return [e for e in idx if e.get("p")] + [e for e in idx if not e.get("p")]

    def set_pin(self, sid, on):
        idx = self.index()
        for e in idx:
            if e["id"] == sid:
                if on:
                    e["p"] = 1
                else:
                    e.pop("p", None)
        self._save_index(idx)

    # ---- settings + setlists (single files: no folders made on the device) ----
    def settings(self):
        """The settings, each of the kind the app counts on (people edit this file)."""
        cfg = dict(DEFAULTS)
        p = self.root + "/settings.json"
        got = self.read_json(p)
        if not isinstance(got, dict):
            self.lost_cfg = got is not None or bool(self.st.exists(p))
            return cfg
        for k in got:
            v = got[k]
            if k == "anim":
                ok = v in ("smooth", "quick", "off")
            elif k in DEFAULTS:
                ok = type(v) is int and 0 <= v <= 9
            else:
                ok = True  # (the song key and the lock: checked where they are used)
            if ok:
                cfg[k] = v
        return cfg

    def save_settings(self, cfg):
        return self.write_json(self.root + "/settings.json", cfg)

    def sets(self):
        got = self.read_json(self.root + "/sets.json", [])
        if not isinstance(got, list):
            return []
        out = []
        for s in got:
            if (isinstance(s, dict) and isinstance(s.get("name"), str) and ok_id(s.get("id"))
                    and isinstance(s.get("songs"), list)):
                s["songs"] = [x for x in s["songs"] if ok_id(x)]
                out.append(s)
        return out

    def save_sets(self, sets):
        return self.write_json(self.root + "/sets.json", sets)

    def new_set(self, name):
        sets = self.sets()
        st = {"id": "l" + _rid(2), "name": name or "Set", "songs": []}
        sets.append(st)
        self.save_sets(sets)
        return st

    def new_song(self, title, key="C", mode="major"):
        idx = self.index()
        sid = "s" + _rid()
        while any(e["id"] == sid for e in idx):
            sid = "s" + _rid()
        song = {"v": 1, "id": sid, "title": title or "Untitled", "key": key, "mode": mode,
                "tempo": 100, "time": "4/4", "capo": 0, "order": [], "tabs": [],
                "tags": [], "rev": 1}
        d = self._sd(sid)
        try:
            self._mk(d)
            self._mk(d + "/sections")
            self._mk(d + "/tabs")
        except Exception:
            self.bad = True
            return None
        if not self.write_json(d + "/song.json", song):
            for sub in ("/sections", "/tabs", ""):
                self._rmdir(d + sub)
            return None  # (a song that is not on the card is not put on the list)
        idx.append({"id": sid, "t": song["title"]})
        self._save_index(idx)
        return song

    def load_song(self, sid):
        """A song, checked, or None. When its file is damaged: as its history has it."""
        if not ok_id(sid):
            return None
        s = self._checked(self.read_json(self._sd(sid) + "/song.json"), sid)
        if not s:
            s = self._checked((self._newest(sid) or {}).get("song"), sid)
            self.rescued = self.rescued or bool(s)
        return s

    @staticmethod
    def _checked(s, sid):
        """Song data with every field the app counts on, of the right kind."""
        if not isinstance(s, dict) or not isinstance(s.get("order"), list):
            return None
        s["id"] = sid
        for k, v in (("title", "Untitled"), ("key", "C"), ("mode", "major"), ("time", "4/4"),
                     ("tempo", 100), ("capo", 0), ("tabs", []), ("rev", 1), ("tags", [])):
            if type(s.get(k)) is not type(v):
                s[k] = v
        if s["mode"] != "minor":
            s["mode"] = "major"
        s["title"] = s["title"] or "Untitled"
        s["tempo"] = max(30, min(260, s["tempo"]))
        s["capo"] = max(0, min(12, s["capo"]))
        s["order"] = [x for x in s["order"] if ok_id(x)]
        if "wav" in s and not Store._wav_ok(s["wav"]):
            del s["wav"]
        s["tabs"] = [x for x in s["tabs"] if ok_id(x)]
        return s

    def _newest(self, sid):
        """The latest revision that can still be read, or None."""
        for e in self.revisions(sid):
            body = self.read_json(self._rev(sid, e))
            if isinstance(body, dict) and isinstance(body.get("song"), dict):
                return body
        return None

    def _old(self, sid, kind, iid):
        """A section ("secs") or tab ("tabs") as the newest revision has it."""
        got = (self._newest(sid) or {}).get(kind)
        return got.get(iid) if isinstance(got, dict) else None

    # What the app worked out about a song (themes, mood, rhyme scheme: see muse.py). Not
    # in song.json, so that working it out does not count as a change to the song.
    def load_muse(self, sid):
        got = self.read_json(self._sd(sid) + "/muse.json")
        return got if isinstance(got, dict) else None

    @staticmethod
    def _wav_ok(w):
        """The song's track settings: a WAV on the card, and whole numbers."""
        if not isinstance(w, dict):
            return False
        p, m = w.get("p"), w.get("m", [])
        if not (isinstance(p, str) and p[:1] == "/" and p[-4:].lower() == ".wav"
                and ".." not in p and len(p) < 200):
            return False
        if not (isinstance(m, list) and len(m) < 2000):
            return False
        for v in [w.get(k, 0) for k in "qhsnbrkov"] + m:
            if type(v) is not int:
                return False
        lc = w.get("l")  # the copy that is played: a file that loud.py made, beside it
        if lc is not None:
            from spad import loud
            if not (isinstance(lc, str) and lc[:lc.rfind("/") + 1] == p[:p.rfind("/") + 1]
                    and loud.is_copy(lc[lc.rfind("/") + 1:])):
                return False
        x = w.get("x", [])  # the bars, when set by hand: [[beat, beats per bar, the "1"]]
        if not (isinstance(x, list) and len(x) <= 32):
            return False
        for e in x:
            if not (isinstance(e, list) and len(e) == 3 and all(type(v) is int for v in e)
                    and 0 <= e[0] < 100000 and 2 <= e[1] <= 12 and 0 <= e[2] < e[1]):
                return False
        return True

    def save_muse(self, sid, got):
        return self.write_json(self._sd(sid) + "/muse.json", got)

    # What hear.py heard in the song's WAV file: a line of JSON, then the waveform, one
    # byte per column. One file, because the song's folder has room for just one more.
    def load_track(self, sid):
        """(result, waveform) or None."""
        p = self._sd(sid) + "/track.bin"
        try:
            if not self.st.exists(p):
                return None
            raw = self.st.read(p, "rb")
            i = raw.find(b"\n")
            r = _js().loads(raw[:i].decode())
            if r["n"] != len(raw) - i - 1:
                return None  # cut short while it was being written
            return r, raw[i + 1:]
        except MemoryError:
            raise
        except Exception:
            return None

    def save_track(self, sid, r, peaks):
        r["n"] = len(peaks)
        p = self._sd(sid) + "/track.bin"
        ok = bool(self.st.write(p, _js().dumps(r) + "\n") and self.st.write(p, peaks, "b"))
        self.bad = self.bad or not ok
        return ok

    def save_song(self, song):
        song["rev"] = song.get("rev", 0) + 1
        ok = self.write_json(self._sd(song["id"]) + "/song.json", song)
        idx = self.index()
        for e in idx:
            if e["id"] == song["id"] and e["t"] != song["title"]:
                e["t"] = song["title"]
                self._save_index(idx)
        return ok

    def save_song_quiet(self, song):
        """The autosave's way: the song's file only. Its revision number stays, and
        the song list is not touched (a new title gets there with save_song)."""
        return self.write_json(self._sd(song["id"]) + "/song.json", song)

    def delete_song(self, sid):
        d = self._sd(sid)
        for sub in ("sections", "tabs", "history"):
            self._wipe(d + "/" + sub)
        song = self.read_json(d + "/song.json")
        w = song.get("wav") if isinstance(song, dict) else None
        if self._wav_ok(w) and w.get("l"):  # the copy of its track that is played
            self._drop(w["l"])
        self._drop(d + "/song.json")
        self._drop(d + "/muse.json")
        self._drop(d + "/track.bin")
        self._rmdir(d)
        self._save_index([e for e in self.index() if e["id"] != sid])
        sets = self.sets()
        if any(sid in st["songs"] for st in sets):
            for st in sets:
                st["songs"] = [x for x in st["songs"] if x != sid]
            self.save_sets(sets)

    def duplicate_song(self, sid):
        """Copy a song with its sections and tabs (not its history). Returns the copy."""
        src = self.load_song(sid)
        if not src:
            return None
        new = self.new_song((src["title"] + " copy")[:40], src.get("key", "C"), src.get("mode", "major"))
        if not new:
            return None
        for k in ("tempo", "time", "capo", "tags"):
            if k in src:
                new[k] = src[k]
        # The copy gets ids of its own, so its files are laid out the safe way even
        # when the original is from before 1.4.
        ids = {}
        for cid in src["order"]:
            if cid in ids:
                continue
            sec = self.load_section(sid, cid)
            fresh = self._new_id(new["id"], "sections", "c") if sec else None
            if fresh:
                sec["id"] = ids[cid] = fresh
                self.save_section(new["id"], sec)
        new["order"] = [ids[c] for c in src["order"] if c in ids]  # repeats stay repeats
        new["tabs"] = []
        for tid in src["tabs"]:
            t = self.load_tab(sid, tid)
            fresh = self._new_id(new["id"], "tabs", "t") if t else None
            if fresh:
                t["id"] = fresh
                self.save_tab(new["id"], t)
                new["tabs"].append(fresh)
        self.save_song(new)
        return new

    # ---- sections / tabs --------------------------------------------
    def _item(self, song_id, kind, iid):
        """File of a section (kind "sections") or tab ("tabs"). Ids made since 1.4 are
        6 characters and the second one names their sub-folder; older ids are 5
        characters and their files sit directly in the folder."""
        if not ok_id(iid):
            raise ValueError("bad id")
        d = "%s/%s" % (self._sd(song_id), kind)
        if len(iid) > 5:
            return "%s/%s/%s.json" % (d, iid[1], iid)
        return "%s/%s.json" % (d, iid)

    def _mk_for(self, song_id, kind, iid):
        """Make sure the sub-folder an id belongs in exists."""
        if len(iid) > 5:
            self._mk("%s/%s/%s" % (self._sd(song_id), kind, iid[1]))

    def _new_id(self, song_id, kind, letter):
        """A fresh id for a section or tab, in the first sub-folder that has room for
        one more file. None when every sub-folder is full (FULL files)."""
        d = "%s/%s/" % (self._sd(song_id), kind)
        for c in BUCKETS:
            if not self.st.exists(d + c):
                self._mk(d + c)
            elif len(self._ls(d + c)) >= PER:  # counts the files really there
                continue
            iid = letter + c + _rid(2)
            while self.st.exists(self._item(song_id, kind, iid)):
                iid = letter + c + _rid(2)
            return iid
        return None

    def new_section(self, song, typ="verse"):
        """A new, empty section at the end of the song. None if the song is full."""
        sid = self._new_id(song["id"], "sections", "c")
        if not sid:
            return None
        sec = {"id": sid, "type": typ, "label": typ[:1].upper() + typ[1:], "lines": [{"t": "", "c": []}]}
        self.save_section(song["id"], sec)
        song["order"].append(sid)
        return sec

    def load_section(self, song_id, sec_id):
        """A section, checked (mend.py), or None. A damaged file: as its history has it."""
        from spad import mend
        s = mend.section(self.read_json(self._item(song_id, "sections", sec_id)), 2000, 500)
        if not s:
            s = mend.section(self._old(song_id, "secs", sec_id), 2000, 500)
            if not s:
                return None
            self.rescued = True
        s["id"] = sec_id
        return s

    def save_section(self, song_id, sec):
        return self.write_json(self._item(song_id, "sections", sec["id"]), sec)

    def delete_section(self, song, sec_id):
        self._drop(self._item(song["id"], "sections", sec_id))
        song["order"] = [s for s in song["order"] if s != sec_id]

    def load_sections(self, song):
        out = {}
        for sid in song["order"]:
            if sid not in out:
                s = self.load_section(song["id"], sid)
                if s:
                    out[sid] = s
        return out

    def new_tab(self, song, tab):
        """Add `tab` to the song. None if the song is full."""
        tid = self._new_id(song["id"], "tabs", "t")
        if not tid:
            return None
        tab["id"] = tid
        tab.setdefault("name", tab["inst"][:1].upper() + tab["inst"][1:])
        self.save_tab(song["id"], tab)
        song["tabs"].append(tid)
        return tab

    def load_tab(self, song_id, tid):
        from spad import mend
        t = mend.tab(self.read_json(self._item(song_id, "tabs", tid)), 1000, 16)
        if not t:
            t = mend.tab(self._old(song_id, "tabs", tid), 1000, 16)
            if not t:
                return None
            self.rescued = True
        t["id"] = tid
        return t

    def save_tab(self, song_id, tab):
        return self.write_json(self._item(song_id, "tabs", tab["id"]), tab)

    def delete_tab(self, song, tid):
        self._drop(self._item(song["id"], "tabs", tid))
        song["tabs"] = [t for t in song["tabs"] if t != tid]

    def load_tabs(self, song):
        out = {}
        for tid in song["tabs"]:
            t = self.load_tab(song["id"], tid)
            if t:
                out[tid] = t
        return out

    # ---- revision history ---------------------------------------------
    # history/index.json lists the revisions, oldest first. Their contents sit in a
    # ring of MAX_REV files, 5 to a sub-folder (history/0/r0.json ... history/3/
    # r19.json): revision number `seq` uses place seq % MAX_REV, so a new revision
    # overwrites the one that just dropped off the list and no folder ever grows.
    # Index entries written before 1.4 have no "r": each has a file of its own
    # (history/r<seq>.json), read from there until it drops off the list.
    MAX_REV = 20

    def _hd(self, sid):
        return self._sd(sid) + "/history"

    def _rev(self, sid, e):
        """File holding the revision that index entry `e` describes."""
        if e.get("r"):
            place = e["seq"] % self.MAX_REV
            return "%s/%d/r%d.json" % (self._hd(sid), place // 5, place)
        return "%s/r%d.json" % (self._hd(sid), e["seq"])

    def revisions(self, sid):
        """Newest first: [{'seq','ts','why','ns','nt'}]."""
        got = self.read_json(self._hd(sid) + "/index.json", [])
        out = []
        for e in reversed(got if isinstance(got, list) else []):
            if isinstance(e, dict) and type(e.get("seq")) is int and 0 < e["seq"] < 1 << 30:
                for k in ("ts", "ns", "nt"):
                    if type(e.get(k)) is not int:
                        e[k] = 0
                if not isinstance(e.get("why"), str):
                    e["why"] = "auto"
                out.append(e)
        return out

    def snapshot(self, song, secs, tabs_by_id, ts=0, why="auto"):
        """Save the whole song as a revision. Returns the seq, or 0 if nothing changed."""
        sid = song["id"]
        # compare ignoring the bumping rev counter
        probe = dict(song)
        probe.pop("rev", None)
        sig = _sig(_js().dumps({"song": probe, "secs": secs, "tabs": tabs_by_id}))
        hd = self._hd(sid)
        idx = self.revisions(sid)
        idx.reverse()  # oldest first, as the file has them
        if idx and idx[-1].get("sig") == sig:
            return 0
        seq = (idx[-1]["seq"] + 1) if idx else 1
        e = {"seq": seq, "ts": ts, "why": why, "ns": len(secs), "nt": len(tabs_by_id),
             "sig": sig, "r": 1}
        p = self._rev(sid, e)
        self._mk(p[:p.rfind("/")])
        # not write_json: that keeps a copy of everything it writes, and these are big
        body = {"seq": seq, "song": song, "secs": secs, "tabs": tabs_by_id}
        if not self.write_data(p, _js().dumps(body)):
            return 0
        idx.append(e)
        while len(idx) > self.MAX_REV:
            old = idx.pop(0)
            if not old.get("r"):
                self._drop(self._rev(sid, old))
        self.write_json(hd + "/index.json", idx)
        return seq

    def restore(self, song, secs, tabs_by_id, seq, ts=0):
        """Roll the song back to revision `seq`. The current state is snapshotted first."""
        from spad import mend
        sid = song["id"]
        e = None
        for x in self.revisions(sid):
            if x["seq"] == seq:
                e = x
        body = self.read_json(self._rev(sid, e)) if e else None
        if not isinstance(body, dict) or body.get("seq", seq) != seq:
            return None  # gone, or its place in the ring already holds a newer one
        new = self._checked(body.get("song"), sid)
        if not new:
            return None
        got = {}  # what the revision holds, checked like any other file
        for kind, clean in (("secs", mend.section), ("tabs", mend.tab)):
            got[kind] = {}
            had = body.get(kind)
            for iid in had if isinstance(had, dict) else ():
                x = clean(had[iid], 2000, 500) if kind == "secs" else clean(had[iid], 1000, 16)
                if x and ok_id(iid):
                    x["id"] = iid
                    got[kind][iid] = x
        self.snapshot(song, secs, tabs_by_id, ts, "before restore")
        # The song as it was goes on the card first. Only then are the files removed
        # that this revision does not have, each by its own name.
        if not self.write_json(self._sd(sid) + "/song.json", new):
            return None
        for s in got["secs"].values():
            self._mk_for(sid, "sections", s["id"])
            self.save_section(sid, s)
        for t in got["tabs"].values():
            self._mk_for(sid, "tabs", t["id"])
            self.save_tab(sid, t)
        for cid in set(song["order"]):
            if cid not in got["secs"]:
                self._drop(self._item(sid, "sections", cid))
        for tid in song["tabs"]:
            if tid not in got["tabs"]:
                self._drop(self._item(sid, "tabs", tid))
        idx = self.index()
        for x in idx:
            if x["id"] == sid and x["t"] != new["title"]:
                x["t"] = new["title"]
                self._save_index(idx)
        return new, got["secs"], got["tabs"]

    # ---- ideas -------------------------------------------------------
    def _idea_file(self, ym):
        return "%s/ideas/ideas-%s.json" % (self.root, ym)

    def _ideas(self, f):
        """The ideas in one month's file, or None when it cannot be read."""
        got = self.read_json(f)
        if not isinstance(got, list):
            return None
        return [i for i in got if isinstance(i, dict) and isinstance(i.get("text"), str)
                and isinstance(i.get("id"), str)]

    def add_idea(self, text, ts, ym):
        return self.add_ideas(ym, [(text, ts)])

    def add_ideas(self, ym, new):
        """Ideas for one month, [(text, ts)]: one write for all of them."""
        f = self._idea_file(ym)
        items = self._ideas(f)
        if items is None and self.st.exists(f):
            # There, and not readable: it is left for a person to mend, and the new
            # ideas go into a second file for this month.
            f = self._idea_file(ym + "b")
            items = self._ideas(f)
        items = items or []
        for text, ts in new:
            items.append({"id": "i" + _rid(2), "ts": ts, "text": text})
        return self.write_json(f, items)

    def delete_idea(self, idea_id):
        for n in self._ls(self.root + "/ideas"):
            if not n.startswith("ideas-"):
                continue
            f = "%s/ideas/%s" % (self.root, n)
            items = self._ideas(f) or []
            keep = [i for i in items if i.get("id") != idea_id]
            if len(keep) != len(items):
                self.write_json(f, keep)
                return True
        return False

    def list_ideas(self):
        """Newest first across all month files."""
        names = sorted(n for n in self._ls(self.root + "/ideas") if n.startswith("ideas-"))
        out = []
        for n in reversed(names):
            out.extend(reversed(self._ideas("%s/ideas/%s" % (self.root, n)) or []))
        return out
