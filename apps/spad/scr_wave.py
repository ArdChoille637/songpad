# Track: a WAV file from the card with its waveform, its beats and the lyrics on them.
# wave.py listens to the file once; after that it opens at once. While it plays, the
# waveform and the words scroll along.
#
# Picoware plays a WAV on its second core and cannot say how far it is, so the time is
# counted here from the moment it starts. It always starts at the top, for the same reason.
from picoware.system.buttons import (
    BUTTON_UP, BUTTON_DOWN, BUTTON_LEFT, BUTTON_RIGHT, BUTTON_BACK, BUTTON_SPACE,
    BUTTON_T, BUTTON_B, BUTTON_M, BUTTON_O,
)
from spad import blades as bl
from spad import flow, wave
from spad.ui import V, FG, YELLOW, SELECT, F_HINT

PX = 80         # pixels per second of the waveform
HEAD = 80       # x of the "now" line
BAR_W = 2       # width of one waveform column
SLICE = 80      # ms of listening per tick, so Back always answers quickly


def enter(a):
    a.wv = w = {"m": "view", "at": 0.0, "t0": None, "r": None, "tap": None, "chg": False}
    cfg = a.song.get("wav")
    if cfg:
        got = a.store.load_track(a.song["id"])
        if got and wave.usable(got[0]) and got[0].get("p") == cfg["p"]:
            w["r"], w["pk"] = got
            plan(a)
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
    w["g"] = g = wave.Grid(w["r"], c.get("h", 0), c.get("s", 0), c.get("n", 0))
    w["p"] = flow.Plan(g, flow.lines(a.song["order"], a.secs), c)


def change(a, **kw):
    a.song["wav"].update(kw)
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
            elif n.lower().endswith(".wav"):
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
    if old.get("p") != path:
        old = {"p": path, "r": 1}
    old["q"] = quick
    for k in ("h", "s", "n"):  # corrections made to what was heard before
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
    # How finely it listens depends on the memory there is: up to 9 bytes for each
    # step, and working out the beats and the rest of the app want some too.
    most = most or max(4000, min(wave.MAX_HOPS, (gc.mem_free() - 70000) // 10))
    st = a.vm.storage
    try:
        info = wave.parse(lambda at, n: st.read(path, "rb", at, n), st.size(path))
        f = st.file_open(path)
        while True:
            try:
                w["l"] = wave.Listener(lambda buf: st.file_readinto(f, buf),
                                       lambda at: st.file_seek(f, at), info,
                                       int(a.sig.split("/")[0]), quick, most)
                break
            except MemoryError:
                most //= 2  # coarser, but it fits
                gc.collect()
                if most < 4000:
                    raise
        w["f"], w["pct"], w["m"], w["path"] = f, -1, "scan", path
        w["most"], w["since"] = most, a.now()
    except wave.BadWav as e:
        fail(a, str(e))
    except Exception as e:
        print("[SongPad] track:", type(e).__name__, e)
        fail(a, "Not enough memory" if isinstance(e, MemoryError) else "Could not read that file")
    a.dirty = True


def fail(a, text):
    d = a.song["wav"]["p"]
    a.song.pop("wav", None)
    drop_file(a)
    browse(a, d[:d.rfind("/")] or "/")
    a.flash(text)


def drop_file(a):
    w = a.wv
    f, w["f"], w["l"] = w.get("f"), None, None
    if f:
        try:
            a.vm.storage.file_close(f)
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
        fail(a, "Not enough memory" if isinstance(e, MemoryError) else "Could not read that file")
        return
    if done:
        w["r"], w["pk"] = ln.result, ln.peaks
        w["r"]["p"] = w["path"]
        drop_file(a)
        if not a.store.save_track(a.song["id"], w["r"], w["pk"]):
            a.flash("Could not save what was heard")
        elif not w["r"]["ev"]:
            a.flash("Loose timing: check the beats by ear")
        else:
            a.flash("Heard in %d s: %.1f bpm" % (a.since(w["since"]) // 1000, w["r"]["bpm"]))
        w["m"], w["at"] = "view", 0.0
        plan(a)
        a.save_song()  # which file it is, so that the track is there next time
        w["chg"] = False
        a.dirty = True
    elif ln.pct >= w["pct"] + 4:
        a.dirty = True


# ---------------------------------------------------------------- playing
def play(a, tap=False):
    from time import ticks_add
    w = a.wv
    w["at"] = 0.0
    draw(a)
    a.hush()
    try:
        ok = a.vm.audio.play_wav(a.song["wav"]["p"])
    except Exception as e:
        print("[SongPad] track sound:", type(e).__name__, e)
        ok = False
    if not ok:
        a.flash("Picoware cannot play this file")
        return
    w["t0"] = a.now()
    a.vo = [ticks_add(w["t0"], w["r"]["ms"] + 1000)]  # so that hush() knows it is playing
    w["tap"] = [] if tap else None


def halt(a):
    w = a.wv
    if w["t0"] is not None:
        w["at"] = min(float(a.since(w["t0"])), float(w["r"]["ms"]))
        w["t0"] = None
        a.vo = a.vo or [a.now()]
        a.hush()
        if w["tap"]:
            change(a, m=w["tap"])
            a.flash("%d line%s timed" % (len(w["tap"]), "" if len(w["tap"]) == 1 else "s"))
        w["tap"] = None


def tick(a):
    w = a.wv
    if w["m"] == "scan":
        scan_tick(a)
    elif w["t0"] is not None:
        if a.since(w["t0"]) > w["r"]["ms"] + 200:
            halt(a)
        a.dirty = True


def tapped(a):
    """The next line starts now (at the nearest 16th)."""
    w = a.wv
    g, t = w["g"], w["tap"]
    ms = g.at(int(g.beat(a.since(w["t0"])) * 4 + 0.5) / 4)
    if len(t) < len(w["p"].rows) and (not t or ms > t[-1]):
        t.append(int(ms))
        w["p"].marks = t
        w["p"].kept = {}


# ---------------------------------------------------------------- drawing
def draw(a):
    w = a.wv
    if w["m"] == "pick":
        a.begin("Pick a WAV", "Enter open  Back cancel", w["dir"][-24:])
        a.list_view(w["list"], big=False)
        if not [x for x in w["list"] if x[-1] != "/"]:
            y = a.body_top + (len(w["list"]) + 1) * (a.lh + 4)
            if y < a.bottom() - 2 * a.lh:
                a.t(V(12, y), "No WAV files in this folder.", bl.MUTED)
        a.end()
        return
    if w["m"] == "scan":
        p = w["pct"] = w["l"].pct
        a.begin("Listening", "Back stop")
        y, wd = a.H // 2 - 14, a.W - 40
        a.d.fill_rectangle(V(20, y), V(wd, 16), bl.shade(a.accent(), 40))
        a.d.fill_rectangle(V(20, y), V(max(2, wd * p // 100), 16), a.accent())
        t = "%d%%" % p
        a.t(V((a.W - len(t) * a.cw) // 2, y + 24), t, FG)
        a.end()
        return
    on = w["t0"] is not None
    g, p, r = w["g"], w["p"], w["r"]
    # drawn for the moment it will be seen, which is one redraw from now
    now = float(a.since(w["t0"]) + a.dt) if on else w["at"]
    if on and w["tap"] is not None:
        hint = "T start of the next line  Space done"
    elif on:
        hint = "Space stop  M move beat 1  Back"
    else:
        hint = "Space play  T tap  L/R bar  B lyrics here  O more"
    a.begin(a.song["title"], hint, "%.1f bpm" % g.bpm())
    y = strip(a, now, a.body_top + 2)
    beats(a, now, y)
    words(a, now, y + 26, on)
    a.end()


def strip(a, now, y, h=84):
    """The waveform around `now`, with the bars (and the beats, if they were found)."""
    d, col = a.d, a.accent()
    w = a.wv
    g, r, pk = w["g"], w["r"], w["pk"]
    d.fill_rectangle(V(0, y), V(a.W, h), bl.PANEL)
    left = now - HEAD * 1000 / PX
    right = left + a.W * 1000 / PX
    mid = y + h // 2
    # beat lines behind the wave
    b = int(g.beat(max(0, left)))
    while True:
        t = g.at(b)
        if t > right:
            break
        x = int((t - left) * PX / 1000)
        one = (b - g.d) % g.nb == 0
        if x >= 0 and (one or not r["q"]):
            d.fill_rectangle(V(x, y), V(1, h), YELLOW if one else bl.shade(col, 75))
            if one and x < a.W - 20:
                a.t(V(x + 3, y + 1), "%d" % ((b - g.d) // g.nb + 1), YELLOW, F_HINT)
        b += 1
    n, ms = len(pk), r["col"]
    k = BAR_W * 1000 / PX / ms  # waveform columns per bar on the screen
    # each bar always covers the same stretch of the track, or the wave would flicker
    i = int(left / ms / k)
    x = int((i * k * ms - left) * PX / 1000)
    dim, lit = bl.shade(col, 150), bl.shade(col, 85)
    while x < a.W:
        c = int(i * k)
        if c >= n:
            break
        if i >= 0 and x >= 0:
            v = max(pk[c:int(c + k) + 1]) * (h // 2 - 9) // 256
            d.fill_rectangle(V(x, mid - v), V(BAR_W, 2 * v + 1), lit if x < HEAD else dim)
        x += BAR_W
        i += 1
    d.fill_rectangle(V(HEAD, y), V(2, h), FG)
    return y + h + 6


def beats(a, now, y):
    """One block per beat of the bar, the current one lit, and the time."""
    w = a.wv
    g = w["g"]
    col = a.accent()
    b = int(g.beat(now) - g.d + 1000 * g.nb)  # (never negative)
    n = g.nb
    for i in range(n):
        lit = i == b % n and now >= g.at(0) and (i == 0 or not w["r"]["q"])
        a.d.fill_rectangle(V(8 + i * 26, y), V(22, 12),
                           (FG if i == 0 else bl.shade(col, 165)) if lit else bl.shade(col, 55))
    s = int(max(0, now) / 1000)
    e = w["r"]["ms"] // 1000
    t = "%d:%02d / %d:%02d" % (s // 60, s % 60, e // 60, e % 60)
    a.t(V(a.W - 8 - len(t) * a.cw, y), t, bl.MUTED)


def words(a, now, y, on):
    w = a.wv
    p, col = w["p"], a.accent()
    if not p.rows:
        a.t(V(8, y), "No lyrics in this song yet.", bl.MUTED)
        return
    if on and w["tap"] is not None:  # tapping: the line that waits for its tap
        i = min(len(w["tap"]), len(p.rows) - 1)
        head = "Tap T as this line starts"
    else:
        i = p.at(now)
        head, k = "", i
        while not head and k >= 0:  # the section this line is in
            head = p.rows[k][0]
            k -= 1
        if i < 0:
            head = "Lyrics start at bar %d" % (int(w["g"].bar(p.start(0)) + 1000.5) - 999)
        elif p.crowded(i):
            head += "  crowded: %.0f syllables a second" % p.crowded(i)
    a.t(V(8, y), bl.fit(head, a.cols - 2), bl.shade(col, 175))
    y += a.lh + 3
    cols = a.cols - 2
    if i >= 0:
        text = p.rows[i][1]
        cs = p.sylls(i)
        cur = -1
        if w["tap"] is None or not on:
            for k, c in enumerate(cs):
                if c[2] <= now + 10:
                    cur = k
        for r in range(0, len(text), cols):
            part = text[r:r + cols]
            if cur >= 0:
                s, e = max(cs[cur][0], r), min(cs[cur][1], r + cols)
                sung = max(0, min(len(part), s - r))
                if s < e:
                    a.d.fill_rectangle(V(7 + (s - r) * a.cw, y - 2), V((e - s) * a.cw + 1, a.ch + 4), col)
                    a.t(V(8 + (s - r) * a.cw, y), text[s:e], FG)
                    if r + cols > e:
                        a.t(V(8 + (e - r) * a.cw, y), text[e:r + cols], bl.MUTED)
                elif cs[cur][0] >= r + cols:
                    sung = len(part)
                else:
                    a.t(V(8, y), part, bl.MUTED)
                if sung:
                    a.t(V(8, y), part[:sung], FG)
            else:
                a.t(V(8, y), part, FG if w["tap"] is not None else bl.MUTED)
            y += a.lh + 4
    y += 4
    for k in range(i + 1, len(p.rows)):
        name, text = p.rows[k]
        if name:
            if y + 2 * a.lh > a.bottom() - (a.lh + 6 if a.msg else 0):
                break
            a.t(V(8, y), name, bl.shade(col, 110), F_HINT)
            y += 12
        if y + a.lh > a.bottom() - (a.lh + 6 if a.msg else 0):
            break
        a.t(V(8, y), bl.fit(text, cols), bl.shade(col, 100))
        y += a.lh + 1


# ---------------------------------------------------------------- keys
def options(a):
    c = a.song["wav"]
    g = a.wv["g"]
    n = c.get("r", 1)
    h = c.get("h", 0)

    def tempo(d):
        change(a, h=max(-1, min(1, h + d)), s=0)

    def song_tempo():
        a.song["tempo"] = a.bpm = max(30, min(260, int(g.bpm() + 0.5)))
        a.wv["chg"] = True
        a.flash("Song tempo is now %d" % a.bpm)
    items = [("%d bar%s per line: change" % (n, "" if n == 1 else "s"),
              lambda: change(a, r={1: 2, 2: 4}.get(n, 1)))]
    if h < 1:
        items.append(("Double tempo (%.0f)" % (g.bpm() * 2), lambda: tempo(1)))
    if h > -1:
        items.append(("Half tempo (%.0f)" % (g.bpm() / 2), lambda: tempo(-1)))
    items += [("Grid half a beat later", lambda: change(a, n=c.get("n", 0) + int(g.per / 2))),
              ("Grid 10 ms later", lambda: change(a, n=c.get("n", 0) + 10)),
              ("Grid 10 ms earlier", lambda: change(a, n=c.get("n", 0) - 10)),
              ("Use this tempo for the song", song_tempo)]
    if c.get("m"):
        items.append(("Forget the tapped lines", lambda: change(a, m=[])))
    items += [("Listen again: accurate", lambda: choose(a, c["p"], 0)),
              ("Listen again: quick", lambda: choose(a, c["p"], 1)),
              ("Another file", lambda: browse(a, c["p"][:c["p"].rfind("/")] or "/"))]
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
            drop_file(a)
            a.song.pop("wav", None)
            leave(a)
        return
    g, on = w["g"], w["t0"] is not None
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
    elif b == BUTTON_M:  # beat 1 is one beat later
        change(a, s=(a.song["wav"].get("s", 0) + 1) % g.nb)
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


def leave(a):
    if a.wv["chg"]:
        a.save_song()
    a.wv = None
    a.back()
