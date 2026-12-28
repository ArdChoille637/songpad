# What a section and a tab must look like for the rest of SongPad to count on them.
# Both a file on the card (a power loss can cut it short, and people edit it by hand)
# and a song pack (it comes from someone else) pass through here. What is of the wrong
# kind is put right or left out, and nothing here raises. Pure logic.
from spad import tabs
from spad.fmt import SECTION_TYPES

CELLS = "-xoXOgfd@#"     # what a step of a drum tab can hold
FRETS = "0123456789hp/\\br~x"


def text(v, most, default=""):
    """A string without control characters, no longer than `most`."""
    if not isinstance(v, str):
        return default
    return "".join(c for c in v if c >= " " and c != "\x7f")[:most] or default


def whole(v, lo, hi, default):
    return v if type(v) is int and lo <= v <= hi else default


def section(o, most=200, wide=200):
    """A section with its lines and their chords, or None. `most` lines are kept, of
    `wide` characters: a pack is held to what the editor makes, a file on the card
    gets more room, so that nothing a person wrote there is cut."""
    if not isinstance(o, dict) or not isinstance(o.get("lines"), list):
        return None
    lines = []
    for ln in o["lines"][:most]:
        if not isinstance(ln, dict):
            continue
        t, cs = text(ln.get("t"), wide), []
        for c in ln.get("c") if isinstance(ln.get("c"), list) else ():
            if (isinstance(c, list) and len(c) == 2 and type(c[0]) is int and 0 <= c[0] <= wide
                    and isinstance(c[1], str) and len(c[1]) <= 12 and text(c[1], 12)
                    and len(cs) < 40):
                cs.append([c[0], text(c[1], 12)])
        cs.sort()
        lines.append({"t": t, "c": cs})
    typ = o.get("type") if o.get("type") in SECTION_TYPES else "verse"
    return {"id": o.get("id"), "type": typ, "lines": lines or [{"t": "", "c": []}],
            "label": text(o.get("label"), 40, typ[:1].upper() + typ[1:])}


def tab(o, most=100, cell=8):
    """A guitar, bass or drum tab, or None. `most` bars are kept, and what one place
    on a string holds is at most `cell` characters."""
    if not isinstance(o, dict) or not isinstance(o.get("bars"), list):
        return None
    inst, steps = o.get("inst"), whole(o.get("steps"), 1, 32, 0)
    if not steps or inst not in ("guitar", "bass", "drums"):
        return None
    t = {"id": o.get("id"), "inst": inst, "steps": steps, "bars": [],
         "name": text(o.get("name"), 30, inst[:1].upper() + inst[1:])}
    if inst == "drums":
        rows = []
        for r in o.get("rows") if isinstance(o.get("rows"), list) else ():
            if r in tabs.DRUM_ROWS and r not in rows:
                rows.append(r)
        if not rows:
            return None
        t["rows"] = rows
    else:
        tun = tabs.BASS if inst == "bass" else tabs.GUITAR
        t["strings"], t["tuning"] = len(tun), list(tun)
    for b in o["bars"][:most]:
        if not isinstance(b, dict):
            return None
        if inst == "drums":
            bar = {}
            for r in t["rows"]:
                v = b.get(r)
                ok = isinstance(v, str) and len(v) == steps
                for c in v if ok else ():
                    ok = ok and c in CELLS
                bar[r] = v if ok else "-" * steps
        else:
            notes = []
            for x in b.get("n") if isinstance(b.get("n"), list) else ():
                ok = (isinstance(x, list) and len(x) == 3 and type(x[0]) is int and type(x[1]) is int
                      and 0 <= x[0] < steps and 0 <= x[1] < t["strings"]
                      and isinstance(x[2], str) and 0 < len(x[2]) <= cell and len(notes) < 200)
                for c in x[2] if ok else ():
                    ok = ok and c in FRETS
                if ok and max(tabs.frets(x[2]) or [0]) <= 36:
                    notes.append([x[0], x[1], x[2]])
            notes.sort()
            bar = {"n": notes}
        t["bars"].append(bar)
    if not t["bars"]:  # (a tab is at least one bar)
        tabs.add_bar(t)
    return t
