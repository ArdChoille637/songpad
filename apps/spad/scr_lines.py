# Lyrics editor: one section's lines with chords above the words.
from picoware.system.buttons import (
    BUTTON_UP, BUTTON_DOWN, BUTTON_LEFT, BUTTON_RIGHT, BUTTON_BACK, BUTTON_SPACE,
    BUTTON_N, BUTTON_D, BUTTON_S, BUTTON_O, BUTTON_H, BUTTON_R, BUTTON_T,
)
from spad import theory, fmt, sylls
from spad import blades as bl
from spad.ui import V, FG, YELLOW, GREEN, F_HINT, SELECT, DIGITS


def chords_now(a):
    s = a.song
    return theory.diatonic(s["key"], s["mode"], a.sevenths)


def draw(a):
    sc, d = a.sec, a.d
    lines = sc["lines"]
    a.begin("%s  %s %s" % (sc["label"], a.song["key"], a.song["mode"]),
            "1-7 chord  Ent text  Spc opts  R rhymes  T similar",
            "line %d/%d" % (a.line + 1, len(lines)))
    ch = chords_now(a)
    # the keys 1-7 and the chord each of them drops
    cell, hw = (a.W - 8) // 7, a.W // a.hcols
    for i, c in enumerate(ch):
        x = 4 + i * cell
        d.fill_rectangle(V(x, a.body_top - 2), V(cell - 2, a.lh + 3), bl.shade(a.accent(), 40))
        a.t(V(x + 3, a.body_top + 3), "%d" % (i + 1), bl.MUTED, F_HINT)
        a.t(V(x + 5 + hw, a.body_top), c.replace("dim", "o")[: (cell - 7 - hw) // a.cw], FG)
    y = a.body_top + a.lh + 10
    rows = a.body_rows(y, a.lh * 2 + 2)
    first = max(0, min(a.line - rows // 2, len(lines) - rows))
    hi = bl.shade(a.accent(), 55)
    for i in range(first, min(len(lines), first + rows)):
        ln = lines[i]
        sel = i == a.line
        if sel:
            d.fill_rectangle(V(0, y - 1), V(a.W, a.lh * 2), hi)
        # a line longer than the screen slides along with the cursor
        w = a.cols - 2
        off = max(0, a.col - w + 1) if sel else 0
        crow, text = fmt.chord_row(ln)[off:], ln["t"][off:]
        a.t(V(6, y), crow[: a.cols - 8], YELLOW)
        a.t(V(6, y + a.lh), text[:w] if sel else bl.fit(text, w), FG)
        n = "%d syl" % sylls.line_syllables(ln["t"])
        a.t(V(a.W - 6 - len(n) * hw, y + 2), n, FG if sel else bl.MUTED, F_HINT)
        if sel:
            cx = 6 + (a.col - off) * a.cw
            d.fill_rectangle(V(cx, y + a.lh * 2 - 3), V(a.cw, 2), GREEN)
        y += a.lh * 2 + 2
    a.end()


def edit_text(a):
    ln = a.sec["lines"][a.line]

    def done(t):
        ln["t"] = t
        ln["c"] = [c for c in ln["c"] if c[0] <= len(t)]
        a.col = min(a.col, len(t))
    a.ask("Line %d" % (a.line + 1), ln["t"], done, 80,
          a.sec["lines"][a.line - 1]["t"] if a.line else "")


def options(a):
    lines = a.sec["lines"]
    i = a.line

    def ins():
        lines.insert(i + 1, {"t": "", "c": []})
        a.line, a.col = i + 1, 0
        a.touch()

    def dup():
        lines.insert(i + 1, {"t": lines[i]["t"], "c": [list(c) for c in lines[i]["c"]]})
        a.line = i + 1
        a.touch()

    def mv(d):
        j = i + d
        if 0 <= j < len(lines):
            lines[i], lines[j] = lines[j], lines[i]
            a.line = j
            a.touch()

    def clr():
        lines[i]["c"] = []
        a.touch()

    def rm():
        if len(lines) > 1:
            lines.pop(i)
            a.line = min(i, len(lines) - 1)
            a.touch()
        else:
            a.flash("A section keeps at least one line")
    a.popup("Line %d" % (i + 1), [
        ("Edit text", lambda: edit_text(a)), ("New line below", ins), ("Duplicate line", dup),
        ("Move up", lambda: mv(-1)), ("Move down", lambda: mv(1)),
        ("Clear chords", clr), ("Delete line", rm),
        ("Find a rhyme", lambda: look(a, "r")), ("Find another word", lambda: look(a, "t"))])


def look(a, view):
    """Rhymes for this line ("r"), or words like the one at the cursor ("t")."""
    a.rline, a.rview = True, view
    a.go("rhyme")


def hear(a):
    """Strum the chord at the cursor, or the nearest one before it on this line."""
    best = None
    for off, ch in sorted(a.sec["lines"][a.line]["c"]):
        if off <= a.col or best is None:
            best = ch
    if not best:
        a.flash("No chord on this line yet")
        return
    from spad import shapes
    fr = shapes.shape(best)
    if not fr or not a.strum(fr):
        a.flash("Cannot play %s here" % best)


def key(a, b):
    lines = a.sec["lines"]
    ln = lines[a.line]
    if b == BUTTON_UP and a.line > 0:
        a.line -= 1
    elif b == BUTTON_DOWN and a.line < len(lines) - 1:
        a.line += 1
    elif b == BUTTON_LEFT:
        a.col = max(0, a.col - 1)
    elif b == BUTTON_RIGHT:
        a.col = min(len(ln["t"]), a.col + 1)
    elif b in DIGITS:
        k = DIGITS[b]
        ln["c"] = [c for c in ln["c"] if c[0] != a.col]
        if 1 <= k <= 7:
            ln["c"].append([a.col, chords_now(a)[k - 1]])
            ln["c"].sort()
    elif b == BUTTON_S:
        a.sevenths = not a.sevenths
    elif b in SELECT:
        edit_text(a)
    elif b in (BUTTON_SPACE, BUTTON_O):
        options(a)
    elif b == BUTTON_H:
        hear(a)
    elif b in (BUTTON_R, BUTTON_T):
        look(a, "r" if b == BUTTON_R else "t")
        return
    elif b == BUTTON_N:
        lines.insert(a.line + 1, {"t": "", "c": []})
        a.line += 1
        a.col = 0
    elif b == BUTTON_D and len(lines) > 1:
        lines.pop(a.line)
        a.line = min(a.line, len(lines) - 1)
    elif b == BUTTON_BACK:
        a.flush(True, "edited lyrics")
        a.back()
        return
    a.col = min(a.col, len(lines[a.line]["t"]))
