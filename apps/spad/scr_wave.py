# Track: a WAV file from the card with its waveform, its beats and the lyrics on them.
# hear.py listens to the file once; after that it opens at once. While it plays, a line
# runs over the waveform and the words follow, syllable by syllable. A quiet file gets
# a louder copy to play, and every file one that the PicoCalc can keep up with (loud.py).
#
# Picoware plays a WAV on its second core and cannot say how far it is, so the time is
# counted here from the moment it starts. It always starts at the top, for the same reason.
from picoware.system.buttons import (
    BUTTON_UP, BUTTON_DOWN, BUTTON_LEFT, BUTTON_RIGHT, BUTTON_BACK, BUTTON_SPACE,
    BUTTON_T, BUTTON_B, BUTTON_M, BUTTON_O,
)
from spad import flow, loud, wave
from spad import wave_view as view
from spad.ui import SELECT

WITH = ("wave_view",)  # what is on the screen is a file of its own: unloaded with this one
SLICE = 80      # ms of listening per tick, so Back always answers quickly


def enter(a):
    a.wv = w = {"m": "view", "at": 0.0, "t0": None, "r": None, "tap": None, "chg": False,
                "end": None, "on": None}
    cfg = a.song.get("wav")
    if cfg:
        got = a.store.load_track(a.song["id"])
        if got and wave.usable(got[0]) and got[0].get("p") == cfg["p"]:
            w["r"], w["pk"] = got
            plan(a)
            louder(a)  # (a track from before 2.5 has no copy that plays well)
            return
        if a.vm.storage.exists(cfg["p"]):
            listen(a, cfg["p"], cfg.get("q", 0))
            return
        a.flash("The track is not on the card any more")
    st = a.vm.storage
    browse(a, "/music" if st.exists("/music") else "/")


def plan(a):
    """The grid and the lyrics on it, after anything about them has changed."""
    w, c = a.wv, a.song["wav"]
    w["g"] = g = wave.Grid(w["r"], c.get("h", 0), c.get("x"), c.get("n", 0))
    w["p"] = flow.Plan(g, flow.lines(a.song["order"], a.secs), c)
    # A page of the waveform is a few whole bars, some 5 to 12 seconds.
    ms = w["r"]["ms"]
    bar = ms / max(1.0, g.bar(ms) - g.bar(0))
    w["n"] = 8 if bar < 1250 else 4 if bar < 3000 else 2 if bar < 6000 else 1
    one = g.bar_at(0)
    w["lead"] = 0 < one <= g.bar_at(1) - one  # a short lead-in goes on the first page
    w["pg"] = w["scr"] = None


def change(a, **kw):
    c = a.song["wav"]
    for k in kw:
        if kw[k] is None:
            c.pop(k, None)
        else:
            c[k] = kw[k]
    a.wv["chg"] = True
    plan(a)


# ---------------------------------------------------------------- choosing a file
def browse(a, path):
    w = a.wv
    dirs, wavs = [], []
    try:
        for e in a.vm.storage.read_directory(path):
            n = e["filename"]
            if n[:1] == ".":
                continue
            if e["is_directory"]:
                dirs.append(n + "/")
            elif n.lower().endswith(".wav") and not loud.is_copy(n):
                wavs.append("%s\t%.1f MB" % (n, e["size"] / 1048576))
    except Exception as e:
        print("[SongPad] folder:", type(e).__name__, e)
    dirs.sort()
    wavs.sort()
    w["m"], w["dir"] = "pick", path
    w["list"] = (["../"] if path != "/" else []) + wavs + dirs
    a.sel = a.scroll = 0
    a.dirty = True


def picked(a, name):
    w = a.wv
    d = w["dir"]
    if name == "../":
        d = d[:d.rfind("/")] or "/"
        browse(a, d)
    elif name[-1] == "/":
        browse(a, d.rstrip("/") + "/" + name[:-1])
    else:
        path = d.rstrip("/") + "/" + name.split("\t")[0]
        a.popup("How should SongPad listen?", [
            ("Accurate: every beat", lambda: choose(a, path, 0)),
            ("Quick: bars only", lambda: choose(a, path, 1))])


def choose(a, path, quick):
    old = a.song.get("wav") or {}
    # (what the song had until now: it comes back if the listening is given up or fails)
    a.wv["was"] = dict(old) if old else None
    if old.get("p") != path:
        old = {"p": path, "r": 1}
    old["q"] = quick
    for k in ("h", "s", "n", "x", "l"):  # corrections made to what was heard before
        old.pop(k, None)
    a.song["wav"] = old
    a.wv["chg"] = True
    listen(a, path, quick)


# ---------------------------------------------------------------- listening
def listen(a, path, quick, most=0):
    import gc
    w = a.wv
    w["r"] = w["pk"] = w["g"] = w["p"] = None
    gc.collect()
    st = a.vm.storage
    try:
        from spad import hear  # (large: here only while it listens, see drop_file)
        gc.collect()
        # How finely it listens depends on the memory there is: up to 9 bytes for each
        # step, and working out the beats and the rest of the app want some too.
        most = most or max(4000, min(hear.MAX_HOPS, (gc.mem_free() - 70000) // 10))
        def read(at, n):
            return st.read(path, "rb", at, n)
        size = st.size(path)
        info = wave.parse(read, size)
        # where the file itself says that its tempo or time signature changes
        cuts = () if a.song["wav"].get("k") else wave.marks(read, size, info[0])
        w["f"] = f = st.file_open(path)  # (kept at once: drop_file closes it, come what may)
        while True:
            try:
                w["l"] = hear.Listener(lambda buf: st.file_readinto(f, buf),
                                       lambda at: st.file_seek(f, at), info,
                                       int(a.sig.split("/")[0]), quick, most, cuts)
                break
            except MemoryError:
                most //= 2  # coarser, but it fits
                gc.collect()
                if most < 4000:
                    raise
        w["pct"], w["m"], w["path"] = -1, "scan", path
        w["most"], w["since"] = most, a.now()
    except wave.BadWav as e:
        fail(a, str(e), path)
    except Exception as e:
        print("[SongPad] track:", type(e).__name__, e)
        fail(a, "Not enough memory" if isinstance(e, MemoryError) else "Could not read that file", path)
    a.dirty = True


def undo(a):
    """Listening was given up, or it failed: the file is closed, and the song's track
    is the one it had before, with its bars and its tapped lines. (Opened from the song,
    with nothing chosen anew, the track stays as it is and is listened to next time.)"""
    w = a.wv
    drop_file(a)
    if "was" in w:
        was = w.pop("was")
        if was:
            a.song["wav"] = was
        else:
            a.song.pop("wav", None)


def fail(a, text, path):
    undo(a)
    browse(a, path[:path.rfind("/")] or "/")
    a.flash(text)


def drop_file(a):
    """Listening is over, or given up: the file is closed and the code that listens
    leaves the memory."""
    import sys
    w = a.wv
    f, w["f"], w["l"] = w.get("f"), None, None
    if f:
        try:
            a.vm.storage.file_close(f)
        except Exception:
            pass
    for m in ("hear", "tempo", "bars"):
        sys.modules.pop("spad." + m, None)
        try:
            delattr(sys.modules["spad"], m)
        except Exception:
            pass


def scan_tick(a):
    w = a.wv
    if w["pct"] < 0:  # first put the empty bar on the screen
        return
    t0 = a.now()
    ln = w["l"]
    try:
        done = ln.step()
        while not done and a.since(t0) < SLICE:
            done = ln.step()
    except Exception as e:
        print("[SongPad] listening:", type(e).__name__, e)
        if isinstance(e, MemoryError) and w["most"] >= 8000:  # coarser, but it fits
            ln = None
            drop_file(a)
            listen(a, w["path"], a.song["wav"].get("q", 0), w["most"] // 2)
            return
        fail(a, "Not enough memory" if isinstance(e, MemoryError) else "Could not read that file",
             w["path"])
        return
    if done:
        w["r"], w["pk"] = ln.result, ln.peaks
        w["r"]["p"] = w["path"]
        drop_file(a)
        was = w.pop("was", None)
        if was and was.get("l") and was["p"] != w["path"]:
            try:  # the copy of the file this song had before
                a.vm.storage.remove(was["l"])
            except Exception:
                pass
        if not a.store.save_track(a.song["id"], w["r"], w["pk"]):
            a.flash("Could not save what was heard")
        elif not w["r"]["ev"]:
            a.flash("Loose timing: check the beats by ear")
        elif w["r"].get("bar"):
            a.flash("Heard in %d s: %d parts (file's marks)"
                    % (a.since(w["since"]) // 1000, len(w["r"]["bar"])))
        else:
            a.flash("Heard in %d s: %.1f bpm" % (a.since(w["since"]) // 1000, w["r"]["bpm"]))
        w["m"], w["at"] = "view", 0.0
        plan(a)
        louder(a)
        a.save_song()  # which file it is, so that the track is there next time
        w["chg"] = False
        a.dirty = True
    elif ln.pct >= w["pct"] + 4:
        a.dirty = True


# ---------------------------------------------------------------- the copy to play
def louder(a, asked=False):
    """Start making the copy that is played in the track's place (loud.py): louder where
    the track is quiet, and light enough for the PicoCalc. Unless it is there, the
    track needs none, or it is not wanted."""
    w, c = a.wv, a.song["wav"]
    st = a.vm.storage
    old = None
    if c.get("v") != 2:  # from before 2.5: a copy for loudness alone, as heavy as the track
        old = c.pop("l", None)
        c.pop("o", None)
    if c.get("l") or (c.get("o") and not asked) or not st.exists(c["p"]):
        return
    g = loud.gain(w["r"].get("top", 32767))
    f = f2 = dst = None
    try:
        def read(at, n):
            return st.read(c["p"], "rb", at, n)
        size = st.size(c["p"])
        info = wave.parse(read, size)
        if not g and loud.light(info):  # it plays well as it is
            change(a, o=2, v=2)
            return
        dst = loud.name(c["p"], size)
        want = loud.size(info)
        if old and old != dst and st.exists(old):
            st.remove(old)
        if st.exists(dst):
            if st.size(dst) == want:  # made before, maybe for another song
                change(a, l=dst, o=None, v=2)
                return
            st.remove(dst)
        try:
            room = st.free_space()
        except Exception:
            room = 0  # (cannot tell: the writing will)
        if room and room < want + 1048576:
            dst = None
            a.flash("No room on the card for the copy")
            return
        f = st.file_open(c["p"])
        f2 = st.file_open(dst)
        w["c"] = loud.Copier(lambda buf: st.file_readinto(f, buf), lambda at: st.file_seek(f, at),
                             lambda b: st.file_write(f2, b, "b"), info, g)
        w["f"], w["f2"], w["cp"], w["gain"] = f, f2, dst, g
        w["m"], w["pct"], w["since"] = "copy", -1, a.now()
        a.dirty = True
    except Exception as e:
        print("[SongPad] copy to play:", type(e).__name__, e)
        w["f"], w["f2"], w["cp"] = f, f2, dst
        end_copy(a, False)
        a.flash("Could not make the copy to play")


def end_copy(a, whole):
    """Close the files. A copy that is not whole is taken off the card again."""
    w, st = a.wv, a.vm.storage
    for k in ("f", "f2"):
        f, w[k] = w.get(k), None
        if f:
            try:
                st.file_close(f)
            except Exception:
                pass
    dst, w["cp"], w["c"] = w.get("cp"), None, None
    if whole:
        change(a, l=dst, o=None, v=2)
        a.save_song()
        w["chg"] = False
    elif dst:
        try:
            st.remove(dst)
        except Exception:
            pass
    w["m"] = "view"
    a.dirty = True


def copy_tick(a):
    w = a.wv
    if w["pct"] < 0:  # first put the empty bar on the screen
        return
    t0 = a.now()
    c = w["c"]
    try:
        done = c.step()
        while not done and a.since(t0) < SLICE:
            done = c.step()
    except Exception as e:
        print("[SongPad] copy to play:", type(e).__name__, e)
        end_copy(a, False)
        a.flash("Could not write the copy to play")
        return
    if done:
        end_copy(a, True)
        a.flash("Copy to play made in %d s" % (a.since(w["since"]) // 1000)
                + (" (+%d dB)" % int(loud.db(w["gain"]) + 0.5) if w["gain"] else ""))
    elif c.pct >= w["pct"] + 2:
        a.dirty = True


def no_copy(a):
    """Play the file itself again; the copy goes off the card."""
    c = a.song["wav"]
    try:
        a.vm.storage.remove(c["l"])
    except Exception:
        pass
    change(a, l=None, o=1, v=2)


# ---------------------------------------------------------------- playing
def play(a, tap=False):
    from time import ticks_add
    w, c = a.wv, a.song["wav"]
    w["at"] = 0.0
    w["scr"] = None
    draw(a)
    a.hush()
    path = c.get("l")
    if path and not a.vm.storage.exists(path):  # the copy is gone: the file itself
        change(a, l=None)
        path = None
    try:
        ok = a.vm.audio.play_wav(path or c["p"])
    except Exception as e:
        print("[SongPad] track sound:", type(e).__name__, e)
        ok = False
    if not ok:
        a.flash("Picoware cannot play this file")
        return
    w["t0"] = a.now()
    w["end"] = w["on"] = None
    a.vo = [ticks_add(w["t0"], w["r"]["ms"] + 1000)]  # so that hush() knows it is playing
    w["tap"] = [] if tap else None


def halt(a, over=False):
    w = a.wv
    if w["t0"] is not None:
        w["at"] = min(float(a.since(w["t0"])), float(w["r"]["ms"]))
        w["t0"] = None
        a.vo = a.vo or [a.now()]
        a.hush()
        if w["tap"]:
            change(a, m=w["tap"])
            a.flash("%d line%s timed" % (len(w["tap"]), "" if len(w["tap"]) == 1 else "s"))
        elif over and (w["end"] or 0) > 150:
            # (when the card cannot keep up, the sound stops and goes on later)
            a.flash("The sound fell %d ms behind the picture" % w["end"])
        w["tap"] = None


def ended(a, t):
    """Picoware cannot say how far the sound is, only that it is over. So that is
    where SongPad finds out whether sound and picture stayed together."""
    w = a.wv
    try:
        on = a.vm.audio.is_playing
    except Exception:
        w["end"] = 0  # (this Picoware cannot say)
        return
    if on:
        w["on"] = True
    elif w["on"]:
        # (it says so when the last of the file is read, 40 ms before that is heard)
        w["end"] = t - w["r"]["ms"] + 40


def tick(a):
    w = a.wv
    if w["m"] == "scan":
        scan_tick(a)
    elif w["m"] == "copy":
        copy_tick(a)
    elif w["t0"] is not None:
        t = a.since(w["t0"])
        if w["end"] is None:
            ended(a, t)
        # Over a moment after its time is up; or, while the sound is known to be
        # still going (it fell behind), when that ends.
        if t > w["r"]["ms"] + 200 and (w["end"] is not None or not w["on"]
                                        or t > w["r"]["ms"] + 3000):
            halt(a, True)
        else:
            w["soft"] = True  # nothing but time has changed: redraw what moved
        a.dirty = True


def tapped(a):
    """The next line starts now (at the nearest 16th)."""
    w = a.wv
    g, t = w["g"], w["tap"]
    ms = g.at(int(g.beat(a.since(w["t0"])) * 4 + 0.5) / 4)
    if len(t) < min(len(w["p"].rows), 1999) and (not t or ms > t[-1]):  # (what a song keeps)
        t.append(int(ms))
        w["p"].marks = t
        w["p"].kept = {}


def draw(a):
    view.draw(a)


# ---------------------------------------------------------------- keys
def here(a):
    """The bar the "now" line is on, the beat it starts on, and the part that is in."""
    g = a.wv["g"]
    bar = int(g.bar(a.wv["at"]) + 1000.5) - 1000
    beat = g.bar_beat(bar)
    return bar, beat, g.part(beat)


def bars(a):
    """How the bars go from here on: a track can change its time signature."""
    g = a.wv["g"]
    t = g.table()
    bar, beat, k = here(a)

    def beats(n):
        e = t[k]
        e[1] = n
        if k == 0 and len(t) > 1:  # counted back from the next part, which starts on a "1"
            e[2] = (t[1][0] + t[1][2]) % n
        else:
            e[2] %= n
        change(a, x=t)

    def split():
        if beat <= t[k][0] + t[k][2]:
            a.flash("A part starts on this bar already")
            return
        if len(t) >= 32:  # (what a song keeps)
            a.flash("A track has 32 parts at most")
            return
        t.insert(k + 1, [beat, t[k][1], 0])
        change(a, x=t)
        a.flash("Now set the beats in a bar from here")

    def join():
        del t[k]
        change(a, x=t)
    items = [("%d beats in a bar here: change" % t[k][1], lambda: a.popup(
                 "Beats in a bar", [("%d" % n, lambda n=n: beats(n)) for n in (2, 3, 4, 5, 6, 7)])),
             ("A new part starts at bar %d" % (bar + 1), split)]
    if k:
        items.append(("Join this part with the one before", join))
    if a.song["wav"].get("x"):
        items.append(("Bars as SongPad heard them", lambda: change(a, x=None)))
    a.popup("Bars from bar %d" % (g.where(t[k][0] + t[k][2])[0] + 1), items)


def options(a):
    c = a.song["wav"]
    g = a.wv["g"]
    n = c.get("r", 1)
    h = c.get("h", 0)
    bpm = g.bpm(a.wv["at"])

    def tempo(d):
        x = c.get("x")
        if x:  # the bars set by hand, for the new beats
            x = wave.rescale(x, d, g.off if min(h, h + d) < 0 else 0)
        change(a, h=h + d, x=x)

    def song_tempo():
        a.song["tempo"] = a.bpm = max(30, min(260, int(bpm + 0.5)))
        a.wv["chg"] = True
        a.flash("Song tempo is now %d" % a.bpm)

    def again(quick, marks=None):
        if marks is not None:
            c["k"] = 0 if marks else 1
        choose(a, c["p"], quick)
    items = [("%d bar%s per line: change" % (n, "" if n == 1 else "s"),
              lambda: change(a, r={1: 2, 2: 4}.get(n, 1))),
             ("Bars and time signature here", lambda: bars(a))]
    if h < 1:
        items.append(("Double tempo (%.0f)" % (bpm * 2), lambda: tempo(1)))
    if h > -1:
        items.append(("Half tempo (%.0f)" % (bpm / 2), lambda: tempo(-1)))
    items += [("Grid half a beat later", lambda: change(a, n=c.get("n", 0) + int(30000 / bpm))),
              ("Grid 10 ms later", lambda: change(a, n=c.get("n", 0) + 10)),
              ("Grid 10 ms earlier", lambda: change(a, n=c.get("n", 0) - 10)),
              ("Use this tempo for the song", song_tempo)]
    if c.get("m"):
        items.append(("Forget the tapped lines", lambda: change(a, m=[])))
    items += [("Listen again: accurate", lambda: again(0)),
              ("Listen again: quick", lambda: again(1))]
    if c.get("k"):
        items.append(("Listen again: use the file's marks", lambda: again(c.get("q", 0), True)))
    elif a.wv["r"].get("bar"):
        items.append(("Listen again: not the file's marks", lambda: again(c.get("q", 0), False)))
    up = loud.gain(a.wv["r"].get("top", 32767))
    if c.get("l"):
        items.append(("Play the file itself, not the copy", lambda: no_copy(a)))
    elif c.get("o") != 2:  # (2: the file plays well as it is)
        items.append(("Make a copy to play" + (" (+%d dB)" % int(loud.db(up) + 0.5) if up else ""),
                      lambda: louder(a, True)))
    items.append(("Another file", lambda: browse(a, c["p"][:c["p"].rfind("/")] or "/")))
    a.popup("Track", items)


def key(a, b):
    w = a.wv
    if w["m"] == "pick":
        n = len(w["list"])
        if b == BUTTON_UP and n:
            a.sel = (a.sel - 1) % n
        elif b == BUTTON_DOWN and n:
            a.sel = (a.sel + 1) % n
        elif b in SELECT and n:
            picked(a, w["list"][a.sel])
        elif b == BUTTON_BACK:
            if w["r"] and w["r"].get("p") == (a.song.get("wav") or {}).get("p"):
                w["m"] = "view"
            else:
                leave(a)
        return
    if w["m"] == "scan":
        if b == BUTTON_BACK:
            undo(a)
            leave(a)
        return
    if w["m"] == "copy":
        if b == BUTTON_BACK:
            end_copy(a, False)
            change(a, o=1, v=2)
            a.flash("No copy to play. O makes one later")
        return
    g, on = w["g"], w["t0"] is not None
    a.msg = ""  # (the note at the bottom has been read by now)
    if b == BUTTON_BACK:
        if on:
            halt(a)
        else:
            leave(a)
    elif on and w["tap"] is not None and b == BUTTON_T:
        tapped(a)
    elif b == BUTTON_SPACE or b in SELECT:
        if on:
            halt(a)
        else:
            play(a)
    elif b == BUTTON_M:  # beat 1 is one beat later, in this part of the track
        t = g.table()
        e = t[g.part(g.beat(float(a.since(w["t0"])) if on else w["at"]))]
        e[2] = (e[2] + 1) % e[1]
        change(a, x=t)
    elif on:
        return
    elif b == BUTTON_T:
        if w["p"].rows:
            play(a, True)
        else:
            a.flash("Write some lyrics first")
    elif b in (BUTTON_LEFT, BUTTON_RIGHT):
        bar = int(g.bar(w["at"]) + 1000.5) - 1000 + (1 if b == BUTTON_RIGHT else -1)
        w["at"] = max(0.0, min(float(w["r"]["ms"]), g.bar_at(bar)))
    elif b == BUTTON_B:
        bar = int(g.bar(w["at"]) + 1000.5) - 1000
        change(a, b=bar, m=[])
        a.flash("Lyrics start at bar %d" % (bar + 1))
    elif b == BUTTON_O:
        options(a)


def shut(a):
    """SongPad is closing, or this screen failed: nothing stays open on the card, and
    no half of a copy stays on it."""
    w = a.wv
    if w:
        if w["m"] == "copy":
            end_copy(a, False)
        if w["m"] == "scan":
            undo(a)
        drop_file(a)
        a.wv = None


def leave(a):
    if a.wv["chg"]:
        a.save_song()
    a.wv = None
    a.back()
