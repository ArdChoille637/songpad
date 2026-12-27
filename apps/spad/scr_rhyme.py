# Rhymes and other words for a lyric line (R and T in the lyrics), or for any word (Tools).
from picoware.system.buttons import (
    BUTTON_UP, BUTTON_DOWN, BUTTON_LEFT, BUTTON_RIGHT, BUTTON_BACK,
    BUTTON_R, BUTTON_T, BUTTON_W, BUTTON_P, BUTTON_SPACE,
)
from spad import muse, words, study
from spad import blades as bl
from spad.ui import V, FG, HI, SELECT

KIND = {"n": "noun", "v": "verb", "a": "adj", "r": "adverb", "~": "related", "!": "opposite"}
HOW = ("", "near", "ending")


def enter(a):
    a.rlist = None     # rows of the open view: [(word, note)]
    a.rwith = None     # the line we rhyme with
    a.rleft = 0        # syllables free for the new last word (0 = not known)
    a.rcount = ""      # "6/8": syllables in the line now / wanted
    a.rrep = False     # the new word takes the place of the line's last word
    if a.rline:
        ln = a.sec["lines"][a.line]
        if a.rview == "t":
            at = muse.word_at(ln["t"], a.col)
            a.rword = words.clean(ln["t"][at[0]:at[1]]) if at else ""
        else:
            a.rword = ""
        study.load(a)
        if a.rview == "r" and a.muse is None:
            study.begin(a)  # the first time in a song: read it, behind the progress bar


def tick(a):
    study.tick(a)


def aim(a):
    """Which word to rhyme with, and how many syllables are free, for the line we are on."""
    lx, sec, i = study.lexicon(a), a.sec, a.line
    lines = sec["lines"]
    if a.rwith is None:
        a.rwith = muse.partner(sec, i, a.muse, lx)
    j = a.rwith
    a.rword = muse.last_word(lines[i if j is None else j]["t"])
    want, now = muse.room(sec, i, j, a.muse, lx)
    a.rcount = "%d/%d syll" % (now, want) if want else "%d syll" % now
    left = want - now
    mine = muse.last_word(lines[i]["t"])
    # a line that is full already (or that rhymes with itself) gets its last word replaced
    a.rrep = bool(mine) and (j is None or bool(want) and left < 1)
    if a.rrep and want:
        left += lx.sound(mine)[0]
    a.rleft = max(1, left) if want else 0


def fill(a):
    a.sel = a.scroll = 0
    out = []
    try:
        lx = study.lexicon(a)
        if a.rview == "t":
            out = [(w, KIND.get(k, "")) for w, k in lx.similar(a.rword)] if a.rword else []
        else:
            used = ()
            if a.rline:
                if a.rcount == "":
                    aim(a)
                used = muse.ends_used(a.secs)
            if a.rword:
                for w, n, t, how in muse.suggest(a.rword, lx, a.muse if a.rline else None, a.rleft, used):
                    note = (muse.THEMES[t][0] + "  " if t else "") + (HOW[how] + "  " if how else "")
                    out.append((w, note + str(n)))
    except Exception as e:
        print("[SongPad] words:", type(e).__name__, e)
        a.flash("Word banks not found on the card" if isinstance(e, OSError) else "Could not look that up")
    a.rlist = out


def draw(a):
    if a.study:
        study.draw(a)
        return
    if a.rlist is None:
        fill(a)
    th = a.rview == "t"
    if a.rline:
        hint = "Ent use  T similar  W word" if not th else "Ent use  R rhymes  W word"
        hint += "  P line  L/R page" if not th else "  L/R page"
    else:
        hint = "Ent look up  R rhymes  T similar  W word  L/R page"
    a.begin(("Like " if th else "Rhymes ") + a.rword, hint, a.rcount if not th else "")
    y = a.body_top
    if a.rline:
        t = a.sec["lines"][a.line]["t"]
        a.t(V(6, y), (t or "(empty line)")[-(a.cols - 2):], HI)
        y += a.lh + 4
    if a.rlist:
        a.list_view(["%s\t%s" % r for r in a.rlist], y, False)
    elif a.rword:
        a.t(V(8, y + 4), "Nothing found for \"%s\"." % a.rword, FG)
    else:
        a.t(V(8, y + 4), "Press W and type a word.", FG)
        if a.rline:
            a.t(V(8, y + 4 + a.lh), "(No line above has words yet.)", bl.MUTED)
    a.end()


def other_word(a):
    def done(t):
        ws = words.words_in(t)
        if ws:
            a.rword = ws[-1]
            a.rcount = a.rcount or " "  # keep this word: do not aim again
            a.rlist = None
    a.ask("Word to look up", a.rword, done, 24)


def use(a):
    w = a.rlist[a.sel][0]
    if not a.rline:
        a.rword, a.rlist = w, None
        return
    ln = a.sec["lines"][a.line]
    if a.rview == "t":
        at = muse.word_at(ln["t"], a.col)
        if at:
            muse.put(ln, at[0], at[1], w)
        else:
            muse.end_with(ln, w, False)
    else:
        muse.end_with(ln, w, a.rrep)
    a.touch()
    a.back()


def key(a, b):
    if b == BUTTON_BACK:
        a.study = None
        a.back()
        return
    if a.study:
        return
    n = len(a.rlist or ())
    page = max(1, a.body_rows(a.body_top + a.lh + 4, a.lh + 4) - 1)
    if b == BUTTON_UP and n:
        a.sel = (a.sel - 1) % n
    elif b == BUTTON_DOWN and n:
        a.sel = (a.sel + 1) % n
    elif b == BUTTON_LEFT:
        a.sel = max(0, a.sel - page)
    elif b == BUTTON_RIGHT and n:
        a.sel = min(n - 1, a.sel + page)
    elif b in (BUTTON_R, BUTTON_T):
        a.rview = "r" if b == BUTTON_R else "t"
        if a.rline:
            enter(a)  # in a line each view has its own word: the rhyme's, or the cursor's
        a.rlist = None
    elif b == BUTTON_W:
        other_word(a)
    elif b == BUTTON_P and a.rline and a.rview == "r":
        lines = a.sec["lines"]
        for k in range(1, len(lines) + 1):  # the next line up that has words, round and round
            j = ((a.line if a.rwith is None else a.rwith) - k) % len(lines)
            if j != a.line and muse.last_word(lines[j]["t"]):
                a.rwith, a.rcount, a.rlist = j, "", None
                break
    elif (b in SELECT or b == BUTTON_SPACE) and n:
        use(a)
