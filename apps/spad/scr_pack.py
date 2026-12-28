# Song packs: a song in one file, to give to a co-writer, and taking such a file in.
# With a song key the file is encrypted. pack.py has the format, this is the screen:
# the list, the file picker, the key, and a progress bar while it reads or writes.
from picoware.system.buttons import BUTTON_UP, BUTTON_DOWN, BUTTON_BACK
from spad import blades as bl
from spad import pack, seal
from spad.ui import V, FG, YELLOW, SELECT, F_BIG, VERSION

WITH = ("pack", "seal", "squeeze")  # unloaded with this screen
SLICE = 60   # ms of work per tick, so Back always answers quickly


def enter(a):
    p = a.pk = a.pk or {}
    p["m"] = "home"
    a.sel = a.scroll = 0
    if p.get("do") == "out":
        ask_out(a)


def key_of(a):
    return seal.key_ok(a.cfg.get("key"))


def keep_key(a, k):
    a.cfg["key"] = k
    if not a.store.save_settings(a.cfg):
        a.flash("NOT SAVED - check the SD card")


def leave(a):
    stop(a)
    a.pk = None
    a.back()


# ---------------------------------------------------------------- the song key
def key_menu(a):
    def make():
        keep_key(a, seal.new_key())
        a.pk["m"] = "key"

    def typed(t):
        k = seal.key_ok(t)
        if k:
            keep_key(a, k)
            a.flash("Song key kept")
        else:
            a.flash("Not a whole key: 25 letters and digits")

    def drop():
        a.cfg.pop("key", None)
        a.store.save_settings(a.cfg)
        a.flash("No song key: packs are not encrypted")
    if key_of(a):
        a.popup("Song key", [
            ("Show it", lambda: a.pk.update(m="key")),
            ("Type another key", lambda: a.ask("Song key", "", typed, 29)),
            ("Remove it", lambda: a.ask_confirm("Remove the song key?", drop))])
    else:
        a.popup("Song key", [("Make a new key", make),
                             ("Type a key I was given", lambda: a.ask("Song key", "", typed, 29))])


# ---------------------------------------------------------------- writing a pack
def ask_out(a):
    if key_of(a):
        write(a, True)
        return

    def make():
        keep_key(a, seal.new_key())
        write(a, True)
        a.pk["then"] = "key"  # show the new key once the pack is written
    a.popup("No song key yet", [("Make a key, encrypt the pack", make),
                                ("Write it unencrypted", lambda: write(a, False))])


def write(a, locked):
    p, st, s = a.pk, a.vm.storage, a.song
    a.flush()
    name = "".join(c if c.isalpha() or c.isdigit() else "_" for c in s["title"])[:24] or s["id"]
    path = "%s/exports/%s.spk" % (a.store.root, name)
    p["path"], p["r"] = path, None
    try:
        if st.exists(path):
            st.remove(path)
        p["f"] = f = st.file_open(path)
        p["w"] = w = pack.Writer(lambda b: st.file_write(f, b, "b"),
                                 key_of(a) if locked else None)
        p["job"] = pack.give(a.store, [s["id"]], w, "songs", VERSION)
        p["m"], p["pct"], p["shown"], p["title"] = "work", -1, 0, "Writing the pack"
    except Exception as e:
        p["w"] = p.get("w") or True  # (so that what there is of the file is removed)
        p["job"] = p.get("job") or True
        failed(a, e)
    a.dirty = True


# ---------------------------------------------------------------- taking a pack in
def browse(a, path):
    p = a.pk
    dirs, files = [], []
    try:
        for e in a.vm.storage.read_directory(path):
            n = e["filename"]
            if n[:1] == ".":
                continue
            if e["is_directory"]:
                dirs.append(n + "/")
            elif n.lower().endswith(".spk"):
                files.append("%s\t%.1f KB" % (n, e["size"] / 1024))
    except Exception as e:
        print("[SongPad] folder:", type(e).__name__, e)
    dirs.sort()
    files.sort()
    p["m"], p["dir"] = "pick", path
    p["list"] = (["../"] if path != "/" else []) + files + dirs
    a.scroll = 0
    a.sel = 1 if files and path != "/" else 0  # (on the first pack, if there is one)
    a.dirty = True


def picked(a, name):
    d = a.pk["dir"]
    if name == "../":
        browse(a, d[:d.rfind("/")] or "/")
    elif name[-1] == "/":
        browse(a, d.rstrip("/") + "/" + name[:-1])
    else:
        read(a, d.rstrip("/") + "/" + name.split("\t")[0], key_of(a))


def read(a, path, key):
    p, st = a.pk, a.vm.storage
    p["r"], p["step"] = True, 0  # (reading, should it fail)
    try:
        r = pack.Reader(lambda at, n: st.read(path, "rb", at, n), st.size(path), key)
        if r.enc and not key:
            need_key(a, path, "This pack needs its song key")
            return
        p["r"], p["t"], p["job"], p["w"] = r, pack.Taker(a.store), r.check(), None
        p["m"], p["path"], p["pct"], p["title"] = "work", path, -1, "Opening the pack"
        p["key"], p["step"], p["shown"] = key, 0, 0
    except Exception as e:
        failed(a, e)
    a.dirty = True


def need_key(a, path, why):
    def typed(t):
        k = seal.key_ok(t)
        if k:
            read(a, path, k)
        else:
            a.flash("Not a whole key: 25 letters and digits")
    a.popup(why, [("Type the pack's key", lambda: a.ask("This pack's key", "", typed, 29)),
                  ("Leave it", None)])


# ---------------------------------------------------------------- the work, in slices
def stop(a):
    """Close what is open. A pack that is not whole is taken off the card again."""
    p = a.pk
    f, p["f"] = p.get("f"), None
    if f:
        try:
            a.vm.storage.file_close(f)
        except Exception:
            pass
    if p.get("job") and p.get("w"):
        try:
            a.vm.storage.remove(p["path"])
        except Exception:
            pass
    p["job"] = p["w"] = p["r"] = p["t"] = None
    p["m"] = "home"
    a.dirty = True


def failed(a, e):
    p = a.pk
    path, reading, taking = p.get("path"), bool(p.get("r")), p.get("step")
    if not isinstance(e, pack.BadPack):  # (a pack that is no good is said on the screen)
        print("[SongPad] pack:", type(e).__name__, e)
    stop(a)
    if not reading and p.get("do") == "out":
        leave(a)
    if reading and isinstance(e, pack.BadPack) and str(e).startswith("Wrong song key"):
        need_key(a, path, "Not made with your song key")
    elif isinstance(e, pack.BadPack):
        a.flash(str(e))
    elif isinstance(e, MemoryError):
        a.flash("Not enough memory")
    elif reading and taking and isinstance(e, OSError):
        a.flash("Could not save the song: check the card")
    else:
        a.flash("Could not read the pack" if reading else "Could not write the pack")


def tick(a):
    p = a.pk
    if not p or p["m"] != "work" or p["pct"] < 0:  # first put the empty bar on the screen
        return
    t0 = a.now()
    try:
        while a.since(t0) < SLICE:
            if p.get("w"):
                p["pct"] = next(p["job"])
            else:
                o = next(p["job"])
                if p["step"]:
                    p["t"].add(o)
                p["pct"] = p["r"].pct
    except StopIteration:
        done(a)
        return
    except Exception as e:
        failed(a, e)
        return
    if p["pct"] >= p["shown"] + 4:  # (a redraw takes time that the work could have)
        a.dirty = True


def done(a):
    p = a.pk
    if p.get("w"):
        size, name, locked = p["w"].size, p["path"].split("/")[-1], p["w"].ctr is not None
        p["w"] = None
        stop(a)
        if p.pop("then", None) == "key":
            p["m"], p["do"] = "key", "back"
        elif p.get("do") == "out":
            leave(a)
        text = ("Encrypted: " + name) if locked else "Saved %s, %.1f KB" % (name, size / 1024)
        a.flash(text if len(text) < 38 else text[:text.rfind(".spk")])  # (what fits)
        return
    if not p["step"]:  # it is whole and ours: now what is in it
        p["step"], p["job"] = 1, p["r"].lines()
        return
    try:
        p["t"].end()
    except Exception as e:
        failed(a, e)
        return
    made, key = p["t"].made, p.get("key")
    stop(a)
    a.icache = {}
    if not made:
        a.flash("There were no songs in that pack")
    elif len(made) == 1:
        a.flash("Added: " + made[0][1])
    else:
        a.flash("Added %d songs" % len(made))
    if made and key and not key_of(a):  # the co-writer's key is the one to share with
        keep_key(a, key)


# ---------------------------------------------------------------- drawing and keys
def draw(a):
    p = a.pk
    if p["m"] == "work":
        p["pct"] = p["shown"] = max(0, p["pct"])
        a.begin(p["title"], "Back stop")
        y, wd = a.H // 2 - 14, a.W - 40
        a.d.fill_rectangle(V(20, y), V(wd, 16), bl.shade(a.accent(), 40))
        a.d.fill_rectangle(V(20, y), V(max(2, wd * p["pct"] // 100), 16), a.accent())
        a.end()
    elif p["m"] == "pick":
        a.begin("Open a pack", "Enter open  Back cancel", p["dir"][-24:])
        a.list_view(p["list"], big=False)
        if not [x for x in p["list"] if x[-1] != "/"]:
            y = a.body_top + (len(p["list"]) + 1) * (a.lh + 4)
            if y < a.bottom() - 2 * a.lh:
                a.t(V(12, y), "No song packs (.spk) in this folder.", bl.MUTED)
        a.end()
    elif p["m"] == "key":
        a.begin("Song key", "Enter or Back done")
        k = seal.show_key(key_of(a) or "?" * 25)
        y = a.body_top + 10
        a.t(V((a.W - 17 * a.bcw) // 2, y), k[:17], YELLOW, F_BIG)
        a.t(V((a.W - 11 * a.bcw) // 2, y + a.blh), k[18:], YELLOW, F_BIG)
        y += 2 * a.blh + 12
        for part in bl.wrap("Keep it as a password, in the app that keeps your other "
                            "passwords. Packs you write are encrypted with it. A "
                            "co-writer types it once to open them, and anyone who has "
                            "it can.", a.cols - 4):
            a.t(V(12, y), part, FG)
            y += a.lh
        a.end()
    else:
        a.begin("Song packs", "Enter choose  Back")
        a.sel = max(0, min(a.sel, 1))
        a.list_view(["Open a song pack", "Song key\t" + ("kept here" if key_of(a) else "none")],
                    chev=True)
        y = a.body_top + 2 * a.blh + 12
        for part in bl.wrap("A pack is one file with a song in it, for a co-writer or "
                            "another program. Write one from a song: Song > Export. "
                            "With a song key, packs are encrypted.", a.cols - 4):
            a.t(V(12, y), part, bl.MUTED)
            y += a.lh
        a.end()


def key(a, b):
    p = a.pk
    if p["m"] == "work":
        if b == BUTTON_BACK:
            out = p.get("do") == "out" and p.get("w")
            stop(a)
            if out:
                leave(a)
            a.flash("Stopped")
    elif p["m"] == "pick":
        n = len(p["list"])
        if b == BUTTON_UP and n:
            a.sel = (a.sel - 1) % n
        elif b == BUTTON_DOWN and n:
            a.sel = (a.sel + 1) % n
        elif b in SELECT and n:
            picked(a, p["list"][a.sel])
        elif b == BUTTON_BACK:
            p["m"] = "home"
            a.sel = a.scroll = 0
    elif p["m"] == "key":
        if b == BUTTON_BACK or b in SELECT:
            if p.get("do") in ("out", "back"):
                leave(a)
            else:
                p["m"] = "home"
    elif b in (BUTTON_UP, BUTTON_DOWN):
        a.sel = 1 - a.sel
    elif b in SELECT:
        if a.sel == 0:
            st = a.vm.storage
            d = a.store.root + "/exports"
            browse(a, d if st.exists(d) else "/")
        else:
            key_menu(a)
    elif b == BUTTON_BACK:
        leave(a)
