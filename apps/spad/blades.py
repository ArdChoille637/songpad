# Xbox 360 "blades" menu geometry + colors. Pure Python (no Picoware imports) so
# host unit tests can check it. The active blade is drawn wide; every other blade
# is a narrow colored spine, stacked on the left (before it) or right (after it).

SPINE = 18  # spine width in px


def rgb(r, g, b):
    """24-bit color -> RGB565 int (what Picoware's draw calls take)."""
    return ((r & 0xF8) << 8) | ((g & 0xFC) << 3) | (b >> 3)


GREEN = rgb(60, 150, 40)
ORANGE = rgb(215, 110, 20)
BLUE = rgb(30, 90, 190)
PURPLE = rgb(120, 60, 170)
GREY = rgb(90, 90, 100)
TEAL = rgb(20, 130, 130)
PANEL = rgb(18, 18, 24)    # body background of the active blade
EDGE = rgb(0, 0, 0)        # line between spines


def layout(n, active, width, spine=SPINE):
    """Return [(blade_index, x, w)] left-to-right for n blades with `active` open."""
    if n <= 0:
        return []
    active = max(0, min(active, n - 1))
    aw = width - (n - 1) * spine
    out = []
    x = 0
    for i in range(n):
        w = aw if i == active else spine
        out.append((i, x, w))
        x += w
    return out


def move(active, delta, n):
    """Next blade index; stops at the ends (no wrap), like the 360 dashboard."""
    if n <= 0:
        return 0
    return max(0, min(n - 1, active + delta))


def scroll_for(sel, scroll, rows):
    """Keep sel inside a window of `rows` rows starting at scroll."""
    if sel < scroll:
        return sel
    if sel >= scroll + rows:
        return sel - rows + 1
    return scroll


def wrap(text, cols):
    """Word-wrap text into lines of at most cols chars (no str.ljust etc: MicroPython)."""
    out = []
    for para in text.split("\n"):
        line = ""
        for w in para.split(" "):
            while len(w) > cols:
                if line:
                    out.append(line)
                    line = ""
                out.append(w[:cols])
                w = w[cols:]
            if not line:
                line = w
            elif len(line) + 1 + len(w) <= cols:
                line += " " + w
            else:
                out.append(line)
                line = w
        out.append(line)
    return out
