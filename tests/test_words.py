"""The word banks (apps/spad/bank, built by tools/make_words.py), their reader and what is
made of them: rhymes that fit a line, similar words, themes and mood."""
import os, sys, unittest
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "apps"))
sys.path.insert(0, HERE)
from devicecard import DeviceCard
from spad import examples, muse, sylls, words
from spad.store import Store

BANK = os.path.join(HERE, "..", "apps", "spad", "bank") + os.sep


class Card:
    """Picoware's Storage.read, which gives "" for a file that is not there."""
    def __init__(self):
        self.reads = []

    def read(self, path, mode="r", index=0, count=0):
        try:
            with open(path, "rb") as f:
                f.seek(index)
                got = f.read(count or -1)
        except OSError:
            return ""
        self.reads.append(len(got))
        return got


LEX = words.Lexicon(Card(), BANK)


def section(sid, *lines, kind="verse", chord=None):
    return {"id": sid, "type": kind, "label": kind,
            "lines": [{"t": t, "c": [[0, chord]] if chord else []} for t in lines]}


def song(secs, title="Untitled", **kw):
    s = {"title": title, "key": "C", "mode": "major", "tempo": 100, "order": [x["id"] for x in secs]}
    s.update(kw)
    return s, {x["id"]: x for x in secs}


def study(s, secs):
    st = muse.Study(s, secs, LEX)
    while not st.step():
        pass
    return st.result


ROAD = section("a", "Rolling down the highway in the rain", "Eighteen wheels and a dusty chain",
               "The engine hums a lonely tune", "Chasing miles beneath the moon", chord="Em")


class Banks(unittest.TestCase):
    def test_every_part_of_every_bank_can_be_found(self):
        for name in ("sounds", "rhymes", "near", "syns"):
            with open(BANK + name + ".txt", "rb") as f:
                raw = f.read()
            card = Card()
            b = words.Bank(card, name, BANK)
            recs = raw[words.HEAD + b.nt + b.ni:].decode().rstrip("\n").split("\n")
            keys = [r.split("\t")[0].encode() for r in recs]
            self.assertEqual(keys, sorted(set(keys)), name)
            step = max(1, len(recs) // 1500)
            for r in recs[::step] + recs[-1:]:
                k, v = r.split("\t", 1)
                self.assertEqual(b.get(k), v, (name, k))
            self.assertLessEqual(max(card.reads), 3000, name)  # RAM one look-up takes

    def test_unknown_words(self):
        for name in ("sounds", "rhymes", "near", "syns"):
            b = words.Bank(Card(), name, BANK)
            for k in ("", " ", "!", "aaaaaaa", "nosuchword", "zzzzzz", "~", "\u00e9t\u00e9"):
                self.assertIsNone(b.get(k), (name, k))

    def test_missing_bank_says_so(self):
        with self.assertRaises(OSError):
            words.Bank(Card(), "nothing", BANK)

    def test_no_slurs_are_offered(self):
        with open(BANK + "rhymes.txt") as f:
            offered = set(w for ln in f if ln.count("\t") == 2
                          for w, _n, _t in words.unpack(ln.rstrip("\n").split("\t")[2]))
        self.assertGreater(len(offered), 20000)
        self.assertFalse(offered & {"gook", "coon", "spic", "kike", "dyke", "faggot", "chink"})

    def test_credits_are_there(self):
        with open(BANK + "SOURCES.txt") as f:
            text = f.read()
        for name in ("WordNet", "Moby", "GloVe", "FrequencyWords", "Carnegie Mellon University"):
            self.assertIn(name, text)


class Look(unittest.TestCase):
    def how(self, word):
        return {w: h for w, _n, _t, h in LEX.rhymes(word)}

    def test_rhymes(self):
        r = self.how("light")
        self.assertEqual((r["night"], r["tonight"], r["ride"]), (0, 0, 1))
        self.assertNotIn("light", r)
        self.assertEqual(self.how("fire")["higher"], 0)
        self.assertEqual(self.how("love")["enough"], 1)
        self.assertEqual(self.how("memory")["free"], 2)  # only the last sound

    def test_syllables(self):
        for w, n in (("fire", 1), ("every", 3), ("beautiful", 3), ("loved", 1), ("river", 2)):
            self.assertIn(LEX.sound(w)[0], (n, n + (w == "fire")), w)
        self.assertEqual(LEX.line_syllables("Rolling down the highway in the rain"), 9)

    def test_counting_without_the_dictionary(self):
        for w, n in (("hundred", 2), ("acres", 2), ("scared", 1), ("stirred", 1), ("stores", 1)):
            self.assertEqual(sylls.word_syllables(w), n, w)

    def test_words_no_dictionary_has(self):
        n, groups, _t, known = LEX.sound("zorbright")
        self.assertFalse(known)
        self.assertEqual((n, groups), (2, LEX.sound("light")[1]))
        self.assertEqual(LEX.sound("lovin'")[3], True)

    def test_similar(self):
        s = dict(LEX.similar("happy"))
        self.assertEqual((s["glad"], s["sad" if "sad" in s else "unhappy"]), ("a", "!"))
        self.assertTrue(LEX.similar("went"))       # through "go"
        self.assertTrue(LEX.similar("highways"))   # through "highway"
        self.assertEqual(LEX.similar("zorbright"), [])

    def test_words_in_a_line(self):
        self.assertEqual(words.words_in("Don\u2019t stop - lovin' me, 24-7!"),
                         ["don't", "stop", "lovin'", "me"])


class Themes(unittest.TestCase):
    def test_a_road_song(self):
        s, secs = song([ROAD], "Truck song", mode="minor", tempo=130)
        r = study(s, secs)
        self.assertEqual(muse.THEMES[r["th"][0][0]][0], "the road")
        self.assertEqual(muse.mood_name(r["mood"]), "dark and driving")
        self.assertEqual(r["shape"]["verse"], ["AABB", [9, 8, 8, 7], "a"])

    def test_chords_change_the_mood_and_the_themes(self):
        s = {"mode": "major", "tempo": 70}
        self.assertEqual(muse.mood_name(muse.mood(s, ["G", "C", "D", "Em"])), "bright and slow")
        self.assertEqual(muse.mood_name(muse.mood(s, ["Em", "Am", "Dm", "Em"])), "dark and slow")
        self.assertEqual(muse.mood(s, ["Cmaj7"])[0], muse.mood(s, ["C"])[0])
        lines = ("We laugh and cry", "A wedding and a funeral", "Kisses and tears", "Joy and sorrow")
        lost = []
        for ch in ("C", "Am"):
            th = dict(study(*song([section("a", *lines, chord=ch)]))["th"])
            lost.append(th.get("G", 0) + th.get("B", 0))
        self.assertGreater(lost[1], lost[0])

    def test_progress_only_goes_up_and_ends(self):
        s, secs = song([ROAD])
        st = muse.Study(s, secs, LEX)
        seen = [st.pct]
        while not st.step():
            seen.append(st.pct)
        self.assertEqual(seen, sorted(seen))
        self.assertGreater(len(seen), 5)
        self.assertEqual(st.pct, 100)

    def test_short_and_empty_songs(self):
        for secs in ([], [section("a", "")], [section("a", "Hello")]):
            self.assertEqual(study(*song(secs))["th"], [])

    def test_every_example_song_can_be_read(self):
        store = Store(DeviceCard())
        store.st.premake("/picoware/songpad/songs")
        examples.add(store)
        for e in store.songs():
            s = store.load_song(e["id"])
            r = study(s, store.load_sections(s))
            self.assertTrue(r["th"], e["t"])
            self.assertTrue(store.save_muse(s["id"], r))
            self.assertEqual(store.load_muse(s["id"]), r)

    def test_a_study_is_not_a_change_to_the_song(self):
        s, secs = song([ROAD])
        a = muse.signature(s, secs)
        s["rev"] = 9
        self.assertEqual(muse.signature(s, secs), a)
        secs["a"] = section("a", "Other words")
        self.assertNotEqual(muse.signature(s, secs), a)

    def test_deleting_a_song_takes_its_study_along(self):
        card = DeviceCard()
        store = Store(card)
        s = store.new_song("X")
        store.save_muse(s["id"], {"v": 1})
        store.delete_song(s["id"])
        self.assertEqual([p for p in card.tree() if s["id"] in p], [])


class Suggest(unittest.TestCase):
    def test_syllables_that_fit_come_first(self):
        for left in (1, 2, 3):
            got = muse.suggest("light", LEX, None, left)[:8]
            self.assertEqual([n for _w, n, _t, _h in got], [left] * 8)

    def test_the_songs_theme_lifts_words(self):
        def place(study_):
            return [w for w, *_ in muse.suggest("rain", LEX, study_)].index("train")
        r = study(*song([ROAD], "Truck song"))
        self.assertLess(place(r), 3)
        self.assertLess(place(r), place({"th": [["S", 50]]}))

    def test_a_word_that_ends_a_line_already_goes_down(self):
        fresh = [w for w, *_ in muse.suggest("light", LEX)]
        again = [w for w, *_ in muse.suggest("light", LEX, used=("night",))]
        self.assertLess(fresh.index("night"), 5)
        self.assertNotIn("night", again[:20])

    def test_which_line_to_rhyme_with(self):
        new = section("b", "One for the money", "Two for the show", "Three to get ready", "")
        # alone: the nearest line above that has no rhyme yet
        self.assertEqual(muse.partner(new, 3, None, LEX), 2)
        paired = section("b", "Into the night", "Over the sea", "Holding you tight", "")
        self.assertEqual(muse.partner(paired, 3, None, LEX), 1)
        self.assertIsNone(muse.partner(new, 0, None, LEX))
        # a finished verse shows the way
        abab = section("a", "Walk in the rain", "Under the moon", "Calling your name again", "Come back soon")
        abab["lines"][2]["t"] = "Waiting for the train"
        r = study(*song([abab, new]))
        self.assertEqual(r["shape"]["verse"][0], "ABAB")
        self.assertEqual(muse.partner(new, 3, r, LEX), 1)
        self.assertEqual(muse.partner(new, 2, r, LEX), 0)

    def test_how_long_the_line_should_be(self):
        new = section("b", "Headlights on the county line", "And I")
        r = study(*song([ROAD, new]))
        self.assertEqual(muse.room(new, 1, 0, r, LEX), (8, 2))     # as line 2 of the full verse
        self.assertEqual(muse.room(new, 1, 0, None, LEX), (7, 2))  # as the line it rhymes with

    def test_putting_words_in_keeps_the_chords_in_place(self):
        ln = {"t": "The big old road", "c": [[0, "C"], [6, "F"], [12, "G"]]}
        muse.put(ln, 4, 7, "enormous")
        self.assertEqual(ln, {"t": "The enormous old road", "c": [[0, "C"], [6, "F"], [17, "G"]]})
        muse.put(ln, 0, 3, "a")
        self.assertEqual(ln["t"], "A enormous old road")
        self.assertEqual(ln["c"], [[0, "C"], [4, "F"], [15, "G"]])
        muse.end_with(ln, "street", True)
        self.assertEqual(ln["t"], "A enormous old street")
        muse.end_with(ln, "tonight", False)
        self.assertEqual(ln["t"], "A enormous old street tonight")
        empty = {"t": "", "c": []}
        muse.end_with(empty, "rain", False)
        self.assertEqual(empty["t"], "Rain")


if __name__ == "__main__":
    unittest.main()
