# A backup as QR codes, for a phone: the backup file (a song pack of everything, see
# scr_pack.py) is cut into parts of text (armor.py), and each part is one code. The
# phone's camera reads a code as text; kept in a note, all of the text is the backup.
#
# How much a code holds depends on how small its squares are. Three sizes: a phone
# reads large squares more easily, small ones mean fewer codes.
from picoware.system.buttons import (
    BUTTON_UP, BUTTON_DOWN, BUTTON_LEFT, BUTTON_RIGHT, BUTTON_BACK, BUTTON_S,
)
from spad import armor, qr
from spad import blades as bl
from spad.ui import V, FG, BG, SELECT, F_HINT

WITH = ("qr", "armor")
# (version of the code, pixels to a square, what it is called): 93, 145 and 65 squares
# wide, each with the 4 light squares around it that a reader needs
SIZES = ((19, 3, "middle"), (32, 2, "small"), (12, 4, "large"))


def enter(a):
    q = a.qr
    a.drop("pack")  # (the packs screen wrote the backup: its files are not needed now)
    st = a.vm.storage
    q["size"] = n = st.size(q["path"])
    if n < 64:
        raise ValueError("no backup")
    q["which"] = armor.ident(bytes(st.read(q["path"], "rb", n - 3, 3)))
    q["locked"] = bytes(st.read(q["path"], "rb", 4, 1)) == b"\x01"
    q["i"] = 0
    sized(a)


def sized(a):
    """Another size of squares: other parts, so it starts again at the first page."""
    q = a.qr
    q["per"] = armor.room(qr.capacity(SIZES[q["i"]][0]))
    q["n"] = armor.count(q["size"], q["per"])
    q["k"], q["code"] = 0, None  # k = the code on the screen, 0 = the first page
    a.dirty = True


def leave(a):
    a.qr = None
    a.back()


def build(a):
    q = a.qr
    at = (q["k"] - 1) * q["per"]
    data = bytes(a.vm.storage.read(q["path"], "rb", at, min(q["per"], q["size"] - at)))
    if not data:
        raise OSError("the backup cannot be read")
    q["code"] = qr.make(armor.part(data, q["which"], q["k"], q["n"]), SIZES[q["i"]][0])


def note(a, text):
    """One line under the code, dark on light like the code itself."""
    d = a.d
    d.fill_rectangle(V(0, a.H - 11), V(a.W, 11), FG)
    hcw = a.W // a.hcols
    a.t(V((a.W - len(text) * hcw) // 2, a.H - 10), text, BG, F_HINT)


def draw(a):
    q = a.qr
    if not q["k"]:
        a.begin("Backup as QR codes", "Enter start  S squares  Back")
        y = a.body_top + 6
        for text, col in (
                ("%d code%s with %s squares (S changes that: smaller squares, fewer codes)."
                 % (q["n"], "" if q["n"] == 1 else "s", SIZES[q["i"]][2]), FG),
                ("Point the phone's camera at each code and keep the text it reads, "
                 "all of it in one note, in any order.", FG),
                ("To restore, put that text in a .txt file on the card and open it "
                 "under Packs + backup.", bl.MUTED),
                ("It is encrypted: restoring needs your song key." if q["locked"]
                 else "It is not encrypted: anyone can read it.", bl.MUTED)):
            for part in bl.wrap(text, a.cols - 4):
                a.t(V(12, y), part, col)
                y += a.lh
            y += 8
        a.end()
        return
    d = a.d
    if q["code"] is None:
        try:
            build(a)
        except Exception as e:
            print("[SongPad] code:", type(e).__name__, e)
            q["k"] = 0
            a.flash("Not enough memory" if isinstance(e, MemoryError) else "Could not make that code")
            return
    n, stride, rows = q["code"]
    px = SIZES[q["i"]][1]
    x0, y0 = (a.W - n * px) // 2, (a.H - 12 - n * px) // 2
    d.fill_rectangle(V(0, 0), V(a.W, a.H), FG)
    fill = d.fill_rectangle
    for y in range(n):
        base, x = y * stride, 0
        while x < n:
            if not rows[base + (x >> 3)] >> (x & 7):  # nothing dark in the rest of this byte
                x = (x | 7) + 1
                continue
            if not (rows[base + (x >> 3)] >> (x & 7)) & 1:
                x += 1
                continue
            s = x
            while x < n and (rows[base + (x >> 3)] >> (x & 7)) & 1:
                x += 1
            fill(V(x0 + s * px, y0 + y * px), V((x - s) * px, px), BG)
    note(a, "%d of %d    Enter next   Back" % (q["k"], q["n"]))
    d.swap()
    a.dirty = False


def show(a, k):
    """Go to code k. Making it takes a moment: say so under the code that is there."""
    q = a.qr
    if k:
        note(a, "Making code %d of %d ..." % (k, q["n"]))
        a.d.swap()
    q["k"], q["code"] = k, None
    a.dirty = True


def key(a, b):
    q = a.qr
    if b == BUTTON_BACK:
        if q["k"]:
            show(a, 0)
        else:
            leave(a)
    elif b in SELECT or b in (BUTTON_RIGHT, BUTTON_DOWN):
        if q["k"] < q["n"]:
            show(a, q["k"] + 1)
        else:
            show(a, 0)
            a.flash("That was the last code")
    elif b in (BUTTON_LEFT, BUTTON_UP):
        if q["k"] > 1:
            show(a, q["k"] - 1)
    elif b == BUTTON_S:
        q["i"] = (q["i"] + 1) % len(SIZES)
        sized(a)
