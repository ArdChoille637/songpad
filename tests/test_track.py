"""The Track screen (scr_wave.py) in the app itself, with stand-ins for the card, the
sound and the display. The display keeps every pixel, so that what is on it after many
small redraws can be held against a redraw of the whole screen."""
import gc, os, random, shutil, struct, sys, tempfile, time, unittest
sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "apps"))
import test_prompt  # noqa: F401  (sets up stand-ins for the picoware modules)
import test_wave as tw
from spad import loud, ui, wave, wave_view
from spad.app import App

B = test_prompt.buttons
ENTER, BACK, LEFT, RIGHT, DOWN = B.BUTTON_CENTER, B.BUTTON_BACK, B.BUTTON_LEFT, B.BUTTON_RIGHT, B.BUTTON_DOWN
KEY_M, KEY_O, KEY_T, KEY_B = B.BUTTON_M, B.BUTTON_O, B.BUTTON_T, B.BUTTON_B


class P:
    def __init__(self, x, y):
        self.x, self.y = x, y


ui.Vector = P   # (the stand-in module only hands out numbers)
if not hasattr(gc, "mem_free"):
    gc.mem_free = lambda: 400000   # as on a PicoCalc with the app loaded
if not hasattr(time, "ticks_add"):
    time.ticks_add = lambda t, ms: t + ms
SIDE = 320


class World:
    """Time in this test world, in ms. It moves only when something takes time."""
    ms = 0.0


class Font:
    def __init__(self, w, h):
        self.width, self.height, self.spacing = w, h, 1


class Screen:
    """Picoware's display: one picture that is drawn into, and sent as a whole."""
    FONTS = {0: Font(5, 8), 1: Font(6, 12), 2: Font(10, 16), 4: Font(16, 24)}
    costs = (0.0, 0.0, 0.0)  # ms for a rectangle, a letter, sending the picture

    def __init__(self):
        self.size = P(SIDE, SIDE)
        self.background = 0
        self.px = [0] * (SIDE * SIDE)
        self.erases = self.swaps = self.calls = 0

    def get_font(self, size=1):
        return self.FONTS[size]

    def erase(self):
        self.px = [self.background] * (SIDE * SIDE)
        self.erases += 1
        World.ms += 40 * self.costs[0]

    def fill_rectangle(self, pos, size, color):
        self.calls += 1
        World.ms += self.costs[0]
        x0, x1 = max(0, pos.x), min(SIDE, pos.x + size.x)
        if x1 > x0:
            for y in range(max(0, pos.y), min(SIDE, pos.y + size.y)):
                self.px[y * SIDE + x0:y * SIDE + x1] = [color] * (x1 - x0)

    def text(self, pos, text, color, size=1):
        """Letters leave what is between their strokes as it was."""
        self.calls += 1
        World.ms += self.costs[1] * len(text)
        f = self.FONTS[size]
        for k, ch in enumerate(text):
            for dy in range(f.height):
                for dx in range(f.width):
                    x, y = pos.x + k * (f.width + 1) + dx, pos.y + dy
                    if (dx * 7 + dy * 3 + ord(ch)) % 3 == 0 and 0 <= x < SIDE and 0 <= y < SIDE:
                        self.px[y * SIDE + x] = color * 1000 + 1

    def swap(self):
        self.swaps += 1
        World.ms += self.costs[2]


class Card:
    """Picoware's card, in a folder. `seen`: every file it was asked about, in order."""
    def __init__(self, root):
        self.r, self.free, self.full_at, self.wrote = root, 10 ** 9, None, 0
        self.seen = []

    used = property(lambda self: len(self.seen))

    def p(self, path):
        self.seen.append(path)
        return self.r + path
    def exists(self, path): return os.path.exists(self.p(path))
    def size(self, path): return os.path.getsize(self.p(path))
    def mkdir(self, path): os.mkdir(self.p(path)); return True
    def listdir(self, path): return os.listdir(self.p(path)) if self.exists(path) else []
    def remove(self, path): os.remove(self.p(path)); return True
    def rmdir(self, path): os.rmdir(self.p(path)); return True
    def free_space(self): return self.free

    def read(self, path, mode="r", index=0, count=0):
        with open(self.p(path), "r" if mode == "r" else "rb") as f:
            f.seek(index)
            return f.read(count) if count else f.read()

    def write(self, path, data, mode="w"):
        with open(self.p(path), mode if mode in ("w", "a") else "ab") as f:
            f.write(data)
        return True

    def read_directory(self, path):
        d = self.p(path)
        return [{"filename": n, "is_directory": os.path.isdir(os.path.join(d, n)),
                 "size": os.path.getsize(os.path.join(d, n))} for n in os.listdir(d)]

    def file_open(self, path):
        if not self.exists(path):
            open(self.p(path), "wb").close()
        return open(self.p(path), "r+b")

    def file_readinto(self, f, buf):
        self.seen.append("(an open file)")
        World.ms += 12       # (the card takes its time)
        return f.readinto(buf)
    def file_seek(self, f, at): f.seek(at); return True
    def file_close(self, f): f.close()

    def file_write(self, f, data, mode="w"):
        self.seen.append("(an open file)")
        self.wrote += len(data)
        World.ms += 40
        if self.full_at is not None and self.wrote > self.full_at:
            return False
        f.write(data)
        f.flush()
        return True


class Sound:
    def __init__(self):
        self.played, self.length, self.t0 = [], 0, None

    def play_wav(self, path):
        self.played.append(path)
        self.t0 = World.ms
        return True

    def stop(self):
        self.t0 = None

    @property
    def is_playing(self):
        return self.t0 is not None and World.ms - self.t0 < self.length


class VM:
    def __init__(self, root):
        self.button = -1
        self.draw, self.storage, self.audio = Screen(), Card(root), Sound()
        self.low_power_mode_allowed = True

    def reset_input(self):
        self.button = -1


class Pad(App):
    def now(self):
        return int(World.ms)

    def since(self, t0):
        return int(World.ms) - t0


_made = {}


def quiet_track():
    """Half a minute that goes from 3/4 at 98 to 4/4 at 100 and says so in its marks,
    at an eighth of full scale."""
    if "q" not in _made:
        x, _, _, cut = tw.changing(6, 8)
        _made["q"] = tw.wav([v / 8 for v in x], 16, 2,
                            tail=tw.marked([(0, "Tempo: 98.0"), (cut, "Tempo: 100.0")]))
    return _made["q"]


def loud_track():
    if "l" not in _made:
        _made["l"] = tw.wav(tw.track(100, 8)[0], 16, 1)
    return _made["l"]


class Base(unittest.TestCase):
    WAV = staticmethod(quiet_track)
    LINES = ["I am a poor wayfaring stranger", "Traveling through this world of woe",
             "There's no sickness, toil nor danger", "In that bright land to which I go",
             "I'm going there to see my father", "I'm going there no more to roam"]

    def setUp(self):
        World.ms = 1000.0
        Screen.costs = (0.0, 0.0, 0.0)
        self.root = tempfile.mkdtemp()
        os.makedirs(self.root + "/picoware")
        os.makedirs(self.root + "/music")
        with open(self.root + "/music/take 3 (rough mix).wav", "wb") as f:
            f.write(self.WAV())
        self.vm = VM(self.root)
        self.a = a = Pad(self.vm)
        self.card, self.d, self.snd = self.vm.storage, self.vm.draw, self.vm.audio
        song = a.store.new_song("Wayfaring Stranger", "D")
        sec = a.store.new_section(song, "verse")
        sec["lines"] = [{"t": t, "c": []} for t in self.LINES]
        a.store.save_section(song["id"], sec)
        a.store.save_song(song)
        a.open_song(song["id"])
        self.sid = song["id"]

    def tearDown(self):
        w = self.a.wv
        for k in ("f", "f2"):
            if w and w.get(k):
                w[k].close()
        shutil.rmtree(self.root)

    # -- what a person does
    def key(self, b):
        self.vm.button = b
        self.a.tick()
        self.vm.button = -1

    def idle(self, ms=0, ticks=1):
        for _ in range(ticks):
            World.ms += ms
            self.a.tick()

    def start(self, quick=False):
        """Song blade > Track + lyrics, the file, how to listen."""
        a = self.a
        a.go("wave")
        self.idle()
        self.assertEqual(a.wv["m"], "pick")
        a.sel = a.wv["list"].index([x for x in a.wv["list"] if x[-1] != "/"][0])
        self.key(ENTER)
        if quick:
            self.key(DOWN)
        self.key(ENTER)

    def until(self, mode="view"):
        a = self.a
        for _ in range(4000):
            if a.wv["m"] == mode:
                break
            self.idle()
        self.assertEqual(a.wv["m"], mode)

    def open(self, quick=False):
        """... and on until it has listened (and made its copy)."""
        self.start(quick)
        self.until()
        self.snd.length = self.a.wv["r"]["ms"]
        return self.a.wv

    def pick(self, start):
        """Choose the row of the open menu that starts like this."""
        rows = [t for t, _ in self.a.pop["i"]]
        i = [k for k, t in enumerate(rows) if t.startswith(start)]
        self.assertTrue(i, rows)
        self.a.pop["s"] = i[0]
        self.key(ENTER)

    def copies(self):
        return [n for n in os.listdir(self.root + "/music") if loud.is_copy(n)]


def light_track():
    """One that Picoware plays easily as it is: one channel, 16 bits, a low rate, loud,
    and its sound starts on a block of the card."""
    if "e" not in _made:
        _made["e"] = tw.wav(tw.track(100, 8)[0], 16, 1, extra=b"JUNK" + struct.pack("<I", 460) + bytes(460))
    return _made["e"]


class TheCopy(Base):
    def test_a_quiet_track_gets_a_copy_and_that_is_what_plays(self):
        self.open()
        c = self.a.song["wav"]
        self.assertEqual(c["p"], "/music/take 3 (rough mix).wav")
        self.assertEqual(self.copies(), [c["l"].split("/")[-1]])
        self.assertIn("Copy to play made in", self.a.msg)
        self.assertIn("+18 dB", self.a.msg)
        self.assertLessEqual(len(self.a.msg), 37)
        # the copy is a WAV of the same length with one channel, laid out for the
        # card, and loud
        data = self.card.read(c["l"], "rb")
        info = wave.parse(lambda at, n: data[at:at + n], len(data))
        src = self.WAV()
        was = wave.parse(lambda at, n: src[at:at + n], len(src))
        self.assertEqual(was[:3], (tw.RATE, 2, 16))
        self.assertEqual(info, (tw.RATE, 1, 16, 512, was[4] // 2))
        self.assertTrue(loud.light(info))
        self.assertEqual(self.card.size(c["l"]), loud.size(was))
        self.key(ENTER)
        self.assertEqual(self.snd.played, [c["l"]])
        self.key(ENTER)
        # it is saved with the song, and it is not offered as a track to pick
        self.assertEqual(self.a.store.load_song(self.sid)["wav"]["l"], c["l"])
        self.key(KEY_O)
        self.pick("Another file")
        self.assertEqual([x for x in self.a.wv["list"] if x[-1] != "/"][0].split("\t")[0],
                         "take 3 (rough mix).wav")
        self.assertEqual(len([x for x in self.a.wv["list"] if x[-1] != "/"]), 1)

    def test_quick_listening_makes_the_same_copy(self):
        self.open(quick=True)
        c = self.a.song["wav"]
        self.assertEqual(self.card.size(c["l"]), loud.size(tw.info(self.WAV())))

    def test_back_leaves_the_copy_out_and_the_menu_makes_it_later(self):
        a = self.a
        self.start()
        self.until("copy")
        self.idle()   # the bar is on the screen, the copy has begun
        self.assertEqual(len(self.copies()), 1)
        self.key(BACK)
        self.assertEqual((a.wv["m"], self.copies()), ("view", []))
        self.assertNotIn("l", a.song["wav"])
        self.assertIn("O makes one", a.msg)
        self.assertLessEqual(len(a.msg), 37)
        self.snd.length = a.wv["r"]["ms"]
        self.key(ENTER)
        self.assertEqual(self.snd.played, ["/music/take 3 (rough mix).wav"])
        self.key(ENTER)
        # listening again does not start it again by itself
        self.key(KEY_O)
        self.pick("Listen again: quick")
        self.idle()
        self.until()
        self.assertEqual(self.copies(), [])
        # ... nor does coming back to the song later
        self.key(BACK)
        a.go("wave")
        self.idle()
        self.assertEqual((a.wv["m"], self.copies()), ("view", []))
        # ... but the menu does
        self.key(KEY_O)
        self.pick("Make a copy to play (+18 dB)")
        self.idle()
        self.until()
        self.assertEqual(len(self.copies()), 1)
        self.assertEqual(a.song["wav"].get("l", "")[-12:], self.copies()[0])
        self.assertNotIn("o", a.song["wav"])

    def test_the_menu_goes_back_to_the_file_itself(self):
        self.open()
        self.key(KEY_O)
        self.pick("Play the file itself")
        self.assertEqual(self.copies(), [])
        self.assertNotIn("l", self.a.song["wav"])
        self.key(ENTER)
        self.assertEqual(self.snd.played, ["/music/take 3 (rough mix).wav"])

    def test_a_copy_that_is_there_already_is_used(self):
        self.open()
        first = self.a.song["wav"]["l"]
        wrote = self.card.wrote
        self.key(KEY_O)
        self.pick("Listen again: accurate")
        self.idle()
        self.until()
        self.assertEqual(self.a.song["wav"]["l"], first)
        self.assertEqual(self.card.wrote, wrote)
        # ... and the song on the card says so, whenever SongPad is closed
        self.assertEqual(self.a.store.load_song(self.sid)["wav"].get("l"), first)

    def test_a_copy_that_was_taken_off_the_card_is_not_missed(self):
        self.open()
        os.remove(self.root + self.a.song["wav"]["l"])
        self.key(ENTER)
        self.assertEqual(self.snd.played, ["/music/take 3 (rough mix).wav"])
        self.assertNotIn("l", self.a.song["wav"])

    def test_a_card_without_room_or_one_that_stops(self):
        self.vm.storage.free = 1000000
        self.open()
        self.assertEqual(self.copies(), [])
        self.assertIn("No room", self.a.msg)
        self.assertLessEqual(len(self.a.msg), 37)
        self.vm.storage.free = 10 ** 9
        self.vm.storage.full_at = 100000
        self.key(KEY_O)
        self.pick("Make a copy to play")
        self.idle()
        self.until()
        self.assertEqual(self.copies(), [])          # what was written is taken off again
        self.assertIn("Could not write", self.a.msg)
        self.assertNotIn("l", self.a.song["wav"])

    def test_deleting_the_song_takes_its_copy_along(self):
        self.open()
        self.key(BACK)
        self.assertEqual(len(self.copies()), 1)
        self.a.store.delete_song(self.sid)
        self.assertEqual(self.copies(), [])
        self.assertTrue(os.path.exists(self.root + "/music/take 3 (rough mix).wav"))

    def test_only_its_own_copy_is_ever_named_in_a_song(self):
        ok = self.a.store._wav_ok
        base = {"p": "/music/a.wav"}
        self.assertTrue(ok(dict(base, l="/music/sp0a1b2c.wav", o=1, v=2)))
        for bad in ("/music/a.wav", "/other/sp0a1b2c.wav", "/music/../sp0a1b2c.wav", "/music/sp0a1b2c.txt",
                    "sp0a1b2c.wav", 7, "/picoware/songpad/index.json"):
            self.assertFalse(ok(dict(base, l=bad)), bad)
        self.assertFalse(ok(dict(base, o="1")))
        self.assertFalse(ok(dict(base, v="2")))

    def test_while_it_plays_songpad_leaves_the_card_alone(self):
        # (Picoware reads the sound from the card on its other core: whatever
        # SongPad read or wrote then would hold that up)
        w = self.open()
        self.key(ENTER)
        used = self.card.used
        for _ in range(40):
            self.idle(50)
        self.key(KEY_M)
        self.idle(50, 10)
        self.assertNotEqual(w["t0"], None)
        self.assertEqual(self.card.used, used)


class ATrackFromBefore(Base):
    """A song that got its track in SongPad 2.0 to 2.4: its copy, if it has one, was
    made for loudness alone, as heavy to play as the track."""

    def before(self, **kw):
        self.open()
        a = self.a
        c = a.song["wav"]
        old = c.pop("l")
        c.pop("v", None)
        with open(self.root + old, "wb") as f:      # as 2.4 wrote it: 44 bytes, then stereo
            f.write(loud_track()[:44] + bytes(7000))
        c.update(kw)
        if kw.get("l") == "old":
            c["l"] = old
        a.save_song()
        self.key(BACK)
        return old

    def test_its_old_copy_is_replaced_by_one_that_plays(self):
        old = self.before(l="old")
        a = self.a
        a.go("wave")
        self.idle()
        self.assertEqual(a.wv["m"], "copy")
        self.until()
        c = a.song["wav"]
        self.assertEqual((c["l"], c["v"]), (old, 2))
        self.assertEqual(self.card.size(old), loud.size(tw.info(self.WAV())))
        self.snd.length = a.wv["r"]["ms"]
        self.key(ENTER)
        self.assertEqual(self.snd.played, [old])
        self.key(ENTER)
        # ... once: the next time the song's track opens at once
        self.key(BACK)
        wrote = self.card.wrote
        a.go("wave")
        self.idle()
        self.assertEqual(a.wv["m"], "view")
        self.assertEqual(self.card.wrote, wrote)

    def test_the_file_itself_was_chosen_for_its_loudness_only(self):
        self.before(o=1)
        a = self.a
        a.go("wave")
        self.idle()
        self.assertEqual(a.wv["m"], "copy")
        self.until()
        self.assertEqual((a.song["wav"].get("o"), a.song["wav"]["v"]), (None, 2))
        self.assertEqual(len(self.copies()), 1)


class ALoudTrack(Base):
    WAV = staticmethod(loud_track)

    def test_gets_a_copy_too_because_of_how_the_file_is_laid_out(self):
        self.open()
        c = self.a.song["wav"]
        self.assertEqual(self.copies(), [c["l"].split("/")[-1]])
        self.assertIn("Copy to play made in", self.a.msg)
        self.assertNotIn("dB", self.a.msg)
        data = self.card.read(c["l"], "rb")
        self.assertTrue(loud.light(tw.info(data)))
        # as loud as it was
        was = tw.info(self.WAV())
        self.assertEqual(tw.info(data)[4], was[4])
        src = struct.unpack("<2000h", self.WAV()[was[3] + 8000:was[3] + 12000])
        got = struct.unpack("<2000h", data[512 + 8000:512 + 12000])
        self.assertAlmostEqual(sum(abs(v) for v in got) / sum(abs(v) for v in src), 1, delta=0.02)
        self.key(KEY_O)
        self.pick("Play the file itself")
        self.key(KEY_O)
        self.pick("Make a copy to play")
        self.idle()
        self.until()
        self.assertEqual(len(self.copies()), 1)


class ALightTrack(Base):
    WAV = staticmethod(light_track)

    def test_is_played_as_it_is(self):
        self.open()
        self.assertEqual(self.copies(), [])
        self.assertIn("Heard in", self.a.msg)
        self.key(KEY_O)
        self.assertFalse([t for t, _ in self.a.pop["i"] if "copy" in t or "itself" in t])
        self.key(BACK)
        self.key(ENTER)
        self.assertEqual(self.snd.played, ["/music/take 3 (rough mix).wav"])
        self.key(ENTER)
        # ... and SongPad does not look at the file again each time the track opens
        self.key(BACK)
        used = self.card.used
        self.a.go("wave")
        self.idle()
        self.assertEqual(self.a.wv["m"], "view")
        self.assertNotIn("/music/take 3 (rough mix).wav", self.card.seen[used:])


class ThePage(Base):
    def test_a_page_is_whole_bars_and_the_bars_of_both_parts_are_on_it(self):
        w = self.open()
        g = w["g"]
        self.assertEqual(w["n"], 4)
        self.assertEqual(wave_view.page(self.a, 0.0), (0, 4))
        self.assertEqual(wave_view.page(self.a, g.bar_at(4) + 1), (4, 8))
        # where the track goes from 3 to 4 beats in a bar, the bar says so
        self.key(RIGHT)
        self.key(RIGHT)
        self.key(RIGHT)
        self.key(RIGHT)
        self.key(RIGHT)
        self.key(RIGHT)
        pg = w["pg"]
        self.assertEqual((pg["a"], pg["b"]), (4, 8))
        self.assertEqual([t for _, t in pg["lab"]], ["5", "6", "7: 4 beats", "8"])
        # bar lines where the bars are, beat lines between them
        xs = [x for x in range(SIDE) if pg["mk"][x] == 2]
        self.assertEqual(len(xs), 4)
        self.assertEqual(xs[0], 0)
        self.assertEqual(sum(1 for x in range(SIDE) if pg["mk"][x] == 1), 2 + 2 + 3 + 3)
        # 3/4 at 98 and 4/4 at 100 take up the room their time takes
        self.assertAlmostEqual((xs[1] - xs[0]) / (xs[3] - xs[2]), (3 * 60 / 98) / (4 * 60 / 100), delta=0.05)
        # the waveform fills the strip though the file is quiet
        self.assertGreater(max(pg["ht"]), 30)

    def test_the_header_shows_the_tempo_of_the_part(self):
        w = self.open()
        g = w["g"]
        self.assertAlmostEqual(g.bpm(1000.0), 98, delta=0.1)
        self.assertAlmostEqual(g.bpm(g.bar_at(7) + 10), 100, delta=0.1)


class Playing(Base):
    def picture(self):
        return list(self.d.px)

    def whole(self):
        """The screen as a redraw of everything would make it, at this very moment."""
        w = self.a.wv
        w["scr"], w["soft"] = None, False
        self.a.scr().draw(self.a)
        return list(self.d.px)

    def test_small_redraws_leave_the_same_picture_as_a_whole_one(self):
        w = self.open()
        self.key(RIGHT)
        self.key(KEY_B)            # the lyrics start at bar 2
        self.key(ENTER)
        w["lag"] = w["slow"] = 0   # (drawing takes no time in this test)
        r = random.Random(4)
        pages, whole, steps = set(), 0, 0
        while w["t0"] is not None and steps < 600:
            before = self.d.erases
            for _ in range(r.choice((1, 1, 2, 5))):    # some redraws on top of each other
                self.idle(r.choice((15, 40, 90, 140, 260)))
            whole += self.d.erases - before
            if w["t0"] is None:
                break
            steps += 1
            small = self.picture()
            self.assertEqual(small, self.whole(), "after %d ms" % self.a.since(w["t0"]))
            pages.add(w["scr"]["a"])
        self.assertEqual(w["t0"], None)              # to the end of the track
        self.assertGreater(steps, 100)
        self.assertEqual(sorted(pages), [0, 4, 8, 12])
        # everything was drawn again only where a page turned or the tempo changed
        # (and once when it stopped)
        self.assertLessEqual(whole, len(pages) + 2)

    def test_between_two_pages_little_is_drawn(self):
        w = self.open()
        Screen.costs = (0.04, 0.05, 25.0)   # about what the PicoCalc takes
        self.key(ENTER)
        full = self.d.calls
        self.assertGreater(full, 150)
        e0, s0, c0, t0 = self.d.erases, self.d.swaps, self.d.calls, World.ms
        ticks = 0
        while World.ms - t0 < 6000:
            self.idle(2)
            ticks += 1
        pages = self.d.erases - e0
        self.assertLessEqual(pages, 1)               # 4 bars of 3/4 at 98 take 7.3 s
        frames = self.d.swaps - s0
        self.assertLess(frames, ticks / 3)           # nothing new: nothing sent
        self.assertGreater(frames, 60)               # the line moves 2 pixels at a time
        self.assertLess((self.d.calls - c0 - pages * full) / frames, 8)
        self.assertLess(w["lag"], 40)

    def test_the_play_line_is_where_the_sound_is(self):
        w = self.open()
        Screen.costs = (0.04, 0.05, 25.0)
        self.key(ENTER)
        t0 = World.ms
        scr = self.a.scr()
        worst = 0
        while World.ms - t0 < 20000:
            self.idle(3)
            if w["t0"] is None or not w["scr"]:
                continue
            pg, c = w["pg"], w["scr"]["c"]
            # the time the line stands for, against the time that is heard now
            at = pg["t0"] + (c + 0.5) * (pg["t1"] - pg["t0"]) / len(pg["ht"])
            worst = max(worst, abs(at - (World.ms - t0)))
        per = (w["pg"]["t1"] - w["pg"]["t0"]) / len(w["pg"]["ht"])
        self.assertLess(worst, per + 45)             # a column and a redraw at most

    def test_the_track_ends_and_says_so_when_the_sound_fell_behind(self):
        w = self.open()
        self.key(ENTER)
        self.idle(w["r"]["ms"] - 2000)
        self.idle(50, 60)
        self.assertEqual(w["t0"], None)
        self.assertNotIn("behind", self.a.msg)
        self.snd.length = w["r"]["ms"] + 700         # the card could not keep up
        self.key(ENTER)
        self.idle(w["r"]["ms"] - 2000)
        self.idle(50, 50)
        self.assertNotEqual(w["t0"], None)           # it is let to play out
        self.idle(50, 20)
        self.assertEqual(w["t0"], None)
        self.assertIn("The sound fell 7", self.a.msg)
        self.assertIn("ms behind the picture", self.a.msg)

    def test_low_power_mode_stays_off_while_it_listens_copies_and_plays(self):
        a = self.a
        self.start()
        seen = set()
        for _ in range(4000):
            if a.wv["m"] == "view":
                break
            self.idle()
            seen.add((a.wv["m"], self.vm.low_power_mode_allowed))
        self.assertEqual(seen - {("view", False)}, {("scan", False), ("copy", False)})
        self.key(ENTER)
        self.idle(100, 5)
        self.assertFalse(self.vm.low_power_mode_allowed)
        self.key(ENTER)
        self.key(LEFT)             # (Picoware cannot be asked: it is given back at the next key)
        self.assertTrue(self.vm.low_power_mode_allowed)


class TheKeys(Base):
    def test_m_moves_beat_one_of_the_part_under_the_line(self):
        w = self.open()
        self.assertEqual(w["g"].table(), [[0, 3, 0], [18, 4, 0]])
        self.key(KEY_M)
        self.assertEqual(self.a.song["wav"]["x"], [[0, 3, 1], [18, 4, 0]])
        for _ in range(8):
            self.key(RIGHT)
        self.key(KEY_M)
        self.assertEqual(self.a.song["wav"]["x"], [[0, 3, 1], [18, 4, 1]])

    def test_the_bars_menu_sets_beats_in_a_bar_and_starts_and_joins_parts(self):
        w = self.open()
        self.key(KEY_O)
        self.pick("Bars and time signature here")
        self.pick("3 beats in a bar here")
        self.pick("4")
        self.assertEqual(self.a.song["wav"]["x"], [[0, 4, 2], [18, 4, 0]])
        for _ in range(8):
            self.key(RIGHT)
        self.key(KEY_O)
        self.pick("Bars and time signature here")
        self.pick("Join this part")
        self.assertEqual(len(self.a.song["wav"]["x"]), 1)
        self.key(KEY_O)
        self.pick("Bars and time signature here")
        self.pick("A new part starts at bar")
        self.assertEqual(len(self.a.song["wav"]["x"]), 2)
        self.key(KEY_O)
        self.pick("Bars and time signature here")
        self.pick("Bars as SongPad heard them")
        self.assertNotIn("x", self.a.song["wav"])
        self.assertEqual(w["g"].table(), [[0, 3, 0], [18, 4, 0]])

    def test_half_and_double_tempo_keep_the_bars_set_by_hand(self):
        w = self.open()
        self.key(KEY_M)
        self.key(KEY_O)
        self.pick("Double tempo")
        self.assertEqual(self.a.song["wav"]["h"], 1)
        self.assertEqual(self.a.song["wav"]["x"], [[0, 3, 2], [36, 4, 0]])
        self.key(KEY_O)
        self.pick("Half tempo")
        self.assertEqual(self.a.song["wav"]["h"], 0)
        self.assertEqual(self.a.song["wav"]["x"], [[0, 3, 1], [18, 4, 0]])

    def test_the_marks_of_the_file_can_be_left_out(self):
        w = self.open()
        self.assertTrue(w["r"].get("bar"))
        self.key(KEY_O)
        self.pick("Listen again: not the file's marks")
        self.idle()
        self.until()
        self.assertFalse(self.a.wv["r"].get("bar"))
        self.assertEqual(self.a.song["wav"]["k"], 1)

    def test_tapping_times_the_lines(self):
        w = self.open()
        self.key(KEY_T)
        self.assertEqual(w["tap"], [])
        for _ in range(3):
            self.idle(1500)
            self.key(KEY_T)
        self.key(ENTER)
        self.assertEqual(len(self.a.song["wav"]["m"]), 3)
        self.assertIn("3 lines timed", self.a.msg)

    def test_leaving_saves_what_was_changed(self):
        self.open()
        self.key(KEY_M)
        self.key(BACK)
        self.assertEqual(self.a.wv, None)
        self.assertEqual(self.a.store.load_song(self.sid)["wav"]["x"], [[0, 3, 1], [18, 4, 0]])


if __name__ == "__main__":
    unittest.main()
