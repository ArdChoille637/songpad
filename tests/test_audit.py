"""One test for each thing the audit of the whole app put right.

test_smoke.py presses keys at random and only asks that nothing breaks. Here each
fix is held to what it promised: a damaged file costs that file and nothing else, a
save that fails is said, an error in a screen leaves what was typed on the card, and
Picoware's light mode does not turn the screen white."""
import json, os, shutil, sys, tempfile, unittest, zlib
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "apps"))
sys.path.insert(0, os.path.dirname(__file__))
import test_prompt  # noqa: F401  (sets up stand-ins for the picoware modules)
import test_track as tt
from test_core import FakeStorage
from spad import mend, squeeze, take
from spad.store import Store, ROOT
from spad.ui import BG


class Mended(unittest.TestCase):
    """mend.py: what a section and a tab from the card or from a pack must look like."""

    def test_what_is_no_section_is_none(self):
        for o in (None, [], "x", 7, {}, {"lines": "x"}, {"lines": None}):
            self.assertIsNone(mend.section(o), o)

    def test_a_section_with_wrong_kinds_in_it_keeps_what_is_right(self):
        s = mend.section({"id": "c1", "type": "nonsense", "label": 7, "lines": [
            "not a line", {"t": 5, "c": "x"},
            {"t": "ok\x00\x7f line", "c": [[3, "Am"], [1, "G"], [-1, "C"], ["x", "D"], [2, 7],
                                          [2, "a chord name far too long"], [4], [5, "\x01"],
                                          [True, "E"], [6, "F", "G"]]}]})
        self.assertEqual(s, {"id": "c1", "type": "verse", "label": "Verse", "lines": [
            {"t": "", "c": []}, {"t": "ok line", "c": [[1, "G"], [3, "Am"]]}]})

    def test_a_section_is_never_without_a_line_or_longer_than_allowed(self):
        self.assertEqual(mend.section({"lines": []})["lines"], [{"t": "", "c": []}])
        long = {"type": "chorus", "label": "L" * 90,
                "lines": [{"t": "x" * 500, "c": [[i, "C"] for i in range(90)]}] * 300}
        s = mend.section(long)
        self.assertEqual((len(s["lines"]), len(s["lines"][0]["t"]), len(s["lines"][0]["c"])),
                         (200, 200, 40))
        self.assertEqual((s["type"], len(s["label"])), ("chorus", 40))
        s = mend.section(long, 50, 60)  # (a pack is held to what the editor makes)
        self.assertEqual((len(s["lines"]), len(s["lines"][0]["t"])), (50, 60))

    def test_what_is_no_tab_is_none(self):
        ok = {"inst": "guitar", "steps": 16, "bars": [{"n": []}]}
        self.assertIsNotNone(mend.tab(ok))
        for change in ({"inst": "piano"}, {"steps": 0}, {"steps": 33}, {"steps": "16"},
                       {"steps": True}, {"bars": None}, {"bars": [7]},
                       {"inst": "drums"}, {"inst": "drums", "rows": ["nothing known"]}):
            self.assertIsNone(mend.tab(dict(ok, **change)), change)
        self.assertIsNone(mend.tab(None))
        self.assertIsNone(mend.tab([ok]))

    def test_a_guitar_tab_keeps_the_notes_that_can_be_played(self):
        t = mend.tab({"id": "t1", "inst": "guitar", "steps": 16, "name": 4, "strings": 99,
                      "tuning": "x", "bars": [{"n": [
                          [4, 4, "5h7"], [0, 0, "3"], [99, 0, "3"], [0, 9, "3"], [1, 1, "zz"],
                          [2, 2, ""], [3, 3, "99"], "x", [1, 2], [1.5, 2, "3"], [5, 5, 7],
                          [6, 0, "123456789"]]}, {"n": "x"}, {}]})
        self.assertEqual(t["bars"], [{"n": [[0, 0, "3"], [4, 4, "5h7"]]}, {"n": []}, {"n": []}])
        self.assertEqual((t["name"], t["strings"], len(t["tuning"])), ("Guitar", 6, 6))
        self.assertEqual(mend.tab({"inst": "bass", "steps": 8, "bars": []})["bars"], [{"n": []}])
        self.assertEqual(len(mend.tab({"inst": "bass", "steps": 8, "bars": [{}] * 300})["bars"]), 100)

    def test_a_drum_tab_keeps_its_rows_as_long_as_its_steps(self):
        t = mend.tab({"inst": "drums", "steps": 8, "rows": ["BD", "SD", "BD", "cowbell", 7],
                      "bars": [{"BD": "o---o---", "SD": "--o-", "HH": "xxxxxxxx"},
                               {"BD": "o--?o---", "SD": 5}]})
        self.assertEqual(t["rows"], ["BD", "SD"])
        self.assertEqual(t["bars"], [{"BD": "o---o---", "SD": "--------"},
                                     {"BD": "--------", "SD": "--------"}])


class OnACard(unittest.TestCase):
    """The store: files that people edit, and files a power loss cut short."""

    def setUp(self):
        self.d = tempfile.mkdtemp()
        os.makedirs(self.d + ROOT + "/songs")
        os.makedirs(self.d + ROOT + "/ideas")
        self.card = FakeStorage(self.d)
        self.store = Store(self.card)

    def tearDown(self):
        shutil.rmtree(self.d)

    def put(self, name, what):
        with open(self.d + ROOT + name, "w") as f:
            f.write(what if isinstance(what, str) else json.dumps(what))

    def test_settings_of_the_wrong_kind_fall_back_one_by_one(self):
        st = self.store
        self.assertEqual((st.settings()["anim"], st.lost_cfg), ("smooth", False))  # (no file yet)
        self.put("/settings.json", {"anim": "sideways", "theme": "blue", "inst": 12, "click": True,
                                    "uisound": 1, "key": "K", "lock": {"k": "x"}})
        cfg = st.settings()
        self.assertEqual((cfg["anim"], cfg["theme"], cfg["inst"], cfg["click"], cfg["uisound"]),
                         ("smooth", 0, 1, 1, 1))
        self.assertEqual((cfg["key"], cfg["lock"], st.lost_cfg), ("K", {"k": "x"}, False))
        for what in ("[1, 2]", '{"anim": "qui', ""):
            self.put("/settings.json", what)
            st.lost_cfg = False
            self.assertEqual(st.settings()["anim"], "smooth")
            self.assertTrue(st.lost_cfg, what)  # (the app says so: a lock or a key was in there)

    def test_sets_and_the_song_list_keep_their_good_entries(self):
        st = self.store
        self.put("/sets.json", {"not": "a list"})
        self.assertEqual(st.sets(), [])
        self.put("/sets.json", [7, {"name": "No id"}, {"id": "l12", "name": 5, "songs": []},
                                {"id": "../x", "name": "Bad id", "songs": []},
                                {"id": "lab", "name": "Friday", "songs": ["s1a2b3c", "../../x", 7]}])
        self.assertEqual(st.sets(), [{"id": "lab", "name": "Friday", "songs": ["s1a2b3c"]}])
        a = st.new_song("First")
        b = st.new_song("Second")
        self.put("/index.json", [{"id": a["id"], "t": "First"}, {"id": "../etc", "t": "x"},
                                 {"id": b["id"], "t": 9}, "junk"])
        self.assertEqual(st.index(), [{"id": a["id"], "t": "First"}])
        self.put("/index.json", '[{"id": "s')  # cut short: made again from the folders
        self.assertEqual(sorted(e["t"] for e in st.index()), ["First", "Second"])

    def test_a_list_of_old_versions_with_nonsense_in_it(self):
        st = self.store
        s = st.new_song("First")
        sec = st.new_section(s, "verse")
        st.save_song(s)
        st.snapshot(s, {sec["id"]: sec}, {}, 1798000000, "auto")
        good = st.revisions(s["id"])
        self.assertEqual(len(good), 1)
        p = "/songs/%s/history/index.json" % s["id"]
        with open(self.d + ROOT + p) as f:
            kept = json.load(f)
        self.put(p, kept + [7, {"seq": "2"}, {"seq": -1}, {"seq": 1 << 40},
                            {"seq": 2, "ts": "x", "why": 7}])
        got = st.revisions(s["id"])
        self.assertEqual([e["seq"] for e in got], [2, good[0]["seq"]])
        self.assertEqual((got[0]["ts"], got[0]["ns"], got[0]["nt"], got[0]["why"]), (0, 0, 0, "auto"))
        self.put(p, {"seq": 1})
        self.assertEqual(st.revisions(s["id"]), [])

    def test_an_ideas_file_that_cannot_be_read_is_left_for_a_person(self):
        st = self.store
        self.put("/ideas/ideas-2026-12.json", '[{"id": "i12", "ts": 1, "text": "the one that was the')
        self.assertTrue(st.add_idea("a new one", 2, "2026-12"))
        with open(self.d + ROOT + "/ideas/ideas-2026-12.json") as f:
            self.assertIn("the one that was the", f.read())  # (not written over)
        self.assertEqual([i["text"] for i in st.list_ideas()], ["a new one"])
        self.put("/ideas/ideas-2026-11.json", [7, {"id": 5, "text": "x"}, {"id": "i1", "text": 5},
                                              {"id": "i2", "ts": 1, "text": "kept"}])
        self.assertEqual([i["text"] for i in st.list_ideas()], ["a new one", "kept"])

    def test_a_song_is_listed_only_once_its_file_is_on_the_card(self):
        st, card = self.store, self.card
        real = card.write
        card.write = lambda path, data, mode="w": (not path.endswith("/song.json")) and real(path, data, mode)
        self.assertIsNone(st.new_song("Never written"))
        self.assertTrue(st.bad)
        self.assertEqual((st.index(), os.listdir(self.d + ROOT + "/songs")), ([], []))
        card.write = real
        st.bad = False
        self.assertEqual(st.new_song("Written")["title"], "Written")
        self.assertEqual(([e["t"] for e in st.index()], st.bad), (["Written"], False))

    def test_ideas_from_a_backup_are_written_a_month_at_a_time(self):
        st, card = self.store, self.card
        writes, real = [], card.write

        def write(path, data, mode="w"):
            writes.append(path)
            return real(path, data, mode)
        card.write = write
        t = take.Taker(st)
        t.add({"songpad": 1, "kind": "backup"})
        for i in range(30):
            t.add({"idea": {"ym": "2026-11", "ts": i, "text": "November %d" % i}})
        for i in range(3):
            t.add({"idea": {"ym": "2026-12", "ts": i, "text": "December %d" % i}})
        for bad in ({"ym": "2026/12", "text": "x"}, {"ym": "20261-2", "text": "x"}, {"ym": 7, "text": "x"},
                    {"ym": "2026-12", "text": 5}, "x"):
            t.add({"idea": bad})
        t.end()
        self.assertEqual(writes, [ROOT + "/ideas/ideas-2026-11.json", ROOT + "/ideas/ideas-2026-12.json"])
        self.assertEqual((t.ideas, len(st.list_ideas())), (33, 33))


class Unpacked(unittest.TestCase):
    def test_a_block_that_was_stored_as_it_is_comes_out_in_small_pieces(self):
        """A pack from another program may hold blocks that are not compressed, up to
        64 KB each: on the PicoCalc that must not become one 64 KB piece."""
        data = bytes(range(256)) * 200                 # 51200 bytes
        z = zlib.compressobj(0)
        packed = z.compress(data) + z.flush()
        self.assertGreater(len(packed), len(data))     # (stored, not compressed)
        src = [packed[i:i + 700] for i in range(0, len(packed), 700)]
        pieces = list(squeeze.unsqueeze(lambda: src.pop(0) if src else b""))
        self.assertEqual(b"".join(pieces), data)
        self.assertLessEqual(max(len(p) for p in pieces), 1024)
        src = [packed]
        with self.assertRaises(ValueError):            # ... and its size is still watched
            list(squeeze.unsqueeze(lambda: src.pop(0) if src else b"", most=20000))
        cut = [packed[:30000]]
        with self.assertRaises(ValueError):
            list(squeeze.unsqueeze(lambda: cut.pop(0) if cut else b""))


class InTheApp(tt.Base):
    def test_a_save_that_fails_is_said_and_tried_again(self):
        a, card = self.a, self.card
        real = card.write
        card.write = lambda path, data, mode="w": False
        a.sec = a.secs[a.song["order"][0]]
        a.sec["lines"][0]["t"] = "A line that must not be lost"
        a.touch()
        self.idle(a.AUTOSAVE_MS + 100)
        self.idle()
        self.assertEqual(a.msg, "NOT SAVED - check the SD card")
        self.assertTrue(a.edited)                       # (still to be saved)
        self.assertFalse(a.store.bad)                   # (said once, not at every tick)
        card.write = real
        a.msg = ""
        self.idle(a.AUTOSAVE_MS + 100)
        self.idle()
        self.assertEqual((a.msg, a.edited), ("", False))
        again = Store(card).load_section(self.sid, a.sec["id"])
        self.assertEqual(again["lines"][0]["t"], "A line that must not be lost")

    def test_an_error_in_a_screen_saves_what_was_typed_and_goes_to_the_menu(self):
        import SongPad
        a, vm = self.a, self.vm
        vm.exits = 0
        vm.back = lambda: setattr(vm, "exits", vm.exits + 1)
        SongPad._app, SongPad._fell = a, 0
        try:
            a.sec = a.secs[a.song["order"][0]]
            a.sec["lines"][1]["t"] = "Typed just before it broke"
            a.touch()
            a.mode = "lines"
            real = a.tick

            def broken():
                raise ZeroDivisionError("a mistake nobody foresaw")
            a.tick = broken
            SongPad.run(vm)
            self.assertEqual((a.mode, a.msg, vm.exits), ("blades", "Screen closed (ZeroDivisionError)", 0))
            again = Store(self.card).load_section(self.sid, a.sec["id"])
            self.assertEqual(again["lines"][1]["t"], "Typed just before it broke")
            # the menu works on: the count of errors starts again
            a.tick = real
            SongPad.run(vm)
            self.assertEqual((SongPad._fell, vm.exits), (0, 0))
            # an error twice in a row, so in the menu itself: out of SongPad
            a.tick = broken
            SongPad.run(vm)
            SongPad.run(vm)
            self.assertEqual(vm.exits, 1)
        finally:
            a.tick = real
            SongPad._app = None

    def test_closing_songpad_closes_the_file_a_screen_holds(self):
        import SongPad
        a = self.a
        self.start()
        self.idle()
        self.idle()
        f = a.wv["f"]
        self.assertFalse(f.closed)                      # (the track, while it is listened to)
        SongPad._app = a
        SongPad.stop(self.vm)
        self.assertTrue(f.closed)
        self.assertEqual((a.wv, SongPad._app), (None, None))

    def test_giving_up_listening_again_keeps_the_track_the_song_had(self):
        a = self.a
        self.open()
        had = json.loads(json.dumps(a.song["wav"]))
        heard = (a.wv["r"]["bpm"], a.wv["r"]["ms"], a.wv["r"]["bar"])
        self.key(tt.KEY_O)
        self.pick("Listen again: quick")
        self.idle()
        self.assertEqual(a.wv["m"], "scan")
        self.key(tt.BACK)
        self.assertEqual(a.song["wav"], had)
        a.flush()
        self.assertEqual(Store(self.card).load_song(self.sid)["wav"], had)
        self.assertIsNotNone(a.store.load_track(self.sid))
        # ... and the screen opens on that track again
        if a.mode == "wave":
            self.key(tt.BACK)
        a.go("wave")
        self.until()
        self.assertEqual((a.wv["r"]["bpm"], a.wv["r"]["ms"], a.wv["r"]["bar"]), heard)

    def test_with_picowares_light_mode_the_screen_stays_dark(self):
        """Picoware's light mode makes the screen's own background white, and SongPad
        draws light text: it sets its own background, and gives Picoware's back."""
        import SongPad
        from spad.app import App
        vm = self.vm
        vm.draw.background = 0xFFFF
        real = App.now, App.since
        App.now, App.since = tt.Pad.now, tt.Pad.since
        try:
            self.assertTrue(SongPad.start(vm))
            self.assertEqual((vm.draw.background, SongPad._app.bg0), (BG, 0xFFFF))
            SongPad.stop(vm)
            self.assertEqual(vm.draw.background, 0xFFFF)
        finally:
            SongPad._app = None
            App.now, App.since = real


if __name__ == "__main__":
    unittest.main()
