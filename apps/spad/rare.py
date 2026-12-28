# What is seldom asked for: About, the example songs, the ChordPro and text export,
# a copy of a song, a song from an idea, a song into a set, a tab's name, going back
# to a revision. Not in app.py, because the PicoCalc has to hold all of a file while
# it loads it, and app.py is the largest. app.rare() loads this for the moment it runs.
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
        c if c < "\x7f" and (c.isalpha() or c.isdigit()) else "_" for c in s["title"])[:24] or s["id"])
    ok = a.store.write_text(base + ".cho", fmt.to_chordpro(s, a.secs, tbs))
    if a.store.write_text(base + ".txt", fmt.to_text(s, a.secs, tbs)) and ok:
        a.flash("Saved " + base.split("/")[-1] + ".cho/.txt")


def copy(a, sid):
    new = a.store.duplicate_song(sid)
    if new:
        a.bsel_set(len(a.store.index()))
        a.flash("Copied as " + new["title"][:20])
    else:
        a.flash("Could not copy song")


def idea_song(a, k):
    """A new song whose first line is this idea."""
    ideas = a.store.list_ideas()
    s = a.store.new_song(ideas[k]["text"][:30]) if k < len(ideas) else None
    sec = a.store.new_section(s, "verse") if s else None
    if not sec:
        return
    sec["lines"][0]["t"] = ideas[k]["text"][:80]
    a.store.save_section(s["id"], sec)
    a.store.save_song(s)
    a.open_song(s["id"])


def to_set(a, sid):
    def put(k, name=None):
        if name is not None:
            a.store.new_set(name.strip() or "Set")
        sets = a.store.sets()
        if not sets:
            return
        st = sets[k]
        if sid in st["songs"]:
            a.flash("Already in " + st["name"][:18])
        elif len(st["songs"]) >= 200:
            a.flash("That set is full")
        else:
            st["songs"].append(sid)
            a.store.save_sets(sets)
            a.flash("Added to " + st["name"][:20])
    opts = [(st["name"], lambda i=i: put(i)) for i, st in enumerate(a.store.sets())]
    opts.append(("+ New set", lambda: a.ask("Set name", "", lambda t: put(-1, t), 30)))
    a.popup("Add to which set?", opts)


def tab_name(a, k):
    sid, tid = a.song["id"], a.song["tabs"][k]
    t = a.store.load_tab(sid, tid)
    if not t:
        return

    def ren(name):
        if name.strip():
            t["name"] = name.strip()
            a.store.save_tab(sid, t)
            a.tab = None  # drop the editor's older copy so autosave cannot undo this
    a.ask("Tab name", t.get("name", ""), ren, 24)


def restore(a, seq):
    """The song as revision `seq` has it (what it is now is kept as a revision first)."""
    got = a.store.restore(a.song, a.secs, a.store.load_tabs(a.song), seq, a.wall())
    if not got:
        a.flash("Revision missing")
        return
    a.song, a.secs = got[0], got[1]
    a.sec = a.tab = None
    a.edited = False
    a.revs = a.store.revisions(a.song["id"])
    a.icache = {}
    a.bsel_set(1 if a.revs else 0)
    a.flash("Restored #%d (undo = newest)" % seq)
