"""Damaged, doctored and unwritable files: no song may be lost or hidden, and nothing
outside the song folders may be touched."""
import json, os, sys, unittest
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "apps"), HERE]
from devicecard import DeviceCard
from spad.store import Store, ok_id, ROOT


class Safety(unittest.TestCase):
    def setUp(self):
        self.c = DeviceCard()
        for d in ("songs", "ideas", "exports"):
            self.c.premake(ROOT + "/" + d)
        self.c.premake("/picoware/apps")
        self.c.write("/picoware/apps/other.py", "keep me")
        self.st = Store(self.c)
        self.song = self.st.new_song("Northbound", "G")
        self.sec = self.st.new_section(self.song)
        self.sec["lines"][0]["t"] = "Take the northbound line"
        self.st.save_section(self.song["id"], self.sec)
        self.st.save_song(self.song)
        self.st.snapshot(self.song, {self.sec["id"]: self.sec}, {})
        self.dir = "%s/songs/%s" % (ROOT, self.song["id"])

    def again(self):
        """SongPad started afresh on the same card."""
        return Store(self.c)

    def test_a_damaged_or_missing_song_list_is_made_again(self):
        other = self.st.new_song("Second")
        for bad in ('[{"id": "s1', "", "{}", None):
            path = ROOT + "/index.json"
            self.c.remove(path) if bad is None else self.c.write(path, bad)
            st = self.again()
            self.assertEqual(sorted(e["t"] for e in st.songs()), ["Northbound", "Second"], bad)
            st.new_song("Third")  # writes the list: the old songs must still be on it
            self.assertEqual(len(self.again().songs()), 3)
            st.delete_song([e["id"] for e in st.songs() if e["t"] == "Third"][0])
        self.assertTrue(self.st.load_song(other["id"]))

    def test_a_damaged_song_comes_back_from_its_history(self):
        self.c.write(self.dir + "/song.json", '{"id": "s')
        st = self.again()
        s = st.load_song(self.song["id"])
        self.assertEqual((s["title"], s["key"], s["order"]), ("Northbound", "G", [self.sec["id"]]))
        self.assertTrue(st.rescued)

    def test_a_damaged_section_comes_back_from_its_history(self):
        self.c.write(self.st._item(self.song["id"], "sections", self.sec["id"]), "")
        st = self.again()
        secs = st.load_sections(st.load_song(self.song["id"]))
        self.assertEqual(secs[self.sec["id"]]["lines"][0]["t"], "Take the northbound line")
        self.assertTrue(st.rescued)

    def test_no_memory_is_not_taken_for_a_damaged_file(self):
        real = self.c.read

        def read(path):
            raise MemoryError
        self.c.read = read
        with self.assertRaises(MemoryError):
            self.st.index()
        self.c.read = real
        self.assertEqual(len(self.st.index()), 1)

    def test_ids_cannot_lead_out_of_the_songs(self):
        for bad in ("../../apps", "..", "", "a/b", "S1", "x" * 13, "a.b", None, 5, ["s1"]):
            self.assertFalse(ok_id(bad), bad)
            self.assertIsNone(self.st.load_song(bad))
            with self.assertRaises(ValueError):
                self.st.delete_song(bad)
        self.assertEqual(self.c.read("/picoware/apps/other.py"), "keep me")

    def test_a_doctored_song_file_is_cleaned(self):
        evil = dict(self.song, id="../../apps", order=["../../../../apps/other", self.sec["id"], 7],
                    tabs="x", tempo=99999, title=None)
        self.c.write(self.dir + "/song.json", json.dumps(evil))
        st = self.again()
        s = st.load_song(self.song["id"])
        self.assertEqual((s["id"], s["order"], s["tabs"], s["tempo"], s["title"]),
                         (self.song["id"], [self.sec["id"]], [], 260, "Untitled"))
        self.c.write(ROOT + "/index.json", json.dumps(
            [{"id": "../../apps", "t": "x"}, 3, {"id": self.song["id"], "t": "Northbound"}]))
        self.assertEqual([e["t"] for e in st.songs()], ["Northbound"])

    def test_a_doctored_track_setting_is_dropped(self):
        st, song = self.st, self.song
        for bad in ("/music/a.wav", ["/music/a.wav"], {"q": 1}, {"p": 5}, {"p": "/music/a.txt"},
                    {"p": "/music/../picoware/x.wav"}, {"p": "/music/a.wav", "n": "10"},
                    {"p": "/music/a.wav", "m": [100, "200"]}, {"p": "/music/a.wav", "b": 1.5}):
            song["wav"] = bad
            st.save_song(song)
            self.assertNotIn("wav", self.again().load_song(song["id"]), bad)
        song["wav"] = {"p": "/music/My Beat.WAV", "q": 1, "m": [400, 3010], "n": -20}
        st.save_song(song)
        self.assertEqual(self.again().load_song(song["id"])["wav"], song["wav"])

    def test_doctored_bars_and_a_doctored_louder_copy_are_dropped(self):
        st, song = self.st, self.song
        p = "/music/a.wav"
        for bad in ({"x": "3/4"}, {"x": [[0, 3]]}, {"x": [[0, 3, 0.0]]}, {"x": [[0, 0, 0]]},
                    {"x": [[0, 13, 0]]}, {"x": [[0, 4, 4]]}, {"x": [[-1, 4, 0]]},
                    {"x": [[10 ** 9, 4, 0]]}, {"x": [[0, 4, 0]] * 33}, {"x": [(0, 4, 0), None]},
                    {"k": "1"}, {"o": True}, {"l": 7}, {"l": "/music/b.wav"},
                    {"l": "/picoware/apps/sp12ab34.wav"}, {"l": "/music/../sp12ab34.wav"},
                    {"l": "/music/sp12ab3.wav"}, {"l": "/music/sp12ab34.py"}):
            song["wav"] = dict(bad, p=p)
            st.save_song(song)
            self.assertNotIn("wav", self.again().load_song(song["id"]), bad)
        song["wav"] = {"p": p, "x": [[0, 3, 0], [54, 4, 2]], "k": 1, "o": 1, "h": -1,
                       "l": "/music/sp12ab34.wav"}
        st.save_song(song)
        self.assertEqual(self.again().load_song(song["id"])["wav"], song["wav"])

    def test_a_section_file_cannot_pass_itself_off_as_another(self):
        self.sec["id"] = "../../apps/other"
        self.c.write(self.st._item(self.song["id"], "sections", self.song["order"][0]), json.dumps(self.sec))
        got = self.again().load_section(self.song["id"], self.song["order"][0])
        self.assertEqual(got["id"], self.song["order"][0])

    def test_a_failed_write_is_reported_and_tried_again(self):
        self.c.write = lambda *a, **k: False
        self.song["title"] = "New name"
        self.assertFalse(self.st.save_song_quiet(self.song))
        self.assertFalse(self.st.save_song_quiet(self.song))  # and not taken for saved
        del self.c.write
        self.assertTrue(self.st.save_song_quiet(self.song))
        self.assertEqual(self.again().load_song(self.song["id"])["title"], "New name")


if __name__ == "__main__":
    unittest.main()
