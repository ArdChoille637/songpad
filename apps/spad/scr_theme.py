# Themes: reads the whole song offline behind a progress bar, then shows what it is about.
from picoware.system.buttons import BUTTON_BACK, BUTTON_R
from spad import muse, study
from spad import blades as bl
from spad.ui import V, FG, F_BIG, F_HINT, HI


def enter(a):
    study.load(a, True)
    study.begin(a)


def tick(a):
    study.tick(a)


def draw(a):
    if a.study:
        study.draw(a)
        return
    a.begin("Themes", "R read the song again   Back done")
    y = a.body_top + 4
    r = a.muse
    d, col = a.d, a.accent()
    if not r:
        a.t(V(8, y), "The word banks are not on the card.", FG)
        a.t(V(8, y + a.lh), "Install SongPad again to add them.", bl.MUTED)
        a.end()
        return
    if not r["th"]:
        a.t(V(8, y), "Not enough words yet to tell.", FG)
        a.t(V(8, y + a.lh), "Write a few more lines, then try again.", bl.MUTED)
        y += a.lh * 2 + 8
    for t, p in r["th"]:
        a.t(V(8, y), muse.THEMES[t][0], FG, F_BIG)
        x = 8 + 11 * a.bcw
        w = a.W - x - 12
        d.fill_rectangle(V(x, y + 4), V(w, 10), bl.shade(col, 40))
        d.fill_rectangle(V(x, y + 4), V(max(2, w * p // r["th"][0][1]), 10), col)
        y += a.blh
    y += 6
    a.t(V(8, y), "Mood: " + muse.mood_name(r["mood"]), HI)
    y += a.lh
    a.t(V(8, y), "(from chords, %s key, %d bpm)" % (a.song["mode"], a.song["tempo"]), bl.MUTED, F_HINT)
    y += a.lh + 4
    for kind in sorted(r["shape"]):
        if y + a.lh * 2 > a.bottom():
            break
        letters, lens = r["shape"][kind][:2]
        a.t(V(8, y), ("%s: %s" % (kind, letters))[: a.cols - 2], FG)
        a.t(V(8, y + a.lh), ("syllables " + " ".join(str(n) for n in lens))[: a.cols - 2], bl.MUTED)
        y += a.lh * 2 + 2
    a.end()


def key(a, b):
    if b == BUTTON_BACK:
        a.study = None
        a.back()
    elif b == BUTTON_R and not a.study:
        a.muse = None
        study.begin(a)
