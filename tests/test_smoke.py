"""Every screen, every key, in no order that anyone planned.

The other tests each follow a path a person would take. This one presses keys at
random for a long while, on a card that works and on one that stops taking writes,
and asks only what must hold on any path: nothing raises, what goes to the screen is
whole numbers and text (the PicoCalc's drawing code takes nothing else), and the
songs that are listed afterwards can still be opened."""
import glob, json, os, random, re, shutil, sys, time, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "apps"))
sys.path.insert(0, os.path.dirname(__file__))
import test_prompt  # noqa: F401  (sets up stand-ins for the picoware modules)
import test_track as tt
import test_lock as tl
from spad import lock, look, vault

B = test_prompt.buttons
if not hasattr(time, "ticks_diff"):
    time.ticks_diff = lambda a, b: a - b   # (MicroPython's, for the tap tempo)
APPS = os.path.join(os.path.dirname(__file__), "..", "apps", "spad")


def _keys():
    names = set()
    for path in glob.glob(APPS + "/*.py"):
        with open(path) as f:
            names.update(re.findall(r"BUTTON_[A-Z0-9_]+", f.read()))
    return sorted(names)


NAMES = _keys()
KEYS = [getattr(B, n) for n in NAMES]
OFTEN = [B.BUTTON_UP, B.BUTTON_DOWN, B.BUTTON_LEFT, B.BUTTON_RIGHT, B.BUTTON_CENTER,
         B.BUTTON_CENTER, B.BUTTON_DOWN, B.BUTTON_SPACE, B.BUTTON_O, B.BUTTON_N]
WORDS = ["", "Rain", "the long way home", "don't", "x" * 60, "Caf\u00e9 \u2019til dawn", "a-b c,d!",
         "ABCDE-FGHIJ-KLMNO-PQRST-UVWXY", "2026-12-28 14:05", "  ", "light of the night"]


class Flat(tt.Screen):
    """A screen that keeps no picture, but is as strict as the PicoCalc's about what
    it is handed."""
    def __init__(self):
        self.size, self.background = tt.P(tt.SIDE, tt.SIDE), 0
        self.swaps = 0

    def erase(self):
        pass

    def whole(self, *vs):
        for v in vs:
            if type(v) is not int:
                raise TypeError("the screen was handed %r" % (v,))

    def fill_rectangle(self, pos, size, color):
        self.whole(pos.x, pos.y, size.x, size.y, color)

    def text(self, pos, text, color, size=1):
        self.whole(pos.x, pos.y, color, size)
        if type(text) is not str:
            raise TypeError("the screen was handed %r as text" % (text,))

    def circle(self, pos, r, color):
        self.whole(pos.x, pos.y, r, color)

    fill_circle = circle

    def swap(self):
        self.swaps += 1


class Typing:
    """Picoware's text screen with someone at it who types one of WORDS and saves,
    or gives up."""
    rnd = random

    def __init__(self, vm):
        self.vm = vm
        self.reset()

    def reset(self):
        self.title, self.response = "", ""
        self.is_finished = False
        self.text_cursor_position = 0

    def _auto_complete_suggestions(self):
        return []

    def run(self, swap=True, force=False, max_characters=0):
        k = self.vm.button
        if k == B.BUTTON_BACK:
            return False
        if k in (B.BUTTON_CENTER, B.BUTTON_ENTER):
            if self.rnd.random() < 0.7:
                self.response = self.rnd.choice(WORDS)[:max_characters or 999]
            self.is_finished = True
        return True


class Walk(tt.Base):
    STEPS, SEEDS, DAMAGED = 500, 12, 60

    def setUp(self):
        super().setUp()
        vm = self.vm
        bank = self.root + "/picoware/apps/spad"
        os.makedirs(bank)
        os.symlink(os.path.abspath(APPS + "/bank"), bank + "/bank")
        vm.draw = Flat()
        look.prompt = test_prompt.REAL_PROMPT
        vm.time, vm.wifi, vm.gmt_offset, vm.exits = tl.Clock(), tl.WiFi(), 0, 0
        vm.back = lambda: setattr(vm, "exits", vm.exits + 1)
        vm.input_manager = test_prompt.Input()
        vm.keyboard = Typing(vm)
        tl.Clock.reads0 = tl.NOW - 1
        a = self.a
        a.flush(True)
        st = a.store
        from spad import examples
        examples.add(st)                      # songs with chords, a guitar tab, a drum tab
        s = st.new_set("Friday")
        s["songs"] = [e["id"] for e in st.index()][:3]
        st.save_sets([s])
        for text in ("a line that got away", "Rust and rain"):
            st.add_idea(text, 1798000000, "2026-12")
        self.a = a = tl.Pad(vm)
        a.d = vm.draw
        self.keys = 0

    def tearDown(self):
        a = self.a
        for state in (a.wv, a.pk):
            for k in ("f", "f2"):
                if state and state.get(k):
                    state[k].close()
        look.prompt = test_prompt._draw_prompt
        shutil.rmtree(self.root)

    def press(self, b):
        self.vm.button = self.vm.input_manager.button = b
        tt.World.ms += 30
        self.a.tick()
        self.vm.button = self.vm.input_manager.button = -1
        self.keys += 1

    def somewhere(self, rnd):
        """Enter on some row of some blade: the way a person gets to every screen, without
        the long walk there."""
        a = self.a
        if a.mode != "blades" or a.pop or a.fedit:
            return
        blade = rnd.choice(a.blade_set())[0]
        rows = a.blade_items(blade)
        if rows:
            a.bi = [x[0] for x in a.blade_set()].index(blade)
            a.blade_enter(blade, rnd.randrange(len(rows)))

    def wander(self, seed, steps):
        rnd = Typing.rnd = random.Random(seed)
        a = self.a
        for n in range(steps):
            r = rnd.random()
            b = (rnd.choice(OFTEN) if r < 0.6 else B.BUTTON_BACK if r < 0.64 else rnd.choice(KEYS))
            try:
                if r > 0.88:
                    self.somewhere(rnd)
                self.press(b)
                for _ in range(rnd.choice((0, 0, 1, 3, 12))):  # time goes by: saves, runs, work in slices
                    tt.World.ms += rnd.choice((5, 40, 400, 3100))
                    a.tick()
            except Exception as e:
                name = [k for k in NAMES if getattr(B, k) == b]
                raise AssertionError("seed %d, key %d (%s) in %r: %s: %s" % (
                    seed, n, name, a.mode, type(e).__name__, e)) from e

    def sound(self):
        """What the card lists can be opened, sections and tabs and all."""
        st = self.a.store
        st._last = {}
        for e in st.index():
            s = st.load_song(e["id"])
            self.assertTrue(s, "a listed song cannot be opened: %r" % (e,))
            for cid in s["order"]:
                self.assertTrue(st.load_section(e["id"], cid), "a section of %r is gone" % e["t"])
            for tid in s["tabs"]:
                self.assertTrue(st.load_tab(e["id"], tid), "a tab of %r is gone" % e["t"])
        for x in st.sets():
            self.assertIsInstance(x["songs"], list)
        for i in st.list_ideas():
            self.assertIsInstance(i["text"], str)

    def test_keys_at_random_on_a_card_that_works(self):
        for seed in range(self.SEEDS):
            self.wander(seed, self.STEPS)
        self.sound()

    def test_keys_at_random_on_a_card_that_stops_writing(self):
        card = self.card
        real, real_fw = card.write, card.file_write
        state = {"n": 0}

        def write(path, data, mode="w"):
            state["n"] += 1
            return real(path, data, mode) if state["n"] % 7 else False  # every seventh fails

        def file_write(f, data, mode="w"):
            state["n"] += 1
            return real_fw(f, data, mode) if state["n"] % 7 else False
        card.write, card.file_write = write, file_write
        for seed in range(100, 100 + self.SEEDS // 2):
            self.wander(seed, self.STEPS)
        # (which songs are whole cannot be asked of a card that drops writes; that nothing
        # raised on the way is the point)

    # -- a card that someone edited by hand, or that lost power in the middle of a write
    JUNK = (None, 0, -1, 10 ** 9, 2.5, True, "", "x", "9" * 300, [], {}, [1], ["a", None], {"a": 1})

    def files(self):
        out = []
        for d, _, names in os.walk(self.root + "/picoware/songpad"):
            out += [os.path.join(d, n) for n in names if n.endswith(".json") or n == "track.bin"]
        return sorted(out)

    def damage(self, rnd, path):
        """One file, wrong in one way: cut short, emptied, another kind of thing in the
        place of one value, or a value gone."""
        if path.endswith(".bin"):            # the track: a line of JSON, then the waveform
            with open(path, "rb") as f:
                raw = f.read()
            head, _, rest = raw.partition(b"\n")
            how, doc = rnd.random(), json.loads(head)
            if how < 0.3:
                raw = raw[:rnd.randrange(len(raw))]
            else:
                k = rnd.choice(sorted(doc))
                if how < 0.5:
                    del doc[k]
                else:
                    doc[k] = rnd.choice(self.JUNK)
                raw = json.dumps(doc).encode() + b"\n" + rest
            with open(path, "wb") as f:
                f.write(raw)
            return
        with open(path) as f:
            text = f.read()
        how = rnd.random()
        if how < 0.15:
            text = text[:rnd.randrange(len(text) + 1)]
        elif how < 0.25:
            text = rnd.choice(("", "null", "[]", "{}", "3", '"x"', "\x00" * 40))
        else:
            doc = json.loads(text)
            spots = []          # every place a value sits: (the thing that holds it, its key)

            def walk(v):
                for k in (v if isinstance(v, dict) else range(len(v))):
                    spots.append((v, k))
                    if isinstance(v[k], (dict, list)):
                        walk(v[k])
            if isinstance(doc, (dict, list)):
                walk(doc)
            if not spots:
                return
            holder, k = rnd.choice(spots)
            if how < 0.4:
                del holder[k]
            else:
                holder[k] = rnd.choice(self.JUNK)
            text = json.dumps(doc)
        with open(path, "w") as f:
            f.write(text)

    def test_keys_at_random_on_a_card_with_damaged_files(self):
        a = self.a
        a.cfg["anim"] = "off"                # (so that there is a settings file to damage)
        a.save_cfg()
        a.open_song(self.sid)
        a.go("theme")                        # ... and what SongPad worked out about a song,
        for _ in range(4000):
            if not a.study:
                break
            self.idle(40)
        self.assertTrue(a.muse, "the song was not studied")
        a.back()
        self.start(quick=True)               # ... and what it heard in the song's track
        self.until()
        a.flush(True, "manual")
        a.close_song()
        keep = self.root + "-whole"
        shutil.copytree(self.root + "/picoware/songpad", keep)
        try:
            for seed in range(200, 200 + self.DAMAGED):
                rnd = random.Random(seed)
                shutil.rmtree(self.root + "/picoware/songpad")
                shutil.copytree(keep, self.root + "/picoware/songpad")
                if seed % 4 == 0:            # (now and then with the lock on)
                    cfg = self.root + "/picoware/songpad/settings.json"
                    with open(cfg) as f:
                        had = json.load(f)
                    had["lock"] = lock.new()[0]
                    with open(cfg, "w") as f:
                        json.dump(had, f)
                for path in rnd.sample(self.files(), rnd.choice((1, 1, 2, 4))):
                    self.damage(rnd, path)
                try:
                    self.a = tl.Pad(self.vm)   # SongPad is opened on this card
                except OSError as e:
                    if str(e) == "lock":       # a lock that is damaged stays shut: SongPad
                        continue               # says so and does not start
                    raise
                except Exception as e:
                    raise AssertionError("seed %d: SongPad does not start: %s: %s" % (
                        seed, type(e).__name__, e)) from e
                self.a.d = self.vm.draw
                self.wander(seed, 150)
        finally:
            shutil.rmtree(keep)


    # -- a card that is encrypted (vault.py)
    PHRASE = "nobody types this by chance"

    def answer(self, text):
        """Type into the prompt that is open."""
        a = self.a
        self.assertEqual(a.mode, "ask")
        a.finish_ask(text)
        for _ in range(5000):
            if not a.vt or a.vt["m"] not in ("wait", "work"):
                break
            self.idle(30)

    def encrypt(self):
        a = self.a
        a.setup_change("vault")
        self.press(B.BUTTON_CENTER)
        self.answer(self.PHRASE)
        self.answer(self.PHRASE)
        self.assertEqual(a.vt["m"], "done")
        self.press(B.BUTTON_CENTER)
        self.assertTrue(a.store.box)

    def open_card(self):
        """SongPad is opened on the encrypted card, and the passphrase typed."""
        self.a = a = tl.Pad(self.vm)
        a.d = self.vm.draw
        self.assertEqual(a.mode, "vault")
        self.press(B.BUTTON_CENTER)
        self.answer(self.PHRASE)
        if a.vt and a.vt["m"] == "done":
            self.press(B.BUTTON_CENTER)
        return a

    def test_keys_at_random_on_an_encrypted_card(self):
        high, vault.HIGH = vault.HIGH, vault.LOW
        try:
            self.encrypt()
            for seed in range(300, 300 + self.SEEDS // 2):
                self.wander(seed, self.STEPS)
                if seed % 2:
                    self.a.flush(True)
                    a = self.open_card()   # closed and opened again: the passphrase
                    self.assertEqual((a.mode, bool(a.store.box)), ("blades", True))
            self.a.flush(True)
            self.sound()
            for path in self.files():       # and nothing of SongPad's is left plain
                if path.endswith(".json"):
                    with open(path, "rb") as f:
                        self.assertEqual(f.read(4), b"SPV1", path)
        finally:
            vault.HIGH = high

    def test_keys_at_random_on_an_encrypted_card_with_damaged_files(self):
        high, vault.HIGH = vault.HIGH, vault.LOW
        self.encrypt()
        self.a.flush(True)
        keep = self.root + "-whole"
        shutil.copytree(self.root + "/picoware/songpad", keep)
        try:
            opened = 0
            for seed in range(400, 400 + self.DAMAGED // 2):
                rnd = random.Random(seed)
                shutil.rmtree(self.root + "/picoware/songpad")
                shutil.copytree(keep, self.root + "/picoware/songpad")
                for path in rnd.sample(self.files(), rnd.choice((1, 1, 2, 4))):
                    with open(path, "rb") as f:
                        raw = bytearray(f.read())
                    how = rnd.random()
                    if how < 0.3:
                        raw = raw[:rnd.randrange(len(raw))]
                    elif how < 0.4:
                        raw = bytearray(rnd.choice((b"", b"SPV1", b"{}", b"[]", b"\x00" * 40)))
                    else:
                        at = rnd.randrange(len(raw))
                        raw[at] = raw[at] ^ rnd.choice((1, 0x20, 0xFF))
                    with open(path, "wb") as f:
                        f.write(raw)
                try:
                    self.a = a = tl.Pad(self.vm)
                    a.d = self.vm.draw
                    if a.mode == "vault":      # (not, when the settings were made plain "{}")
                        self.press(B.BUTTON_CENTER)
                        self.answer(self.PHRASE)
                    opened += bool(a.store.box)
                except OSError as e:
                    if str(e) == "vault":      # nothing left tells the card's key: SongPad
                        continue               # says so and does not start
                    raise
                except Exception as e:
                    raise AssertionError("seed %d: SongPad does not start: %s: %s" % (
                        seed, type(e).__name__, e)) from e
                self.wander(seed, 150)
            self.assertGreater(opened, self.DAMAGED // 2 - 4)  # (damage seldom reaches the key)
        finally:
            vault.HIGH = high
            shutil.rmtree(keep)


if __name__ == "__main__":
    unittest.main()
