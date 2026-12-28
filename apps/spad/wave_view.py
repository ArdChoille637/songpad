# What the Track screen (scr_wave.py) puts on the display. A file of its own, because
# the PicoCalc has to have room for a whole file at a time while it loads it.
#
# A redraw of the whole screen takes the PicoCalc longer than a beat of a fast song,
# and Picoware sends the screen to the display as a whole, every time. So the waveform
# is not scrolled: a page of a few bars stands still, a play line runs across it, and
# while the track plays only what has changed is drawn again: the line, the beat that
# is lit, the clock, the syllable. The page turns on a bar line.
from spad import blades as bl
from spad.ui import V, FG, BG, YELLOW, F_HINT

BAR_W = 2       # width of one waveform column
NUM_H = 10      # the band with the bar numbers, above the waveform
WAVE_H = 74     # the waveform itself


def back(a):
    """The color the screen is cleared to (Picoware's own, which a.begin() uses)."""
    try:
        return a.d.background
    except Exception:
        return BG


def page(a, t):
    """The bars that are on the screen at time t: (the first, one past the last)."""
    w = a.wv
    n = w["n"]
    bar = int(w["g"].bar(t) + 1000) - 1000
    if w["lead"] and -1 <= bar < n:  # the first page: with the short lead-in
        return -1, n
    return bar // n * n, bar // n * n + n


def build(a, first, last):
    """What a page shows, worked out once: its waveform, its bar and beat lines."""
    w = a.wv
    g, r, pk = w["g"], w["r"], w["pk"]
    t0, t1 = g.bar_at(first), g.bar_at(last)
    wd = a.W
    cols = wd // BAR_W
    ht = bytearray(cols)
    ms, n = r["col"], len(pk)
    # the track's loud moments fill the strip, however quiet the file is
    full = max(3, min(255, r.get("top", 32767) >> 7))
    most = WAVE_H // 2 - 2
    j, per = t0 / ms, (t1 - t0) / cols / ms
    for i in range(cols):
        c, e = int(j + i * per), int(j + (i + 1) * per) + 1
        if e > 0 and c < n:
            ht[i] = min(most, max(pk[max(0, c):min(n, e)]) * most // full)
    mk = bytearray(wd)  # for each pixel across: 2 = a bar starts here, 1 = a beat
    lab = []
    b = int(g.beat(t0) + 1000.5) - 1000
    was = g.where(b - 1)[2]
    while True:
        t = g.at(b)
        if t >= t1 - 1:
            break
        x = int((t - t0) * wd / (t1 - t0) + 0.5)
        bar, i, nb = g.where(b)
        if 0 <= x < wd:
            if i == 0:
                mk[x] = 2
                # (where the beats in a bar change, the bar says how many it has)
                lab.append((x, "%d: %d beats" % (bar + 1, nb) if nb != was and x < wd - 70
                            else "%d" % (bar + 1)))
            elif not r["q"]:
                mk[x] = 1
        if i == 0:
            was = nb
        b += 1
    w["pg"] = pg = {"a": first, "b": last, "t0": t0, "t1": t1, "ht": ht, "mk": mk, "lab": lab}
    return pg


def spot(a, t):
    """The waveform column that time t is in."""
    pg = a.wv["pg"]
    n = len(pg["ht"])
    return max(0, min(n - 1, int((t - pg["t0"]) * n / (pg["t1"] - pg["t0"]))))


def column(a, i, y, played, clear=True):
    """One column of the waveform, with the bar or beat line that runs through it."""
    d, pg = a.d, a.wv["pg"]
    col = a.accent()
    x = i * BAR_W
    if clear:
        d.fill_rectangle(V(x, y), V(BAR_W, WAVE_H), bl.PANEL)
    for k in range(BAR_W):
        m = pg["mk"][x + k]
        if m:
            d.fill_rectangle(V(x + k, y), V(1, WAVE_H), YELLOW if m == 2 else bl.shade(col, 75))
    v = pg["ht"][i]
    if v:
        d.fill_rectangle(V(x, y + WAVE_H // 2 - v), V(BAR_W, 2 * v + 1),
                         bl.shade(col, 85 if played else 150))


def strip(a, y, at):
    """The page: bar numbers on top, the waveform below, the play line on column `at`."""
    d, pg = a.d, a.wv["pg"]
    d.fill_rectangle(V(0, y), V(a.W, NUM_H + WAVE_H), bl.PANEL)
    for x, text in pg["lab"]:
        a.t(V(min(x + 1, a.W - len(text) * 6), y + 1), text, YELLOW, F_HINT)
    y += NUM_H
    for i in range(len(pg["ht"])):
        column(a, i, y, i < at, False)
    d.fill_rectangle(V(at * BAR_W, y), V(BAR_W, WAVE_H), FG)


def beat_now(a, now):
    """Which block of the bar is lit: (the beat or -1, beats in the bar)."""
    w = a.wv
    g = w["g"]
    _, b, n = g.where(g.beat(now))
    return (b if now >= g.at(0) and (b == 0 or not w["r"]["q"]) else -1), n


def beats(a, y, lit, n):
    """One block per beat of the bar, the current one lit."""
    col = a.accent()
    step = min(26, 200 // n)
    a.d.fill_rectangle(V(0, y), V(208, 12), back(a))
    for i in range(n):
        a.d.fill_rectangle(V(8 + i * step, y), V(step - 4, 12),
                           (FG if i == 0 else bl.shade(col, 165)) if i == lit else bl.shade(col, 55))


def clock(a, y, s):
    e = a.wv["r"]["ms"] // 1000
    t = "%d:%02d / %d:%02d" % (s // 60, s % 60, e // 60, e % 60)
    a.d.fill_rectangle(V(208, y), V(a.W - 208, 12), back(a))
    a.t(V(a.W - 8 - len(t) * a.cw, y), t, bl.MUTED)


def word_now(a, now, on):
    """(the lyric line that is sung now or -1, its syllable or -1)."""
    w = a.wv
    p = w["p"]
    if not p.rows:
        return -1, -1
    if on and w["tap"] is not None:  # tapping: the line that waits for its tap
        return min(len(w["tap"]), len(p.rows) - 1), -1
    i = p.at(now)
    cur = -1
    if i >= 0:
        for k, c in enumerate(p.sylls(i)):
            if c[2] <= now + 10:
                cur = k
    return i, cur


def low(a):
    """Where the lyrics have to end: at the hint bar, or at a message above it."""
    return a.bottom() - (a.lh + 6 if a.msg else 0)


def sung(a, y, i, cur, tapping):
    """The line that is sung now, the syllable of the moment lit. Returns the y below."""
    p, col = a.wv["p"], a.accent()
    cols = a.cols - 2
    text = p.rows[i][1]
    cs = p.sylls(i) if cur >= 0 else None
    for r in range(0, len(text), cols):
        if y + a.lh > low(a):
            break
        part = text[r:r + cols]
        a.d.fill_rectangle(V(0, y - 2), V(a.W, a.lh + 4), back(a))
        if cur >= 0:
            s, e = max(cs[cur][0], r), min(cs[cur][1], r + cols)
            done = max(0, min(len(part), s - r))
            if s < e:
                a.d.fill_rectangle(V(7 + (s - r) * a.cw, y - 2), V((e - s) * a.cw + 1, a.ch + 4), col)
                a.t(V(8 + (s - r) * a.cw, y), text[s:e], FG)
                if r + cols > e:
                    a.t(V(8 + (e - r) * a.cw, y), text[e:r + cols], bl.MUTED)
            elif cs[cur][0] >= r + cols:
                done = len(part)
            else:
                a.t(V(8, y), part, bl.MUTED)
            if done:
                a.t(V(8, y), part[:done], FG)
        else:
            a.t(V(8, y), part, FG if tapping else bl.MUTED)
        y += a.lh + 4
    return y


def words(a, y, i, cur, on):
    """The lyrics from line i on, below y (which is cleared first)."""
    w = a.wv
    p, col = w["p"], a.accent()
    a.d.fill_rectangle(V(0, y), V(a.W, low(a) - y), back(a))
    if not p.rows:
        a.t(V(8, y), "No lyrics in this song yet.", bl.MUTED)
        return
    tapping = on and w["tap"] is not None
    if tapping:
        head = "Tap T as this line starts"
    else:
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
    if i >= 0:
        y = sung(a, y, i, cur, tapping)
    y += 4
    for k in range(i + 1, len(p.rows)):
        name, text = p.rows[k]
        if name:
            if y + 2 * a.lh > low(a):
                break
            a.t(V(8, y), name, bl.shade(col, 110), F_HINT)
            y += 12
        if y + a.lh > low(a):
            break
        a.t(V(8, y), bl.fit(text, a.cols - 2), bl.shade(col, 100))
        y += a.lh + 1


def bar_screen(a, title, hint, pct):
    """A progress bar: listening, or making the copy to play."""
    a.begin(title, hint)
    y, wd = a.H // 2 - 14, a.W - 40
    a.d.fill_rectangle(V(20, y), V(wd, 16), bl.shade(a.accent(), 40))
    a.d.fill_rectangle(V(20, y), V(max(2, wd * pct // 100), 16), a.accent())
    t = "%d%%" % pct
    a.t(V((a.W - len(t) * a.cw) // 2, y + 24), t, FG)
    a.end()


def draw(a):
    w = a.wv
    soft, w["soft"] = w.get("soft"), False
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
        w["pct"] = w["l"].pct
        bar_screen(a, "Listening", "Back stop", w["pct"])
        return
    if w["m"] == "copy":
        w["pct"] = w["c"].pct
        bar_screen(a, "Making a copy to play", "Back: play the file as it is", w["pct"])
        return
    on = w["t0"] is not None
    g, s = w["g"], w.get("scr")
    t = a.now()
    # drawn for the moment it will be seen: a redraw from now
    now = float(a.since(w["t0"])) if on else w["at"]
    if on:
        now = min(now + (w.get("lag", 30) if soft and s else w.get("slow", 150)),
                  float(w["r"]["ms"]))
    first, last = page(a, now)
    y = a.body_top + 2
    if not (soft and s and not a.pop and s["a"] == first and s["msg"] == a.msg
            and s["part"] == g.part(g.beat(now)) and spot(a, now) >= s["c"]):
        # ---- everything
        if on and w["tap"] is not None:
            hint = "T start of the next line  Space done"
        elif on:
            hint = "Space stop  M move beat 1  Back"
        else:
            hint = "Space play  T tap  L/R bar  B lyrics here  O more"
        if not w["pg"] or w["pg"]["a"] != first:
            build(a, first, last)
        a.begin(a.song["title"], hint, "%.1f bpm" % g.bpm(now))
        c = spot(a, now)
        strip(a, y, c)
        lit = beat_now(a, now)
        sec = int(max(0, now) / 1000)
        wn = word_now(a, now, on)
        beats(a, y + NUM_H + WAVE_H + 6, lit[0], lit[1])
        clock(a, y + NUM_H + WAVE_H + 6, sec)
        words(a, y + NUM_H + WAVE_H + 32, wn[0], wn[1], on)
        shown = a.pop is None
        a.end()
        w["scr"] = {"a": first, "c": c, "lit": lit, "sec": sec, "wn": wn, "msg": a.msg,
                    "part": g.part(g.beat(now))} if shown else None
        if on:
            w["slow"] = a.since(t)
        return
    # ---- only what has changed since the last redraw
    new = False
    c = spot(a, now)
    if c != s["c"]:
        for i in range(s["c"], c):
            column(a, i, y + NUM_H, True)
        a.d.fill_rectangle(V(c * BAR_W, y + NUM_H), V(BAR_W, WAVE_H), FG)
        s["c"] = c
        new = True
    lit = beat_now(a, now)
    if lit != s["lit"]:
        beats(a, y + NUM_H + WAVE_H + 6, lit[0], lit[1])
        s["lit"] = lit
        new = True
    sec = int(max(0, now) / 1000)
    if sec != s["sec"]:
        clock(a, y + NUM_H + WAVE_H + 6, sec)
        s["sec"] = sec
        new = True
    wn = word_now(a, now, on)
    if wn != s["wn"]:
        if wn[0] != s["wn"][0] or wn[0] < 0:
            words(a, y + NUM_H + WAVE_H + 32, wn[0], wn[1], on)
        else:
            sung(a, y + NUM_H + WAVE_H + 32 + a.lh + 3, wn[0], wn[1], False)
        s["wn"] = wn
        new = True
    if new:
        a.d.swap()
        w["lag"] = (w.get("lag", 30) * 3 + a.since(t)) // 4
    a.dirty = False
