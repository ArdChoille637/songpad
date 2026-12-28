# A song pack: songs in one file, to give to a co-writer or to keep somewhere else.
# docs/song-pack.md describes the file, so that any program can read and write it.
# This writes one, and reads its lines out of one. A file has to be whole (and, when
# it is encrypted, made with the right key) before a line of it is looked at. What is
# done with the lines is in take.py. Pure logic, tested on a computer.
import hashlib
from spad import seal, squeeze
from spad.store import _js

MAGIC = b"SPK1"
HEAD = 21             # the magic, a byte of flags and 16 bytes of salt
TAG = 32
MOST = 4 << 20        # the largest pack, and the most that one may unpack to
LINE = 1 << 16        # the longest line in it
WAV_KEYS = "pqmbrnhsxk"  # the track settings that travel (not the copy that is played)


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
    """Writes the songs `sids` into the Writer `w`. A generator: percent done.
    kind "backup": the sets, the ideas and the settings follow the songs."""
    w.line({"songpad": 1, "kind": kind, "made": made, "songs": len(sids)})
    pins = [e["id"] for e in store.index() if e.get("p")] if kind == "backup" else ()
    for n, sid in enumerate(sids):
        s = store.load_song(sid)
        if not s:
            continue
        o = {"id": sid}  # (which song a set means; a reader gives the song a new one)
        if sid in pins:
            o["pin"] = 1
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
    if kind == "backup":
        for x in store.sets():
            w.line({"set": {"name": x["name"], "songs": x["songs"]}})
        for name in sorted(store._ls(store.root + "/ideas")):
            if name.startswith("ideas-"):
                got = store.read_json("%s/ideas/%s" % (store.root, name), [])
                for it in got if isinstance(got, list) else ():
                    if isinstance(it, dict):
                        w.line({"idea": {"ym": name[6:13], "ts": it.get("ts"), "text": it.get("text")}})
                yield 99
        cfg = store.settings()
        cfg.pop("key", None)  # the song key is never in a backup: it may be what opens it
        cfg.pop("lock", None)  # ... nor the lock's secret
        cfg.pop("vault", None)
        w.line({"settings": cfg})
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
        if len(h) < HEAD:
            raise BadPack("The file cannot be read")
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
