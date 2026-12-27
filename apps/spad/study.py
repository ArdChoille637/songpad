# The app side of the song study (muse.py), shared by the Themes and Rhymes screens:
# the word banks, the progress bar, and the saved result. Nothing here needs a network.
from spad import muse, words
from spad import blades as bl
from spad.ui import V, FG

SLICE = 60   # ms of reading per tick, so Back always answers quickly


def lexicon(a):
    if a.lexi is None:
        a.lexi = words.Lexicon(a.vm.storage)
    return a.lexi


def load(a, fresh=False):
    """The song's saved study. fresh=True: only if the song has not changed since."""
    if a.muse is None and a.song:
        got = a.store.load_muse(a.song["id"])
        if got and got.get("v") == muse.VERSION:
            a.muse = got
    if fresh and a.muse and a.muse.get("sig") != muse.signature(a.song, a.secs):
        a.muse = None


def begin(a):
    """Start reading the song, unless its saved study will do."""
    if a.muse is None and a.song:
        a.study = muse.Study(a.song, a.secs, lexicon(a))
        a.spct = -1
    a.dirty = True


def tick(a):
    """A slice of the work. The screen is only redrawn when the bar has moved a bit."""
    s = a.study
    if not s or a.spct < 0:  # first put the empty bar on the screen
        return
    t0 = a.now()
    try:
        done = s.step()
        while not done and a.since(t0) < SLICE:
            done = s.step()
    except Exception as e:
        print("[SongPad] study:", type(e).__name__, e)
        a.study = None
        a.flash("Word banks not found on the card" if isinstance(e, OSError)
                else "Could not read the song")
        return
    if done:
        a.muse, a.study = s.result, None
        a.store.save_muse(a.song["id"], a.muse)
        a.dirty = True
    elif s.pct >= a.spct + 5:
        a.dirty = True


def draw(a):
    """Nothing but the progress bar."""
    d, col = a.d, a.accent()
    p = a.spct = a.study.pct
    a.begin("Reading the song", "Back stop")
    y, w = a.H // 2 - 14, a.W - 40
    d.fill_rectangle(V(20, y), V(w, 16), bl.shade(col, 40))
    d.fill_rectangle(V(20, y), V(max(2, w * p // 100), 16), col)
    t = "%d%%" % p
    a.t(V((a.W - len(t) * a.cw) // 2, y + 24), t, FG)
    a.end()
