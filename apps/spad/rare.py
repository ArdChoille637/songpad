# What is seldom asked for: About, the example songs, the ChordPro and text export.
# Not in app.py, because the PicoCalc has to hold all of a file while it loads it, and
# app.py is the largest. app.rare() loads this for the moment it runs.
from spad import fmt
from spad.ui import VERSION


def about(a):
    import gc
    gc.collect()
    rows = ["SongPad " + VERSION, "Offline songwriting notebook",
            "Files: /picoware/songpad/",
            "Free memory: %d KB" % (gc.mem_free() // 1024),
            "Screen redraw: %d ms" % a.ft]
    if a.wt:
        rows.append("Sound start: %d ms" % a.wt)
    if a.tm:  # how well the last metronome / play-along / tab run kept time
        rows.append("Last run: %d steps" % a.tm[0])
        rows.append(" latest %d ms, lost %d" % (a.tm[1], a.tm[2]))
        rows.append(" gap %d draw %d tidy %d" % (a.tm[3], a.tm[4], a.tm[5]))
    a.popup("About", [(r, None) for r in rows])


def examples(a):
    """Copy the example songs into the song list (ones already there are skipped)."""
    import sys
    a.msg = "Adding example songs..."
    a.draw_blades()
    try:
        from spad import examples as ex
        n = ex.add(a.store)
    except Exception as e:
        print("[SongPad] examples:", type(e).__name__, e)
        n = -1
    sys.modules.pop("spad.examples", None)
    try:
        delattr(sys.modules["spad"], "examples")
    except Exception:
        pass
    a.icache = {}
    a.flash("Could not add the examples" if n < 0 else
            "Examples are already here" if n == 0 else
            "Added %d example song%s" % (n, "" if n == 1 else "s"))


def export(a):
    s = a.song
    tbs = a.store.load_tabs(s)
    base = "%s/exports/%s" % (a.store.root, "".join(
        c if c.isalpha() or c.isdigit() else "_" for c in s["title"])[:24] or s["id"])
    a.store.write_text(base + ".cho", fmt.to_chordpro(s, a.secs, tbs))
    a.store.write_text(base + ".txt", fmt.to_text(s, a.secs, tbs))
    a.flash("Saved " + base.split("/")[-1] + ".cho/.txt")
