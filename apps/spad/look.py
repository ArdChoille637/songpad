# Drawing shared by the app core and its screens: key hints, rows with a value on the
# right, the text prompt, tiles and big numbers. All of it is flat rectangles and text,
# which is what the PicoCalc's screen draws fastest.
from spad import blades as bl
from spad import sylls
from spad.ui import V, FG, F_HINT, F_BIG

# The seven segments of a big digit: a top, b c right side, d bottom, e f left side, g middle
_SEG = (63, 6, 91, 79, 102, 109, 125, 7, 127, 111)


def hints(a, x, y, text):
    """'Enter open  Space options': the key in white, what it does in grey."""
    cw = a.W // a.hcols
    for part in text.split("  "):
        part = part.strip()
        if not part:
            continue
        k = part.find(" ")
        head = part if k < 0 else part[:k]
        if head[0] == "(":  # a remark, not a key
            head = ""
        if head:
            a.t(V(x, y), head, FG, F_HINT)
        if len(part) > len(head):
            a.t(V(x + len(head) * cw, y), part[len(head):], bl.MUTED, F_HINT)
        x += (len(part) + 2) * cw


def switch(a, x, y, on, col):
    """An on/off switch, 24 x 12."""
    d = a.d
    d.fill_rectangle(V(x, y), V(24, 12), col if on else bl.BAR)
    d.fill_rectangle(V(x + (13 if on else 1), y + 1), V(10, 10), FG if on else bl.MUTED)


def value(a, right, y, text, sel, hi, room):
    """The value of a settings row, ending at x = right. Returns its width."""
    if text in ("On", "Off"):
        switch(a, right - 24, y, text == "On", bl.shade(hi, 150) if not sel else bl.shade(hi, 55))
        return 24
    text = bl.fit(text, room)
    w = len(text) * a.cw
    a.t(V(right - w, y), text, FG if sel else bl.MUTED if text == ">" else bl.shade(hi, 165))
    return w


def tile(a, x, y, w, h, key, label, val, on=False):
    """A labelled value with the key that changes it in the corner."""
    d, col, hw = a.d, a.accent(), a.W // a.hcols
    d.fill_rectangle(V(x, y), V(w, h), bl.shade(col, 40))
    d.fill_rectangle(V(x, y), V(w, 2), col if on else bl.shade(col, 75))
    a.t(V(x + 6, y + 7), label, bl.MUTED, F_HINT)
    a.t(V(x + w - 6 - len(key) * hw, y + 7), key, FG, F_HINT)
    a.t(V(x + 6, y + h - a.ch - 5), bl.fit(val, (w - 8) // a.cw), FG)


def number(a, n, cx, y, w=34, h=58, t=7):
    """A big number, centered on cx, drawn from seven bars per digit."""
    s = "%d" % n
    gap = 12
    x = cx - (len(s) * (w + gap) - gap) // 2
    m = (h - t) // 2
    for ch in s:
        g = _SEG[ord(ch) - 48]
        for k, (sx, sy, sw, sh) in enumerate((
                (0, 0, w, t), (w - t, 0, t, m + t), (w - t, m, t, h - m), (0, h - t, w, t),
                (0, m, t, h - m), (0, 0, t, m + t), (0, m, w, t))):
            if g >> k & 1:
                a.d.fill_rectangle(V(x + sx, y + sy), V(sw, sh), FG)
        x += w + gap


def prompt(a):
    """SongPad's own text prompt. Picoware's text screen still reads the keys (it knows
    every key of every board); only its picture is replaced."""
    kb, d, col = a.vm.keyboard, a.d, a.accent()
    text = kb.response
    pos = min(getattr(kb, "text_cursor_position", len(text)), len(text))
    try:
        sug = list(kb._auto_complete_suggestions())[:4]
    except Exception:
        sug = []
    cap = "%d/%d" % (len(text), a.ask_max) if a.ask_max else "%d" % len(text)
    prev = a.ask_prev
    if prev is False:  # a passphrase: only the character typed last can be read
        prev, sug, text = None, [], "*" * (len(text) - 1) + text[-1:]
    d.erase()
    a.header(0, a.W, a.ask_title, col, cap)
    a.hintbar("Enter " + ("done" if a.ask_prev is False else "save") + "  L/R move"
              + ("  Down pick a word" if sug else "") + "  Back cancel")
    x, y = 10, a.body_top + 6
    if prev:
        a.t(V(x, y), bl.fit(prev, a.cols - 3), bl.MUTED)
        y += a.lh + 6
    cols = (a.W - 2 * x - 12) // a.cw
    rows = max(2, len(text) // cols + 1)
    h = rows * (a.lh + 2) + 12
    d.fill_rectangle(V(x - 2, y - 2), V(a.W - 2 * x + 4, h + 4), col)
    d.fill_rectangle(V(x, y), V(a.W - 2 * x, h), bl.PANEL)
    for r in range(rows):
        a.t(V(x + 6, y + 6 + r * (a.lh + 2)), text[r * cols:(r + 1) * cols], FG)
    cy, cx = pos // cols, pos % cols
    d.fill_rectangle(V(x + 6 + cx * a.cw - 1, y + 5 + cy * (a.lh + 2)), V(2, a.ch + 2), bl.shade(col, 165))
    y += h + 10
    if prev is not None:  # a lyric line: how long it is, next to the line above
        n = sylls.line_syllables(text)
        a.t(V(x, y), "%d" % n, FG, F_BIG)
        lx = x + len("%d" % n) * a.bcw + 6
        a.t(V(lx, y + 3), "syllable" + ("" if n == 1 else "s"), bl.MUTED)
        if prev:
            m = sylls.line_syllables(prev)
            note = "line above %d" % m
            a.t(V(a.W - x - len(note) * a.cw, y + 3), note, FG if n == m else bl.MUTED)
        y += a.blh + 8
    at = getattr(kb, "selected_suggestion_index", -1)
    for i, w in enumerate(sug):
        if i == at:
            a.sel_bar(x, y, a.W - 2 * x, a.lh + 3, col)
        a.t(V(x + 9, y + 2), bl.fit(w, cols), FG if i == at else bl.MUTED)
        y += a.lh + 4
    d.swap()
