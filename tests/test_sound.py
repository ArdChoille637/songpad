import json, math, os, shutil, sys, tempfile, unittest
ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "apps"))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from spad import shapes, tabs, theory, fmt, examples
from spad.store import Store
import ast, re
# ui.py imports device-only modules, so read its two tables straight from the source
_UI = open(os.path.join(ROOT, "apps", "spad", "ui.py")).read()
KEYS = ast.literal_eval(re.search(r"^KEYS = (.+)$", _UI, re.M).group(1))
SIGS = ast.literal_eval(re.search(r"^SIGS = (.+)$", _UI, re.M).group(1))
import card
import make_sounds as ms
from test_core import FakeStorage


def measured_hz(x, f):
    """Pitch of a pluck from where its autocorrelation peaks (refined between samples)."""
    x = x[2000:9000]
    lag0 = int(ms.RATE / f)
    val = {l: sum(x[i] * x[i + l] for i in range(len(x) - 400)) for l in range(lag0 - 2, lag0 + 4)}
    l = max(val, key=val.get)
    a, b, c = val[l - 1], val[l], val[l + 1]
    return ms.RATE / (l + 0.5 * (a - c) / (a - 2 * b + c))


class Sounds(unittest.TestCase):
    def test_strings_are_in_tune(self):
        for m in (40, 52, 64, 76, 88):
            got = measured_hz(ms.pluck(m, 0.5), ms.hz(m))
            self.assertLess(abs(1200 * math.log2(got / ms.hz(m))), 5, "midi %d" % m)

    def test_a_pluck_dies_away(self):
        x = ms.pluck(52, 1.0)
        early = sum(v * v for v in x[:2000])
        late = sum(v * v for v in x[-2000:])
        self.assertGreater(early, late * 20)

    def test_every_shape_gets_its_own_file(self):
        all_shapes = ms.all_shapes()
        stems = [shapes.stem(s) for s in all_shapes]
        self.assertEqual(len(set(stems)), len(stems))
        for st in stems:
            self.assertRegex(st, r"^s[x0-9a-p]{6}$")
        self.assertEqual(shapes.stem((3, 2, 0, 0, 0, 3)), "s320003")
        self.assertEqual(shapes.stem((-1, 3, 2, 0, 1, 0)), "sx32010")
        # every chord the app can name has a shape among them
        for k in KEYS:
            for mode in ("major", "minor"):
                for sev in (False, True):
                    for ch in theory.diatonic(k, mode, sev):
                        self.assertIn(shapes.shape(ch), all_shapes, ch)

    def test_every_shape_note_has_a_string(self):
        for s in ms.all_shapes():
            for i, f in enumerate(s):
                if f >= 0:
                    self.assertTrue(ms.NOTE_LO <= shapes.OPEN_MIDI[i] + f <= ms.NOTE_HI)

    def test_drum_kit_covers_every_row(self):
        kit = ms.drums()
        self.assertEqual(set(kit), {r.lower() for r in tabs.DRUM_ROWS})
        for x in kit.values():
            self.assertLessEqual(ms.peak(x), 0.9)

    def test_wav_format(self):
        import wave
        d = tempfile.mkdtemp()
        try:
            p = os.path.join(d, "x.wav")
            ms.write(p, [0.0, 0.5, -0.5, 2.0])
            w = wave.open(p)
            self.assertEqual((w.getframerate(), w.getsampwidth(), w.getnchannels(), w.getnframes()),
                             (22050, 2, 1, 4))
        finally:
            shutil.rmtree(d)


class StepNotes(unittest.TestCase):
    def test_guitar(self):
        t = tabs.new_tab("guitar")
        tabs.set_cell(t, 0, 0, 5, "0")     # low E open
        tabs.set_cell(t, 0, 0, 0, "3")     # high e, fret 3
        tabs.set_cell(t, 0, 0, 2, "0")     # a middle note is left out
        tabs.set_cell(t, 0, 1, 1, "5h7")
        tabs.set_cell(t, 0, 2, 0, "x")
        self.assertEqual(tabs.step_notes(t, 0, 0), [("n40", "n67")])
        self.assertEqual(tabs.step_notes(t, 0, 1), [("n64",), ("n66",)])
        self.assertEqual(tabs.step_notes(t, 0, 2), [])
        self.assertEqual(tabs.step_notes(t, 0, 3), [])

    def test_bass_sounds_an_octave_up_and_stays_in_range(self):
        t = tabs.new_tab("bass")
        tabs.set_cell(t, 0, 0, 3, "0")
        tabs.set_cell(t, 0, 1, 0, "24")
        self.assertEqual(tabs.step_notes(t, 0, 0), [("n40",)])
        self.assertEqual(tabs.step_notes(t, 0, 1), [("n79",)])
        g = tabs.new_tab("guitar")
        tabs.set_cell(g, 0, 0, 0, "24")
        self.assertEqual(tabs.step_notes(g, 0, 0), [("n88",)])

    def test_drums_keep_at_most_three(self):
        t = tabs.new_tab("drums")
        for r in ("CC", "Rd"):
            tabs.add_drum_row(t, r)
        for row in range(len(t["rows"])):
            tabs.set_cell(t, 0, 0, row, "x")
        self.assertEqual(tabs.step_notes(t, 0, 0), [("dbd", "dsd", "dhh")])
        self.assertEqual(tabs.step_notes(t, 0, 1), [])


class Examples(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.store = Store(FakeStorage(self.d))

    def tearDown(self):
        shutil.rmtree(self.d)

    def test_parse(self):
        self.assertEqual(examples.parse("A[G]mazing [C]grace"),
                         {"t": "Amazing grace", "c": [[1, "G"], [8, "C"]]})
        self.assertEqual(examples.parse("[Dm]Way hay"), {"t": "Way hay", "c": [[0, "Dm"]]})

    def test_songs_fit_the_app(self):
        sigs = set()
        for title, key, mode, tempo, sig, secs, order, tabz in examples.SONGS:
            self.assertIn(key, KEYS)
            self.assertIn(sig, SIGS)
            sigs.add(sig)
            self.assertTrue(30 <= tempo <= 240)
            self.assertLessEqual(len(secs), 6, "few files per folder on the card")
            self.assertLessEqual(len(tabz), 2)
            for i in order:
                self.assertLess(i, len(secs))
            for _typ, _label, lines in secs:
                for ln in lines:
                    p = examples.parse(ln)
                    self.assertLessEqual(len(p["t"]), 38, ln)
                    self.assertLessEqual(len(fmt.chord_row(p)), 38, ln)
                    self.assertEqual(p["c"], sorted(p["c"]))
                    for _col, ch in p["c"]:
                        self.assertIsNotNone(shapes.shape(ch), ch)
        self.assertEqual(sigs, set(SIGS))  # one example in every time signature

    def test_add_then_add_again(self):
        n = len(examples.SONGS)
        self.assertEqual(examples.add(self.store), n)
        self.assertEqual(examples.add(self.store), 0)
        idx = self.store.index()
        self.assertEqual([e["t"] for e in idx], [s[0] for s in examples.SONGS])
        for e, spec in zip(idx, examples.SONGS):
            song = self.store.load_song(e["id"])
            self.assertEqual((song["key"], song["mode"], song["tempo"], song["time"]), spec[1:5])
            secs = self.store.load_sections(song)
            self.assertEqual(len(secs), len(spec[5]))
            self.assertEqual(len(song["order"]), len(spec[6]))
            self.assertTrue(all(sid in secs for sid in song["order"]))
            self.assertEqual(len(self.store.load_tabs(song)), len(spec[7]))
            for t in self.store.load_tabs(song).values():
                tabs.to_ascii(t)
                for bar in range(len(t["bars"])):
                    for st in range(t["steps"]):
                        for names in tabs.step_notes(t, bar, st):
                            for nm in names:
                                self.assertRegex(nm, r"^(n[4-8][0-9]|d[a-z0-9]{2})$")
                        tabs.step_sound(t, bar, st)

    def test_kept_when_the_title_exists(self):
        self.store.new_song("Amazing Grace")
        self.assertEqual(examples.add(self.store), len(examples.SONGS) - 1)

    def test_melody_stays_in_the_key(self):
        spec = [s for s in examples.SONGS if s[0] == "Amazing Grace"][0]
        t = examples.make_tab(*spec[7][0])
        self.assertEqual(len(t["bars"]), 16)
        penta = {7, 9, 11, 2, 4}  # G A B D E
        for b in t["bars"]:
            for _st, row, tok in b["n"]:
                self.assertIn((tabs.GUITAR_MIDI[row] + int(tok)) % 12, penta)


class Heal(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.card = os.path.join(self.d, "card")
        os.makedirs(os.path.join(self.card, "picoware"))
        self.data = os.path.join(self.card, card.DATA)
        self.back = os.path.join(self.d, "backups")

    def tearDown(self):
        shutil.rmtree(self.d)

    def fill(self):
        st = Store(FakeStorage(self.card))
        examples.add(st)
        for base, ds, _fs in os.walk(self.data):
            for x in ds:
                os.utime(os.path.join(base, x), (0, 0))  # as if the PicoCalc made them
        os.utime(self.data, (0, 0))

    def snapshot(self):
        out = {}
        for base, _ds, fs in os.walk(self.data):
            for f in fs:
                p = os.path.join(base, f)
                with open(p, "rb") as fh:
                    out[os.path.relpath(p, self.data)] = fh.read()
        return out

    def test_fresh_card_gets_folders(self):
        self.assertEqual(card.heal(self.card, self.back), 0)
        self.assertTrue(os.path.isdir(os.path.join(self.data, "songs")))

    def test_rebuild_keeps_every_byte(self):
        self.fill()
        before = self.snapshot()
        self.assertTrue(card.device_made(self.data))
        self.assertEqual(card.heal(self.card, self.back), 0)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(card.device_made(self.data), [])
        self.assertFalse(os.path.exists(self.data + ".old"))
        self.assertFalse(os.path.exists(self.data + ".new"))
        self.assertEqual(len(os.listdir(self.back)), 1)
        self.assertEqual(card.heal(self.card, self.back), 0)  # second run: nothing to do
        self.assertEqual(len(os.listdir(self.back)), 1)

    def test_interrupted_run_is_put_back(self):
        self.fill()
        before = self.snapshot()
        os.rename(self.data, self.data + ".old")  # as if a run died between its renames
        self.assertEqual(card.heal(self.card, self.back), 0)
        self.assertEqual(self.snapshot(), before)
        self.assertFalse(os.path.exists(self.data + ".old"))

    def test_damaged_data_is_left_alone(self):
        self.fill()
        with open(os.path.join(self.data, "songs", "bad\x7fname"), "w") as f:
            f.write("?")
        with open(os.path.join(self.data, "index.json"), "a") as f:
            f.write("{{{")
        before = self.snapshot()
        self.assertEqual(card.heal(self.card, self.back), 2)
        self.assertEqual(self.snapshot(), before)
        self.assertTrue(card.device_made(self.data))
        self.assertFalse(os.path.exists(self.back))

    def test_a_file_someone_named_is_not_taken_for_damage(self):
        self.fill()
        os.makedirs(os.path.join(self.data, "exports"), exist_ok=True)
        for name in ("backup (from my phone).txt", "Amazing_Grace.cho", "it's #1 [live] & more.spk"):
            with open(os.path.join(self.data, "exports", name), "w") as f:
                f.write("x")
        before = self.snapshot()
        self.assertEqual(card.heal(self.card, self.back), 0)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(card.device_made(self.data), [])

    def test_examples_onto_a_card(self):
        self.assertEqual(card.heal(self.card, self.back), 0)
        self.assertEqual(card.examples(self.card), 0)
        with open(os.path.join(self.data, "index.json")) as fh:
            idx = json.load(fh)
        self.assertEqual(len(idx), len(examples.SONGS))


if __name__ == "__main__":
    unittest.main()
