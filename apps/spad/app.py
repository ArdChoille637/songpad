# SongPad UI: screens + input handling. Logic lives in theory/tabs/fmt/store.
from picoware.system.vector import Vector
from picoware.system.colors import (
    TFT_BLACK, TFT_WHITE, TFT_BLUE, TFT_CYAN, TFT_YELLOW, TFT_GREEN, TFT_RED, TFT_DARKGREY,
)
from picoware.system.buttons import (
    BUTTON_UP, BUTTON_DOWN, BUTTON_LEFT, BUTTON_RIGHT, BUTTON_CENTER, BUTTON_OK, BUTTON_ENTER,
    BUTTON_BACK, BUTTON_BACKSPACE, BUTTON_DELETE, BUTTON_SPACE,
    BUTTON_A, BUTTON_B, BUTTON_C, BUTTON_D, BUTTON_F, BUTTON_G, BUTTON_H, BUTTON_J, BUTTON_L, BUTTON_M,
    BUTTON_N, BUTTON_O, BUTTON_P, BUTTON_Q, BUTTON_R, BUTTON_S, BUTTON_T, BUTTON_V, BUTTON_X, BUTTON_Y,
    BUTTON_0, BUTTON_1, BUTTON_2, BUTTON_3, BUTTON_4, BUTTON_5, BUTTON_6, BUTTON_7, BUTTON_8, BUTTON_9,
    BUTTON_COMMA, BUTTON_PERIOD, BUTTON_PLUS, BUTTON_MINUS, BUTTON_EQUAL, BUTTON_AT, BUTTON_HASH,
    BUTTON_SLASH, BUTTON_BACKSLASH,
)
from spad import theory, tabs, fmt, sylls
from spad import blades as bl
from spad.store import Store

SELECT = (BUTTON_CENTER, BUTTON_OK, BUTTON_ENTER)
DIGITS = {BUTTON_0: 0, BUTTON_1: 1, BUTTON_2: 2, BUTTON_3: 3, BUTTON_4: 4,
          BUTTON_5: 5, BUTTON_6: 6, BUTTON_7: 7, BUTTON_8: 8, BUTTON_9: 9}
KEYS = ("C", "G", "D", "A", "E", "B", "F#", "F", "Bb", "Eb", "Ab", "Db")
FG, BG, HI, DIM = TFT_WHITE, TFT_BLACK, TFT_CYAN, TFT_DARKGREY
F_HINT, F_BODY, F_BIG, F_HUGE = 0, 1, 2, 4  # Picoware font sizes 5x8, 7x12, 11x16, 17x24
ABOUT = ("Offline songwriting notebook", "Lyrics, chords, guitar/bass/drum tab",
         "Files: /picoware/songpad/", "Plain JSON + ChordPro/TXT export")


def V(x, y):
    return Vector(x, y)


class App:
    def __init__(self, vm):
        self.vm = vm
        self.d = vm.draw
        self.W = self.d.size.x
        self.H = self.d.size.y
        # Fonts: body text uses the 7x12 face, menus/titles the 11x16 face,
        # key hints the 5x8 face. Sizes are passed per call so the system's
        # default font (used by the on-screen keyboard and other apps) is untouched.
        self.cw, self.ch = self.metrics(F_BODY)
        self.lh = self.ch + 3
        self.cols = self.W // self.cw
        self.bcw, bch = self.metrics(F_BIG)
        self.blh = bch + 6
        self.bcols = self.W // self.bcw
        hcw, hch = self.metrics(F_HINT)
        self.hcols = self.W // hcw
        self.hint_h = hch + 4
        self.top_h = bch + 6  # title bar height
        self.body_top = self.top_h + 6
        self.store = Store(vm.storage)
        self.mode = "blades"
        self.bset = "home"   # which row of blades: "home" or "song" (a song is open)
        self.bi = 0          # index of the open blade
        self.bsel = {}       # remembered selection per blade ("home:songs" -> 2)
        self.bscroll = {}
        self.pop = None      # open popup: {"t": title, "i": [(label, fn)], "s": sel}
        self.fedit = False   # Song blade: changing a field's value with the arrows
        self.stack = []
        self.sel = 0
        self.scroll = 0
        self.msg = ""
        self.dirty = True
        self.song = None
        self.secs = {}
        self.sec = None
        self.line = 0
        self.col = 0
        self.sevenths = False
        self.semis = 0
        self.tab = None
        self.tbar = self.tstep = self.trow = 0
        self.last_digit_at = -1
        self.ask_cb = None
        self.ask_text = ""
        self.kb_done = None
        self.edited = False
        self.last_flush = 0
        self.last_snap = 0
        self.last_snap_edit = False
        self.revs = []
        # metronome
        self.bpm = 100
        self.beat = 0
        self.beat_at = 0
        self.running = False
        self.taps = []
        # chord helper
        self.ck = 0
        self.cminor = False
        self.ccapo = 0

    # ---------------------------------------------------------- drawing
    def metrics(self, size):
        f = self.d.get_font(size)
        return max(f.width + f.spacing, 5), f.height

    def t(self, pos, text, color, size=F_BODY):
        self.d.text(pos, text, color, size)

    def begin(self, title, hint=""):
        d = self.d
        d.erase()
        d.fill_rectangle(V(0, 0), V(self.W, self.top_h), TFT_BLUE)
        self.t(V(4, 3), title[: self.bcols - 1], FG, F_BIG)
        if hint:
            y = self.H - self.hint_h
            d.fill_rectangle(V(0, y), V(self.W, self.hint_h), DIM)
            self.t(V(3, y + 2), hint[: self.hcols - 1], HI, F_HINT)
        if self.msg:
            y = self.bottom() - self.lh
            d.fill_rectangle(V(0, y - 2), V(self.W, self.lh + 2), BG)
            self.t(V(4, y), self.msg[: self.cols - 1], TFT_YELLOW)

    def end(self):
        if self.pop:
            self.draw_pop()
        self.d.swap()
        self.dirty = False

    def bottom(self):
        """First y below the usable body (top of the hint bar)."""
        return self.H - self.hint_h - 2

    def body_rows(self, top=None, lh=None):
        top = self.body_top if top is None else top
        lh = self.lh if lh is None else lh
        reserve = self.lh + 2 if self.msg else 0
        return max(1, (self.bottom() - reserve - top) // lh)

    def list_view(self, items, top=None, big=True, x=0, w=None, hi=TFT_BLUE):
        """Draw a scrolling selectable list (big font for menus) in columns x..x+w."""
        top = self.body_top if top is None else top
        w = self.W - x if w is None else w
        lh = self.blh if big else self.lh + 4
        size, cw = (F_BIG, self.bcw) if big else (F_BODY, self.cw)
        cols = w // cw
        rows = self.body_rows(top, lh)
        self.scroll = bl.scroll_for(self.sel, self.scroll, rows)
        pad = 3 if big else 2
        for i in range(self.scroll, min(len(items), self.scroll + rows)):
            y = top + (i - self.scroll) * lh
            if i == self.sel:
                self.d.fill_rectangle(V(x, y), V(w, lh), hi)
            self.t(V(x + 8, y + pad), items[i][: cols - 2], FG, size)
        if len(items) > rows:  # scroll indicator
            h = max(8, (self.bottom() - top) * rows // len(items))
            y = top + (self.bottom() - top - h) * self.scroll // max(1, len(items) - rows)
            self.d.fill_rectangle(V(x + w - 3, y), V(3, h), DIM)

    def flash(self, text):
        self.msg = text
        self.dirty = True

    # ---------------------------------------------------------- navigation
    def go(self, mode, push=True):
        if push:
            self.stack.append((self.mode, self.sel, self.scroll))
        self.mode = mode
        self.sel = self.scroll = 0
        self.msg = ""
        self.dirty = True

    def back(self):
        self.msg = ""
        self.dirty = True
        if self.stack:
            self.mode, self.sel, self.scroll = self.stack.pop()
            return True
        return False

    # ---------------------------------------------------------- text entry
    def ask(self, title, initial, cb, max_chars=0):
        kb = self.vm.keyboard
        kb.reset()
        kb.title = title
        kb.response = initial
        self.ask_cb = cb
        self.ask_max = max_chars
        self.prev_mode = self.mode
        self.mode = "ask"
        self.vm.input_manager.reset()
        kb.run(force=True)

    def run_ask(self, button):
        kb = self.vm.keyboard
        if button == BUTTON_BACK:
            self.finish_ask(None)
            return
        running = kb.run(max_characters=self.ask_max)
        if kb.is_finished:
            self.finish_ask(kb.response)
        elif not running:
            self.finish_ask(None)

    def finish_ask(self, text):
        self.vm.keyboard.reset()
        self.mode = self.prev_mode
        cb, self.ask_cb = self.ask_cb, None
        self.vm.input_manager.reset()
        self.dirty = True
        if text is not None and cb:
            cb(text)
            self.touch()

    # ---------------------------------------------------------- persistence
    def save_song(self):
        if self.song:
            self.store.save_song(self.song)

    def open_song(self, sid):
        s = self.store.load_song(sid)
        if not s:
            self.flash("Could not open song")
            return
        self.song = s
        self.sec = self.tab = None
        self.edited = False
        self.last_snap = self.now()
        self.secs = self.store.load_sections(s)
        self.bpm = s.get("tempo", 100)
        for k in [k for k in self.bsel if k.startswith("song:")]:
            del self.bsel[k]
        for k in [k for k in self.bscroll if k.startswith("song:")]:
            del self.bscroll[k]
        self.bset, self.bi, self.fedit, self.msg = "song", 0, False, ""
        self.dirty = True

    def close_song(self):
        self.flush(True, "closed song")
        sid = self.song["id"] if self.song else None
        self.song = self.sec = self.tab = None
        self.secs = {}
        self.bset, self.bi, self.fedit = "home", 0, False
        for i, e in enumerate(self.store.index()):  # land back on the song just closed
            if e["id"] == sid:
                self.bsel["home:songs"] = i + 1
        self.dirty = True

    # ---------------------------------------------------------- run loop
    AUTOSAVE_MS = 3000       # flush edits to the SD card this soon after the last change
    CHECKPOINT_MS = 120000   # also keep a revision at least this often while editing

    def touch(self):
        """Mark the open song as changed; autosave picks it up."""
        if not self.edited:
            self.edited = True
            self.edit_at = self.now()

    def now(self):
        from time import ticks_ms
        return ticks_ms()

    def wall(self):
        from time import time
        try:
            return int(time())
        except Exception:
            return 0

    def flush(self, snap=False, why="auto"):
        """Write everything dirty (current section, tab, song). Optionally keep a revision."""
        if not self.song:
            return
        try:
            if self.sec is not None and self.sec["id"] in self.secs:
                self.store.save_section(self.song["id"], self.sec)
            if self.tab is not None:
                self.store.save_tab(self.song["id"], self.tab)
            self.store.save_song_quiet(self.song)
            if snap:
                tbs = self.store.load_tabs(self.song)
                if self.tab is not None:
                    tbs[self.tab["id"]] = self.tab
                if self.store.snapshot(self.song, self.secs, tbs, self.wall(), why):
                    self.last_snap = self.now()
            self.edited = False
            self.last_flush = self.now()
        except Exception as e:
            self.flash("Autosave failed: " + str(e)[:24])

    def autosave_tick(self):
        if not self.edited:
            return
        from time import ticks_diff
        n = self.now()
        if ticks_diff(n, self.edit_at) >= self.AUTOSAVE_MS:
            snap = ticks_diff(n, self.last_snap) >= self.CHECKPOINT_MS
            self.flush(snap, "autosave")

    def tick(self):
        b = self.vm.button
        if self.song and self.mode in ("lines", "tab", "blades"):
            self.autosave_tick()
        if self.mode == "ask":
            self.run_ask(b)
            return
        if self.mode == "metro":
            self.metro_tick()
        if b == -1:
            if self.dirty:
                getattr(self, "draw_" + self.mode)()
            return
        self.vm.input_manager.reset()
        if self.pop:
            self.key_pop(b)
        else:
            getattr(self, "key_" + self.mode)(b)
            if self.mode in ("lines", "tab") and b not in (
                    BUTTON_UP, BUTTON_DOWN, BUTTON_LEFT, BUTTON_RIGHT, BUTTON_BACK):
                self.touch()
        if self.mode != "ask":
            getattr(self, "draw_" + self.mode)()

    # ================================================================ POPUPS
    # One popup system for options menus, pickers and yes/no questions.
    # Up/Down picks, Enter runs the item, Back closes. An item's fn may be None
    # (it just closes the popup).
    def popup(self, title, items):
        self.pop = {"t": title, "i": items, "s": 0}
        self.dirty = True

    def ask_confirm(self, text, cb):
        self.popup(text, [("No", None), ("Yes", cb)])

    def key_pop(self, b):
        p = self.pop
        n = len(p["i"])
        if b == BUTTON_UP:
            p["s"] = (p["s"] - 1) % n
        elif b == BUTTON_DOWN:
            p["s"] = (p["s"] + 1) % n
        elif b in SELECT:
            fn = p["i"][p["s"]][1]
            self.pop = None
            self.msg = ""
            if fn:
                fn()
        elif b == BUTTON_BACK:
            self.pop = None
        self.dirty = True

    def draw_pop(self):
        p, d = self.pop, self.d
        col = self.blade()[2] if self.mode == "blades" else TFT_BLUE
        lh = self.lh + 6
        n = len(p["i"])
        x, w = 18, self.W - 36
        h = self.lh + 12 + n * lh + 6
        y = max(6, (self.bottom() - h) // 2)
        d.fill_rectangle(V(x - 3, y - 3), V(w + 6, h + 6), col)
        d.fill_rectangle(V(x, y), V(w, h), bl.PANEL)
        cols = w // self.cw
        self.t(V(x + 8, y + 5), p["t"][: cols - 2], HI)
        for k in range(n):
            yy = y + self.lh + 12 + k * lh
            if k == p["s"]:
                d.fill_rectangle(V(x + 4, yy - 2), V(w - 8, lh), col)
            self.t(V(x + 12, yy + 1), p["i"][k][0][: cols - 3], FG)

    # ================================================================ BLADES
    # Xbox 360 style: a row of colored blades. Left/Right flips between blades,
    # Up/Down picks inside the open blade, Enter opens, Space shows options,
    # Back goes up one level. Opening a song swaps in that song's own blades.
    HOME_BLADES = (("songs", "Songs", bl.GREEN), ("ideas", "Ideas", bl.ORANGE),
                   ("tools", "Tools", bl.BLUE), ("about", "About", bl.GREY))
    SONG_BLADES = (("lyrics", "Lyrics", bl.GREEN), ("chart", "Chart", bl.ORANGE),
                   ("tabs", "Tabs", bl.BLUE), ("info", "Song", bl.PURPLE),
                   ("history", "History", bl.GREY))
    TOOLS = (("Chord helper", "chords"), ("Metronome", "metro"))
    BIG_LISTS = ("songs", "tools", "lyrics", "tabs")

    def blade_set(self):
        return self.SONG_BLADES if self.bset == "song" else self.HOME_BLADES

    def blade(self):
        bs = self.blade_set()
        self.bi = max(0, min(self.bi, len(bs) - 1))
        return bs[self.bi]

    def bkey(self):
        return self.bset + ":" + self.blade()[0]

    def bsel_get(self):
        return self.bsel.get(self.bkey(), 0)

    def bsel_set(self, v):
        self.bsel[self.bkey()] = v
        self.dirty = True

    def blade_items(self, bid):
        if bid == "songs":
            return ["+ New song"] + [e["t"] for e in self.store.index()]
        if bid == "ideas":
            return ["+ New idea"] + [i["text"] for i in self.store.list_ideas()]
        if bid == "tools":
            return [t[0] for t in self.TOOLS]
        if bid == "lyrics":
            return ["+ New section"] + self.sec_items()
        if bid == "tabs":
            return ["+ New tab"] + self.tab_items()
        if bid == "info":
            return self.info_rows() + ["Metronome at song tempo", "Export ChordPro + TXT"]
        if bid == "history":
            return ["+ Save checkpoint"] + [self.rev_label(r) for r in self.revs]
        return []  # about, chart: drawn as a page, not a list

    def blade_hint(self, bid):
        if self.fedit:
            return "L/R or Up/Dn change   Enter or Back done"
        back = "Back close" if self.bset == "song" else "Back exit"
        if bid == "about":
            return "L/R blade  " + back
        if bid == "chart":
            return "L/R blade  Enter full chart + transpose  " + back
        return "L/R blade  Up/Dn  Enter open  Space opts  " + back

    def draw_blades(self):
        d = self.d
        bs = self.blade_set()
        bid, name, col = self.blade()
        bot = self.bottom()
        d.erase()
        ax, aw = 0, self.W
        for i, x, w in bl.layout(len(bs), self.bi, self.W):
            if i == self.bi:
                ax, aw = x, w
                continue
            d.fill_rectangle(V(x, 0), V(w, bot), bs[i][2])
            d.fill_rectangle(V(x + w - 1, 0), V(1, bot), bl.EDGE)
            y = 8
            for c in bs[i][1].upper():  # spine label, one letter per row
                if y + self.ch > bot:
                    break
                self.t(V(x + (w - self.cw) // 2 + 1, y), c, FG)
                y += self.ch + 1
        d.fill_rectangle(V(ax, 0), V(aw, self.top_h), col)
        d.fill_rectangle(V(ax, self.top_h), V(aw, bot - self.top_h), bl.PANEL)
        self.t(V(ax + 6, 3), name, FG, F_BIG)
        hcw = self.W // self.hcols
        if self.song:
            s = self.song
            ctx = "%s  %s %s  %d bpm" % (s["title"], s["key"], s["mode"], s["tempo"])
        else:
            ctx = "SongPad"
        self.t(V(ax + 8, self.top_h + 4), ctx[: aw // hcw - 2], DIM, F_HINT)
        top = self.top_h + self.hint_h + 6
        hy = self.H - self.hint_h
        d.fill_rectangle(V(0, hy), V(self.W, self.hint_h), DIM)
        self.t(V(3, hy + 2), self.blade_hint(bid)[: self.hcols - 1], HI, F_HINT)
        cols = (aw - 16) // self.cw
        if bid == "about":
            y = top + 4
            for line in ABOUT:
                for part in bl.wrap(line, cols):
                    self.t(V(ax + 8, y), part, FG)
                    y += self.lh
        elif bid == "chart":
            y = top
            colr = {"h": HI, "c": TFT_YELLOW, "t": FG}
            for kind, text in self.chart_rows(cols):
                if y + self.lh > bot - (self.lh + 2 if self.msg else 0):
                    break
                self.t(V(ax + 8, y), text, colr[kind])
                y += self.lh
            if y == top:
                self.t(V(ax + 8, y), "No sections yet", DIM)
        else:
            items = self.blade_items(bid)
            k = self.bkey()
            self.sel = min(self.bsel.get(k, 0), max(0, len(items) - 1))
            self.scroll = self.bscroll.get(k, 0)
            if self.fedit and 1 <= self.sel <= 4:
                items[self.sel] = "< " + items[self.sel] + " >"
            self.list_view(items, top=top, big=bid in self.BIG_LISTS, x=ax, w=aw,
                           hi=TFT_DARKGREY if self.fedit else col)
            self.bscroll[k] = self.scroll
        if self.msg:
            y = bot - self.lh
            d.fill_rectangle(V(ax, y - 2), V(aw, self.lh + 2), BG)
            self.t(V(ax + 4, y), self.msg[: cols], TFT_YELLOW)
        self.end()

    def key_blades(self, b):
        if self.fedit:
            self.key_field(b)
            return
        bs = self.blade_set()
        bid = self.blade()[0]
        items = self.blade_items(bid)
        n = len(items)
        sel = min(self.bsel_get(), max(0, n - 1))
        if b in (BUTTON_LEFT, BUTTON_RIGHT):
            nb = bl.move(self.bi, 1 if b == BUTTON_RIGHT else -1, len(bs))
            if nb != self.bi:
                self.bi = nb
                self.msg = ""
                if self.blade()[0] == "history":
                    self.flush(True, "checkpoint")
                    self.revs = self.store.revisions(self.song["id"])
        elif b == BUTTON_UP and n:
            self.bsel_set((sel - 1) % n)
        elif b == BUTTON_DOWN and n:
            self.bsel_set((sel + 1) % n)
        elif b in SELECT:
            self.blade_enter(bid, sel)
        elif b in (BUTTON_SPACE, BUTTON_O):  # Space or O = options for this item
            opts = self.blade_opts(bid, sel)
            if opts:
                self.popup(items[sel], opts)
            else:
                self.flash("No options for this item")
        elif b == BUTTON_N and n and items[0][:1] == "+":
            self.blade_enter(bid, 0)
        elif b == BUTTON_BACK:
            if self.bset == "song":
                self.close_song()
            else:
                self.vm.back()
        self.dirty = True

    def blade_enter(self, bid, i):
        if bid == "songs":
            if i == 0:
                self.ask("Song title", "", self.made_song, 40)
            else:
                self.open_song(self.store.index()[i - 1]["id"])
        elif bid == "ideas":
            if i == 0:
                self.ask("New idea", "", self.add_idea, 120)
            else:
                self.show_idea(i - 1)
        elif bid == "tools":
            self.go(self.TOOLS[i][1])
        elif bid == "chart":
            self.semis = 0
            self.go("chart")
        elif bid == "lyrics":
            if i == 0:
                self.add_section()
            else:
                self.edit_section(i - 1)
        elif bid == "tabs":
            if i == 0:
                self.popup("New tab for", [
                    ("Guitar", lambda: self.add_tab("guitar")),
                    ("Bass", lambda: self.add_tab("bass")),
                    ("Drums", lambda: self.add_tab("drums"))])
            else:
                self.edit_tab(i - 1)
        elif bid == "info":
            if i == 0:
                self.ask("Song title", self.song["title"], self.rename_open, 40)
            elif i <= 4:
                self.fedit = True
            elif i == 5:
                self.bpm = self.song["tempo"]
                self.go("metro")
            else:
                self.do_export()
        elif bid == "history":
            if i == 0:
                self.flush(True, "manual")
                self.revs = self.store.revisions(self.song["id"])
                self.bsel_set(1 if self.revs else 0)
                self.flash("Checkpoint saved")
            else:
                seq = self.revs[i - 1]["seq"]
                self.ask_confirm("Restore #%d?" % seq, lambda: self.do_restore(seq))

    def blade_opts(self, bid, i):
        """Options popup items for the selected row, or None."""
        if i == 0 and bid not in ("tools", "info"):
            return None
        if bid == "songs":
            e = self.store.index()[i - 1]
            sid, t = e["id"], e["t"]
            return [("Open", lambda: self.open_song(sid)),
                    ("Rename", lambda: self.ask("Song title", t,
                                                lambda x: self.rename_song(sid, x), 40)),
                    ("Delete", lambda: self.ask_confirm("Delete %s?" % t[:16],
                                                        lambda: self.del_song(sid)))]
        if bid == "lyrics":
            k = i - 1
            return [("Edit lines", lambda: self.edit_section(k)),
                    ("Change type", lambda: self.cycle_type(k)),
                    ("Move up", lambda: self.move_section(k, -1)),
                    ("Move down", lambda: self.move_section(k, 1)),
                    ("Repeat at end", lambda: self.repeat_section(k)),
                    ("Remove", lambda: self.ask_confirm("Remove section?",
                                                        lambda: self.del_section(k)))]
        if bid == "tabs":
            k = i - 1
            return [("Edit", lambda: self.edit_tab(k)),
                    ("Delete", lambda: self.ask_confirm("Delete tab?", lambda: self.del_tab(k)))]
        if bid == "ideas":
            return [("View", lambda: self.show_idea(i - 1))]
        if bid == "history":
            seq = self.revs[i - 1]["seq"]
            return [("Restore", lambda: self.ask_confirm("Restore #%d?" % seq,
                                                         lambda: self.do_restore(seq)))]
        return None

    # ---- blade actions
    def made_song(self, t):
        s = self.store.new_song(t.strip() or "Untitled")
        self.open_song(s["id"])

    def rename_song(self, sid, t):
        s = self.store.load_song(sid)
        if s and t.strip():
            s["title"] = t.strip()
            self.store.save_song(s)

    def rename_open(self, t):
        self.song["title"] = t.strip() or self.song["title"]
        self.save_song()

    def del_song(self, sid):
        self.store.delete_song(sid)
        self.bsel_set(max(0, self.bsel_get() - 1))

    def add_idea(self, t):
        if t.strip():
            from time import time, gmtime
            g = gmtime(time())
            self.store.add_idea(t.strip(), int(time()), "%04d-%02d" % (g[0], g[1]))

    def show_idea(self, k):
        ideas = self.store.list_ideas()
        if k < len(ideas):
            lines = bl.wrap(ideas[k]["text"], (self.W - 36) // self.cw - 4)[:9]
            self.popup("Idea", [(ln, None) for ln in lines])

    def key_field(self, b):
        """Song blade: arrows change the selected field (key, mode, tempo, capo)."""
        s = self.song
        f = self.bsel_get()
        if b in (BUTTON_LEFT, BUTTON_RIGHT, BUTTON_UP, BUTTON_DOWN):
            d = 1 if b in (BUTTON_RIGHT, BUTTON_UP) else -1
            if f == 1:
                i = KEYS.index(s["key"]) if s["key"] in KEYS else 0
                s["key"] = KEYS[(i + d) % len(KEYS)]
            elif f == 2:
                s["mode"] = "minor" if s["mode"] == "major" else "major"
            elif f == 3:
                s["tempo"] = max(30, min(260, s["tempo"] + d * 2))
            elif f == 4:
                s["capo"] = max(0, min(12, s["capo"] + d))
            self.touch()
        elif b in SELECT or b == BUTTON_BACK:
            self.fedit = False
            self.save_song()
        self.dirty = True

    def info_rows(self):
        s = self.song
        return ["Title: " + s["title"], "Key: %s" % s["key"], "Mode: " + s["mode"],
                "Tempo: %d bpm" % s["tempo"],
                "Capo: %d (play %s shapes)" % (s["capo"], theory.capo_shapes(s["key"], s["capo"]))]

    def do_export(self):
        s = self.song
        tbs = self.store.load_tabs(s)
        base = "%s/exports/%s" % (self.store.root, "".join(
            c if c.isalpha() or c.isdigit() else "_" for c in s["title"])[:24] or s["id"])
        self.store.write_text(base + ".cho", fmt.to_chordpro(s, self.secs, tbs))
        self.store.write_text(base + ".txt", fmt.to_text(s, self.secs, tbs))
        self.flash("Saved " + base.split("/")[-1] + ".cho/.txt")

    # ================================================================ SECTIONS (Lyrics blade)
    # Section k is song["order"][k]; on the blade it is row k + 1 (row 0 = "+ New").
    def sec_items(self):
        out = []
        for sid in self.song["order"]:
            sc = self.secs.get(sid)
            n = len(sc["lines"]) if sc else 0
            out.append("%d. %s (%d lines)" % (len(out) + 1, sc["label"] if sc else "?", n))
        return out

    def add_section(self):
        order = self.song["order"]
        typ = "verse" if not order else (
            "chorus" if self.secs[order[-1]]["type"] == "verse" else "verse")
        sc = self.store.new_section(self.song, typ)
        self.secs[sc["id"]] = sc
        self.save_song()
        self.bsel_set(len(order))

    def edit_section(self, k):
        self.sec = self.secs.get(self.song["order"][k])
        if self.sec:
            self.line = self.col = 0
            self.go("lines")

    def cycle_type(self, k):
        sc = self.secs[self.song["order"][k]]
        ts = fmt.SECTION_TYPES
        sc["type"] = ts[(ts.index(sc["type"]) + 1) % len(ts)]
        sc["label"] = sc["type"][:1].upper() + sc["type"][1:]
        self.store.save_section(self.song["id"], sc)

    def move_section(self, k, d):
        order = self.song["order"]
        j = k + d
        if 0 <= j < len(order):
            order[k], order[j] = order[j], order[k]
            self.save_song()
            self.bsel_set(j + 1)

    def repeat_section(self, k):
        self.song["order"].append(self.song["order"][k])
        self.save_song()
        self.flash("Added a repeat at the end")

    def del_section(self, k):
        order = self.song["order"]
        sid = order.pop(k)
        self.sec = None
        if sid not in order:
            self.store.delete_section(self.song, sid)
            self.secs.pop(sid, None)
        self.bsel_set(max(0, min(k + 1, len(order))))
        self.save_song()

    # ================================================================ LINES (lyrics + chords)
    def chords_now(self):
        s = self.song
        return theory.diatonic(s["key"], s["mode"], self.sevenths)

    def draw_lines(self):
        sc, d = self.sec, self.d
        self.begin("%s  key %s" % (sc["label"], self.song["key"]),
                   "1-7 chord 0 clr Ent text N new D del S 7th")
        ch = self.chords_now()
        self.t(V(4, self.body_top), " ".join("%d:%s" % (i + 1, c) for i, c in enumerate(ch))[: self.cols - 1], HI)
        y = self.body_top + self.lh + 6
        rows = self.body_rows(y, self.lh * 2 + 2)
        first = max(0, min(self.line - rows // 2, len(sc["lines"]) - rows))
        for i in range(first, min(len(sc["lines"]), first + rows)):
            ln = sc["lines"][i]
            sel = i == self.line
            if sel:
                d.fill_rectangle(V(0, y - 1), V(self.W, self.lh * 2), TFT_BLUE)
            self.t(V(4, y), fmt.chord_row(ln)[: self.cols - 8], TFT_YELLOW)
            self.t(V(4, y + self.lh), ln["t"][: self.cols - 8], FG)
            self.t(V(self.W - 6 * self.cw, y + self.lh), "%ds" % sylls.line_syllables(ln["t"]), DIM)
            if sel:
                cx = 4 + min(self.col, self.cols - 9) * self.cw
                d.fill_rectangle(V(cx, y + self.lh * 2 - 3), V(self.cw, 2), TFT_GREEN)
            y += self.lh * 2 + 2
        self.end()

    def key_lines(self, b):
        sc = self.sec
        lines = sc["lines"]
        ln = lines[self.line]
        if b == BUTTON_UP and self.line > 0:
            self.line -= 1
        elif b == BUTTON_DOWN and self.line < len(lines) - 1:
            self.line += 1
        elif b == BUTTON_LEFT:
            self.col = max(0, self.col - 1)
        elif b == BUTTON_RIGHT:
            self.col = min(len(ln["t"]), self.col + 1)
        elif b in DIGITS:
            k = DIGITS[b]
            ln["c"] = [c for c in ln["c"] if c[0] != self.col]
            if 1 <= k <= 7:
                ln["c"].append([self.col, self.chords_now()[k - 1]])
                ln["c"].sort()
        elif b == BUTTON_S:
            self.sevenths = not self.sevenths
        elif b in SELECT:
            def edit(t):
                ln["t"] = t
                ln["c"] = [c for c in ln["c"] if c[0] <= len(t)]
                self.col = min(self.col, len(t))
            self.ask("Lyric line", ln["t"], edit, 80)
        elif b == BUTTON_N:
            lines.insert(self.line + 1, {"t": "", "c": []})
            self.line += 1
            self.col = 0
        elif b == BUTTON_D and len(lines) > 1:
            lines.pop(self.line)
            self.line = min(self.line, len(lines) - 1)
        elif b == BUTTON_BACK:
            self.flush(True, "edited lyrics")
            self.back()
        self.col = min(self.col, len(lines[self.line]["t"]))

    # ================================================================ CHART
    def chart_rows(self, width=None):
        width = self.cols - 2 if width is None else width
        rows = []
        flats = theory.uses_flats(self.song["key"])
        for sid in self.song["order"]:
            sc = self.secs.get(sid)
            if not sc:
                continue
            rows.append(("h", "[%s]" % sc["label"]))
            rows.extend(fmt.chart_lines(sc, self.semis, flats, width))
            rows.append(("t", ""))
        return rows

    def draw_chart(self):
        s = self.song
        key = theory.transpose_chord(s["key"], self.semis, theory.uses_flats(s["key"])) if self.semis else s["key"]
        self.begin("%s - key %s" % (s["title"][:18], key), "L/R transpose  Up/Dn scroll")
        rows = self.chart_rows()
        n = self.body_rows()
        self.sel = max(0, min(self.sel, max(0, len(rows) - n)))
        y = self.body_top
        colr = {"h": HI, "c": TFT_YELLOW, "t": FG}
        for kind, text in rows[self.sel: self.sel + n]:
            self.t(V(4, y), text, colr[kind])
            y += self.lh
        self.end()

    def key_chart(self, b):
        if b == BUTTON_UP:
            self.sel = max(0, self.sel - 3)
        elif b == BUTTON_DOWN:
            self.sel += 3
        elif b in (BUTTON_LEFT, BUTTON_RIGHT):
            self.semis = (self.semis + (1 if b == BUTTON_RIGHT else -1) + 6) % 12 - 6
        elif b == BUTTON_BACK:
            self.semis = 0
            self.back()

    # ================================================================ TABS (Tabs blade)
    # Tab k is song["tabs"][k]; on the blade it is row k + 1 (row 0 = "+ New tab").
    def tab_items(self):
        items = []
        for tid in self.song["tabs"]:
            t = self.store.load_tab(self.song["id"], tid)
            items.append("%s (%d bars)" % (t.get("name", "?"), len(t["bars"])) if t else "?")
        return items

    def add_tab(self, inst):
        self.store.new_tab(self.song, tabs.new_tab(inst, 1))
        self.save_song()
        self.bsel_set(len(self.song["tabs"]))

    def edit_tab(self, k):
        self.tab = self.store.load_tab(self.song["id"], self.song["tabs"][k])
        if self.tab:
            self.tbar = self.tstep = self.trow = 0
            self.go("tab")
        else:
            self.flash("Could not open tab")

    def del_tab(self, k):
        tid = self.song["tabs"].pop(k)
        self.tab = None
        self.store.st.remove("%s/songs/%s/tabs/%s.json" % (self.store.root, self.song["id"], tid))
        self.bsel_set(max(0, min(k + 1, len(self.song["tabs"]))))
        self.save_song()

    # ================================================================ TAB EDITOR
    def draw_tab(self):
        t, d = self.tab, self.d
        drums = t["inst"] == "drums"
        self.begin("%s  bar %d/%d" % (t["name"], self.tbar + 1, len(t["bars"])),
                   ("Ent hit xoXgfd@# Bksp N bar" if self.tab["inst"] == "drums" else "0-9 fret h/p/s/l/b/r/v/x Bksp N bar"))
        steps = t["steps"]
        x0 = 4 + self.cw * 3
        cw = (self.W - x0 - 4) // steps
        y0 = self.body_top + 4
        labels = tabs.row_labels(t)
        rh = min(self.lh * 2, (self.bottom() - y0 - self.lh * 2) // tabs.n_rows(t))
        for r in range(tabs.n_rows(t)):
            y = y0 + r * rh
            ty = y + (rh - self.ch) // 2
            self.t(V(4, ty), labels[r], HI)
            for s in range(steps):
                x = x0 + s * cw
                tok = tabs.get_cell(t, self.tbar, s, r)
                cur = s == self.tstep and r == self.trow
                if cur:
                    d.fill_rectangle(V(x, y - 1), V(cw, rh), TFT_BLUE)
                self.t(V(x + 2, ty), tok if tok else ("-" if not drums else "."), FG if tok else DIM)
            d.fill_rectangle(V(x0 - 3, y - 1), V(1, rh), DIM)
        if not drums:
            cell = tabs.get_cell(t, self.tbar, self.tstep, self.trow)
            self.t(V(4, y0 + tabs.n_rows(t) * rh + 6), "step %d  string %s  [%s]" % (
                self.tstep + 1, labels[self.trow].strip(), cell), TFT_YELLOW)
        else:
            self.t(V(4, y0 + tabs.n_rows(t) * rh + 6),
                   "x o X g f d @ #  Space=hit  +=row", TFT_YELLOW)
        self.end()

    def tab_set(self, token):
        tabs.set_cell(self.tab, self.tbar, self.tstep, self.trow, token)

    def key_tab(self, b):
        t = self.tab
        drums = t["inst"] == "drums"
        steps, rows = t["steps"], tabs.n_rows(t)
        if b == BUTTON_LEFT:
            self.tstep = (self.tstep - 1) % steps
        elif b == BUTTON_RIGHT:
            self.tstep = (self.tstep + 1) % steps
        elif b == BUTTON_UP:
            self.trow = (self.trow - 1) % rows
        elif b == BUTTON_DOWN:
            self.trow = (self.trow + 1) % rows
        elif b in (BUTTON_BACKSPACE, BUTTON_DELETE):
            self.tab_set("")
        elif b == BUTTON_N:
            if self.tbar == len(t["bars"]) - 1:
                tabs.add_bar(t)
            self.tbar += 1
        elif b == BUTTON_COMMA:
            self.tbar = max(0, self.tbar - 1)
        elif b == BUTTON_PERIOD:
            self.tbar = min(len(t["bars"]) - 1, self.tbar + 1)
        elif b == BUTTON_BACK:
            self.flush(True, "edited tab")
            self.back()
        elif drums:
            self.key_drum(b)
        elif b in DIGITS:
            cur = tabs.get_cell(t, self.tbar, self.tstep, self.trow)
            k = str(DIGITS[b])
            from time import ticks_ms
            now = ticks_ms()
            i = len(cur)
            while i > 0 and cur[i - 1].isdigit():
                i -= 1
            head, tail = cur[:i], cur[i:]
            fast = now - self.last_digit_at < 900
            if head and head[-1] in "hp/\\br" and not tail:
                k = head + k  # 5h then 7 -> 5h7
            elif len(tail) == 1 and fast and int(tail + k) <= 24:
                k = head + tail + k  # quick second digit: 1 then 2 -> 12
            self.last_digit_at = now
            self.tab_set(k)
        else:
            tech = {BUTTON_H: "h", BUTTON_P: "p", BUTTON_S: "/", BUTTON_L: "\\",
                    BUTTON_B: "b", BUTTON_R: "r", BUTTON_V: "~", BUTTON_X: "x"}.get(b)
            if tech:
                cur = tabs.get_cell(t, self.tbar, self.tstep, self.trow)
                self.tab_set("x" if tech == "x" else (cur + tech if cur else cur))
        self.last_digit_at = self.last_digit_at if b in DIGITS else -1

    def key_drum(self, b):
        t = self.tab
        name = t["rows"][self.trow]
        if b in (BUTTON_SPACE,) + SELECT:
            cur = tabs.get_cell(t, self.tbar, self.tstep, self.trow)
            self.tab_set("" if cur else ("x" if name in ("CC", "HH", "Rd", "Hf") else "o"))
            return
        ch = {BUTTON_X: "x", BUTTON_O: "o", BUTTON_G: "g", BUTTON_F: "f", BUTTON_D: "d",
              BUTTON_AT: "@", BUTTON_HASH: "#"}.get(b)
        if ch:
            self.tab_set(ch)
        elif b == BUTTON_PLUS or b == BUTTON_EQUAL:
            for r in tabs.DRUM_ROWS:
                if r not in t["rows"]:
                    tabs.add_drum_row(t, r)
                    break
        elif b == BUTTON_C:
            self.tab_set("X")

    # ================================================================ METRONOME
    def metro_tick(self):
        from time import ticks_ms, ticks_diff
        now = ticks_ms()
        if self.running and ticks_diff(now, self.beat_at) >= 60000 // self.bpm:
            self.beat_at = now
            self.beat = (self.beat + 1) % 4
            self.dirty = True
        elif self.running and ticks_diff(now, self.beat_at) > 90 and self.flashing:
            self.dirty = True
        self.flashing = self.running and ticks_diff(now, self.beat_at) < 90

    flashing = False

    def draw_metro(self):
        d = self.d
        self.begin("Metronome", "Space start/stop  L/R +-5  Up/Dn +-1  T tap")
        if self.running and self.flashing:
            col = TFT_RED if self.beat == 0 else TFT_GREEN
            d.fill_rectangle(V(0, self.top_h), V(self.W, self.bottom() - self.top_h), col)
        hcw, hch = self.metrics(F_HUGE)
        big = "%d BPM" % self.bpm
        self.t(V((self.W - len(big) * hcw) // 2, self.H // 2 - hch), big, FG if not self.flashing else BG, F_HUGE)
        sub = "beat %d" % (self.beat + 1) if self.running else "stopped"
        self.t(V((self.W - len(sub) * self.bcw) // 2, self.H // 2 + 12), sub, DIM if not self.flashing else BG, F_BIG)
        self.end()

    def key_metro(self, b):
        if b == BUTTON_SPACE or b in SELECT:
            self.running = not self.running
            self.beat = 3
            from time import ticks_ms
            self.beat_at = ticks_ms() - 60000 // self.bpm
        elif b == BUTTON_LEFT:
            self.bpm = max(30, self.bpm - 5)
        elif b == BUTTON_RIGHT:
            self.bpm = min(260, self.bpm + 5)
        elif b == BUTTON_UP:
            self.bpm = min(260, self.bpm + 1)
        elif b == BUTTON_DOWN:
            self.bpm = max(30, self.bpm - 1)
        elif b == BUTTON_T:
            from time import ticks_ms, ticks_diff
            now = ticks_ms()
            if self.taps and ticks_diff(now, self.taps[-1]) > 2000:
                self.taps = []
            self.taps.append(now)
            self.taps = self.taps[-6:]
            if len(self.taps) >= 2:
                avg = ticks_diff(self.taps[-1], self.taps[0]) / (len(self.taps) - 1)
                self.bpm = max(30, min(260, int(60000 / avg)))
        elif b == BUTTON_BACK:
            self.running = False
            if self.song:
                self.song["tempo"] = self.bpm
                self.save_song()
            self.back()

    # ================================================================ CHORD HELPER
    def draw_chords(self):
        key = KEYS[self.ck]
        mode = "minor" if self.cminor else "major"
        ch = theory.diatonic(key, mode, self.sevenths)
        self.begin("Chords: %s %s" % (key, mode), "L/R key Up/Dn mode S 7ths +/- capo")
        y = self.body_top
        romans = theory.ROMAN
        for i, c in enumerate(ch):
            r = romans[i] if not self.cminor else romans[i].lower() if i in (0, 3, 4) else romans[i]
            self.t(V(8, y), "%-4s  %s" % (r, c), FG, F_BIG)
            y += self.blh - 4
        y += 4
        for name, degs in theory.PROGRESSIONS[:4]:
            self.t(V(8, y), (name + ": " + " ".join(theory.progression(key, mode, degs, self.sevenths)))[: self.cols - 2], TFT_YELLOW)
            y += self.lh
        self.t(V(8, y + 4), "Capo %d -> play %s shapes" % (self.ccapo, theory.capo_shapes(key, self.ccapo)), HI)
        self.end()

    def key_chords(self, b):
        if b == BUTTON_LEFT:
            self.ck = (self.ck - 1) % len(KEYS)
        elif b == BUTTON_RIGHT:
            self.ck = (self.ck + 1) % len(KEYS)
        elif b in (BUTTON_UP, BUTTON_DOWN):
            self.cminor = not self.cminor
        elif b == BUTTON_S:
            self.sevenths = not self.sevenths
        elif b in (BUTTON_PLUS, BUTTON_EQUAL):
            self.ccapo = min(12, self.ccapo + 1)
        elif b == BUTTON_MINUS:
            self.ccapo = max(0, self.ccapo - 1)
        elif b == BUTTON_BACK:
            self.back()

    # ================================================================ HISTORY
    def rev_label(self, r):
        ts = r.get("ts", 0)
        if ts > 1700000000:
            from time import gmtime
            g = gmtime(ts)
            when = "%02d-%02d %02d:%02d" % (g[1], g[2], g[3], g[4])
        else:
            when = "no clock"
        return "#%d %s %s %dsec/%dtab" % (r["seq"], when, r.get("why", "")[:12], r.get("ns", 0), r.get("nt", 0))

    def do_restore(self, seq):
        tbs = self.store.load_tabs(self.song)
        got = self.store.restore(self.song, self.secs, tbs, seq, self.wall())
        if not got:
            self.flash("Revision missing")
            return
        self.song, self.secs = got[0], got[1]
        self.sec = self.tab = None
        self.edited = False
        self.revs = self.store.revisions(self.song["id"])
        self.bsel_set(1 if self.revs else 0)
        self.flash("Restored #%d (undo = newest)" % seq)
