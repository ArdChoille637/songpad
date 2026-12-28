"""Timing of the metronome, the chart play-along and tab playback.

On the PicoCalc one full redraw of the screen takes over 100 ms, and Picoware calls the
app once per pass of its main loop. Up to SongPad 1.5 a click or note sounded whenever
the app next noticed that its time had come, and redraws ran whether or not there was
time for them, so the gaps between sounds varied.

These tests run the real screen code against a stand-in world with its own clock, in
which a redraw, a tone, starting a sample and tidying memory each take time, and the
pauses between two calls of the app are uneven. They check that every sound starts at
its time on the grid."""
import gc, os, random, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "apps"))
import test_prompt  # noqa: F401  (sets up stand-ins for the picoware modules)
from spad import clock, tabs
from spad.app import App
from spad import scr_metro, scr_chart, scr_tab

buttons = test_prompt.buttons

SPACE, BACK, UP, M = buttons.BUTTON_SPACE, buttons.BUTTON_BACK, buttons.BUTTON_UP, buttons.BUTTON_M


class World:
    """Time in this test world, in microseconds. Reading the clock takes a moment too,
    which is also what lets a loop that waits for a time come to an end."""
    us = 0

    @classmethod
    def ms(cls):
        cls.us += 30
        return cls.us // 1000

    @classmethod
    def spend(cls, ms):
        cls.us += int(ms * 1000)

    @classmethod
    def at(cls):
        return cls.us / 1000.0


class Input:
    def reset(self):
        pass


class VM:
    def reset_input(self):
        self.input_manager.reset()

    def __init__(self):
        self.button = -1
        self.input_manager = Input()


class Shell:
    """Just enough of the app to run a timed screen: the timing code is App's own."""
    tick = App.tick
    awake = App.awake
    power = App.power
    show = App.show
    spare = App.spare
    tidy = App.tidy
    draw_ms = App.draw_ms
    clock_start = App.clock_start
    clock_stop = App.clock_stop
    save_cfg = App.save_cfg
    SHOW_WAIT = App.SHOW_WAIT

    def __init__(self, module, mode, draw_cost=130, wav_cost=(10, 35), samples=True, seed=7):
        self.module, self.mode = module, mode
        self.vm = VM()
        self.rnd = random.Random(seed)
        self.draw_cost, self.wav_cost, self.samples = draw_cost, wav_cost, samples
        self.sounds = []   # (time it started, what)
        self.draws = []    # (start, end) of every redraw
        self.saves = 0     # autosave looks + settings writes while it should not
        self.cfg = {"click": 1}
        self.store, self.bad = self, False  # (the store's note that a write failed)
        self.clk, self.dt, self.ft, self.gt = None, 0, 125, 30
        self.tidied, self.dwait, self.fresh, self.cfg_late, self.tm = -1, None, False, False, None
        self.dirty, self.msg, self.pop, self.anim, self.song, self.run = False, "", None, None, None, None
        self.sound_ok = True
        self.held, self.wv, self.study, self.qr, self.pk, self.vt = False, None, None, None, None, None
        # metronome
        self.bpm, self.beat, self.dots, self.running = 120, 0, True, False
        self.taps, self.sig, self.sub, self.ramp = [], "4/4", 1, 0
        # chart
        self.pl, self.bpl, self.semis, self.sel = None, 1, 0, 0
        self.rows = []
        # tab
        self.tab, self.tbar, self.tstep, self.trow = None, 0, 0, 0
        self.tplay, self.tnext, self.tauto = None, None, False
        if hasattr(module, "enter"):
            module.enter(self)

    # -- what App would do, with a cost in test-world time
    def now(self):
        return World.ms()

    def since(self, t0):
        return World.ms() - t0

    def scr(self):
        return self.module

    def draw(self):
        self.dwait = None
        t0 = World.at()
        World.spend(self.draw_cost)
        self.draws.append((t0, World.at()))
        took = int(World.at() - t0)
        self.dt = max(took, (self.dt + took) // 2) if self.dt else took
        self.dirty = False
        if self.clk:
            self.clk.busy()

    def beep(self, lf, rf=0, ms=20):
        self.sounds.append((World.at(), lf))
        World.spend(ms)  # a tone blocks for its length
        return True

    def wav(self, stems, ms, cut=False):
        self.sounds.append((World.at(), stems))
        World.spend(self.rnd.uniform(*self.wav_cost))  # finding the file on the card
        return True

    def inst_on(self):
        return self.samples

    def flash(self, text):
        self.msg = text
        self.dirty = True

    def back(self):
        self.clock_stop()

    def chart_rows(self):
        return self.rows

    def save_settings(self, cfg):
        if self.clk is not None:
            self.saves += 1

    def autosave_tick(self):
        self.saves += 1

    def touch(self):
        pass

    def save_song(self):
        pass

    # -- Picoware's main loop
    def press(self, button):
        self.vm.button = button
        self.tick()
        self.vm.button = -1

    def loop(self, ms, idle=(1, 9), when=None):
        """Run for `ms` of test-world time. `when(now)` may return a key to press."""
        end = World.at() + ms
        while World.at() < end:
            key = when(World.at()) if when else None
            if key is not None:
                self.press(key)
            else:
                self.tick()
            World.spend(self.rnd.uniform(*idle))  # the rest of Picoware's pass


def lateness(sounds, first, steps):
    """How late each sound started, given when the first was due and the step lengths."""
    out, due = [], first
    for (t, _), iv in zip(sounds, steps):
        out.append(t - due)
        due += iv
    return out


class Base(unittest.TestCase):
    def setUp(self):
        self.saved = (clock._ms, clock._diff, clock._add, gc.collect)
        clock._ms, clock._diff, clock._add = World.ms, lambda a, b: a - b, lambda a, b: a + b
        gc.collect = lambda: World.spend(25)  # tidying memory takes a while on the device
        World.us = 5_000_000

    def tearDown(self):
        clock._ms, clock._diff, clock._add, gc.collect = self.saved

    def assertOnTheGrid(self, late, most=1.5):
        self.assertTrue(late, "nothing sounded")
        self.assertGreaterEqual(min(late), 0, "a sound came early")
        self.assertLess(max(late), most, "a sound came late: %s" % [round(x, 1) for x in late])


class TheClock(Base):
    def run_steps(self, c, iv, n, idle=(1, 9), work=None):
        rnd, times = random.Random(3), []
        while len(times) < n:
            k = c.step(iv)
            if k:
                times.append((World.at(), k))
                c.heard()
                if work:
                    work(len(times))
            World.spend(rnd.uniform(*idle))
        return times

    def test_steps_land_on_the_grid_whatever_the_pauses_between_looks(self):
        c = clock.Clock()
        c.start()
        first = c.due
        times = self.run_steps(c, 250, 200)
        self.assertOnTheGrid(lateness(times, first, [250] * 200))
        self.assertEqual((c.n, c.lost), (200, 0))
        self.assertLess(c.worst, 2)

    def test_no_drift_over_a_long_run(self):
        c = clock.Clock()
        c.start()
        first = c.due
        times = self.run_steps(c, 333, 600, idle=(0.5, 14))
        self.assertLess(abs(times[-1][0] - (first + 599 * 333)), 1.5)

    def test_a_late_step_does_not_push_the_ones_after_it(self):
        c = clock.Clock()
        c.start()
        first = c.due
        # after step 5 something takes 100 ms: step 6 is late, step 7 is on time again
        times = self.run_steps(c, 80, 12, work=lambda n: World.spend(100) if n == 5 else None)
        late = lateness(times, first, [80] * 12)
        self.assertGreater(late[5], 15)
        self.assertOnTheGrid(late[:5] + late[6:])

    def test_whole_steps_that_went_by_are_counted_not_played_in_a_burst(self):
        c = clock.Clock()
        c.start()
        first = c.due
        times = self.run_steps(c, 50, 10, work=lambda n: World.spend(230) if n == 3 else None)
        # the third step is at 100, then 230 ms pass: the steps at 150, 200 and 250 went
        # by, and the one at 300 is the step whose turn it is, some 30 ms late
        self.assertEqual([k for _, k in times], [1, 1, 1, 4, 1, 1, 1, 1, 1, 1])
        self.assertTrue(28 < times[3][0] - (first + 6 * 50) < 45)
        self.assertTrue(28 < c.worst < 45)
        # from there on every step is on its place on the grid again
        self.assertOnTheGrid([t - (first + (7 + i) * 50) for i, (t, _) in enumerate(times[4:])])

    def test_room_is_the_time_left_before_the_next_step_has_to_be_watched(self):
        c = clock.Clock()
        c.start(500)
        self.assertTrue(480 <= c.room() <= 500)
        World.spend(400)
        self.assertTrue(80 <= c.room() <= 100)
        c.stop()
        self.assertGreater(c.room(), 100000)

    def test_at_waits_for_a_time_that_is_close(self):
        c = clock.Clock()
        c.start()
        t = World.ms() + 5
        self.assertTrue(c.at(t))
        self.assertTrue(0 <= World.at() - t < 1)
        self.assertFalse(c.at(World.ms() + 300))

    def test_it_never_waits_long_for_a_step(self):
        c = clock.Clock()
        c.start(1000)
        t0 = World.at()
        self.assertEqual(c.step(100), 0)
        self.assertLess(World.at() - t0, 1)
        c.seen = World.ms() - 500  # as if the app had not looked for half a second
        c.step(100)
        self.assertLessEqual(c.gap, clock.GAP_MAX)


class Metronome(Base):
    def start(self, **kw):
        a = Shell(scr_metro, "metro", **{k: v for k, v in kw.items() if k in ("draw_cost", "seed")})
        for k in ("bpm", "sub", "sig", "ramp"):
            if k in kw:
                setattr(a, k, kw[k])
        a.press(SPACE)
        self.assertTrue(a.running)
        return a, a.clk.due

    def test_clicks_are_evenly_spaced(self):
        a, first = self.start(bpm=120)
        a.loop(20000)
        self.assertGreaterEqual(len(a.sounds), 39)
        self.assertOnTheGrid(lateness(a.sounds, first, [500] * len(a.sounds)))
        self.assertEqual(a.clk.lost, 0)

    def test_the_dots_move_on_every_beat_when_there_is_time(self):
        a, first = self.start(bpm=120)
        a.loop(10000)
        self.assertTrue(a.dots)
        self.assertGreaterEqual(len(a.draws), len(a.sounds) - 1)

    def test_a_redraw_never_runs_into_a_click(self):
        a, first = self.start(bpm=200, sub=2)  # a click every 150 ms, a redraw takes 130
        a.loop(8000)
        self.assertOnTheGrid(lateness(a.sounds, first, [150] * len(a.sounds)))
        for t0, t1 in a.draws[1:]:
            for t, _ in a.sounds:
                self.assertFalse(t0 < t < t1, "a click fell inside a redraw")

    def test_fast_split_beats_keep_time_and_the_dots_go_dark(self):
        a, first = self.start(bpm=200, sub=4)  # a click every 75 ms
        self.assertFalse(a.dots)
        a.loop(6000)
        self.assertOnTheGrid(lateness(a.sounds, first, [75] * len(a.sounds)))
        self.assertEqual(len(a.draws), 1)  # only the one before the run began
        self.assertEqual(a.clk.lost, 0)

    def test_split_beats_sound_as_beat_tick_tick(self):
        a, first = self.start(bpm=60, sub=3)
        a.loop(4100)
        self.assertEqual([hz for _, hz in a.sounds[:7]], [1760, 660, 660, 880, 660, 660, 880])

    def test_a_key_press_does_not_delay_the_next_click(self):
        a, first = self.start(bpm=120)
        presses = []

        def when(now):  # Up (one bpm faster) a few ms before a click, six times
            if len(presses) < 6 and 0 < a.clk.due - now < 8 and (not presses or now - presses[-1] > 1200):
                presses.append(now)
                return UP
        a.loop(11000, when=when)
        self.assertEqual(len(presses), 6)
        self.assertEqual(a.bpm, 126)
        # every gap between two clicks is a whole step of one of the tempos in use
        gaps = [y[0] - x[0] for x, y in zip(a.sounds, a.sounds[1:])]
        allowed = [60000 // (120 + i) for i in range(7)]
        for g in gaps:
            self.assertTrue(any(abs(g - iv) < 1.5 for iv in allowed), "odd gap %.1f ms" % g)
        self.assertEqual(a.clk.lost, 0)
        # and the screen did show each change, in a gap
        self.assertGreaterEqual(len(a.draws), 7)

    def test_a_redraw_that_cannot_wait_any_longer_costs_clicks_but_not_the_beat(self):
        a, first = self.start(bpm=200, sub=4)  # 75 ms apart: a 130 ms redraw never fits
        pressed = []

        def when(now):
            if not pressed and now - first > 1000:
                pressed.append(now)
                return M  # click off ... and
            if len(pressed) == 1 and now - first > 1100:
                pressed.append(now)
                return M  # ... on again: the screen has to show it
        a.loop(4000, when=when)
        forced = len(a.draws) - 1
        self.assertGreaterEqual(forced, 1)
        self.assertGreaterEqual(a.clk.lost, 1)
        # A click is never played far off the beat. Right after such a redraw one may
        # come a little late; all the others are on the 75 ms grid.
        off = [(t - first) % 75 for t, _ in a.sounds]
        self.assertLess(max(off), clock.LATE_MAX + 1.5)
        self.assertLessEqual(len([x for x in off if x >= 1.5]), forced)
        self.assertGreater(len(off), 40)

    def test_settings_are_written_to_the_card_after_the_run_not_during(self):
        a, first = self.start(bpm=120)
        a.press(M)
        a.loop(1000)
        self.assertEqual(a.saves, 0)
        self.assertTrue(a.cfg_late)
        a.press(SPACE)
        self.assertFalse(a.running)
        self.assertFalse(a.cfg_late)

    def test_low_power_mode_is_kept_off_while_it_runs_and_until_the_next_key(self):
        """Picoware dims the screen and slows the processor (and so a playing sound)
        after 30 s without a key. Not while something runs by itself."""
        a, first = self.start(bpm=120)
        a.loop(200)
        self.assertIs(a.vm.low_power_mode_allowed, False)
        a.press(SPACE)  # stops it: the 30 s have to count from a key after that
        self.assertFalse(a.running)
        a.loop(200)
        self.assertIs(a.vm.low_power_mode_allowed, False)
        a.press(M)
        self.assertIs(a.vm.low_power_mode_allowed, True)
        a.loop(200)
        self.assertIs(a.vm.low_power_mode_allowed, True)

    def test_a_picoware_without_low_power_mode_is_fine(self):
        class Old(VM):
            def __setattr__(self, name, value):
                if name not in ("button", "input_manager"):
                    raise AttributeError(name)
                object.__setattr__(self, name, value)
        a = Shell(scr_metro, "metro")
        a.vm = Old()
        a.press(SPACE)
        a.loop(200)
        self.assertTrue(a.running and a.held)

    def test_the_ramp_speeds_up_on_the_beat(self):
        a, first = self.start(bpm=120, ramp=10)
        a.loop(12000)
        gaps = [round(b[0] - x[0]) for x, b in zip(a.sounds, a.sounds[1:])]
        self.assertEqual(gaps[:16], [500] * 16)       # bars 1-4
        self.assertEqual(gaps[16], 500)               # the step into bar 5 was set before
        self.assertEqual(gaps[17:20], [461] * 3)      # 130 bpm from there
        a.press(SPACE)
        self.assertEqual(a.bpm, 120)                  # back to where the run began

    def test_the_run_is_summed_up_for_About(self):
        a, first = self.start(bpm=150)
        a.loop(3000)
        a.press(SPACE)
        self.assertIsNone(a.clk)
        steps, worst, lost = a.tm[0], a.tm[1], a.tm[2]
        self.assertGreaterEqual(steps, 7)
        self.assertLess(worst, 2)
        self.assertEqual(lost, 0)

    def test_with_the_click_off_nothing_sounds_and_the_dots_still_move(self):
        a = Shell(scr_metro, "metro")
        a.cfg["click"] = 0
        a.press(SPACE)
        a.loop(3000)
        self.assertEqual(a.sounds, [])
        self.assertGreaterEqual(len(a.draws), 5)


class PlayAlong(Base):
    def start(self, lines=4, **kw):
        a = Shell(scr_chart, "chart", **kw)
        a.rows = [("t", "line %d" % i) for i in range(lines)]
        a.bpm, a.sig, a.bpl = 100, "3/4", 1
        a.press(SPACE)
        self.assertIsNotNone(a.pl)
        return a, a.clk.due

    def test_beats_are_evenly_spaced_and_the_song_ends(self):
        a, first = self.start()
        a.loop(12000)
        # one bar counted in, then 4 lines of one 3/4 bar each
        self.assertEqual(len(a.sounds), 3 + 4 * 3 + 1)
        self.assertOnTheGrid(lateness(a.sounds, first, [600] * len(a.sounds)))
        self.assertEqual([hz for _, hz in a.sounds[:6]], [1760, 880, 880, 1760, 880, 880])
        self.assertIsNone(a.pl)
        self.assertIsNone(a.clk)
        self.assertEqual(a.msg, "End of the song")

    def test_the_marker_is_on_the_right_line(self):
        a, first = self.start(lines=3)
        seen = []
        end = World.at() + 7500
        while World.at() < end and a.pl:
            a.tick()
            if a.pl:
                seen.append((a.pl["k"], a.pl["li"]))
            World.spend(3)
        got = {}
        for k, li in seen:
            got[k] = li
        self.assertEqual([got[k] for k in range(3, 12)], [0, 0, 0, 1, 1, 1, 2, 2, 2])

    def test_a_slow_screen_does_not_slow_the_beat(self):
        a, first = self.start(draw_cost=300)
        a.loop(6000)
        self.assertOnTheGrid(lateness(a.sounds, first, [600] * len(a.sounds)))

    def test_moving_the_marker_a_line_keeps_the_beat(self):
        a, first = self.start(lines=6)
        pressed = []

        def when(now):
            if not pressed and now - first > 3000:
                pressed.append(now)
                return UP
        a.loop(6000, when=when)
        self.assertOnTheGrid(lateness(a.sounds, first, [600] * len(a.sounds)))


def melody(notes, steps=8, bars=2):
    """A guitar tab with the given {(bar, step): token} on the high e string."""
    t = tabs.new_tab("guitar", bars)
    t["steps"] = steps
    for (bar, step), tok in notes.items():
        tabs.set_cell(t, bar, step, 0, tok)
    return t


class TabPlayback(Base):
    def start(self, t, bpm=120, **kw):
        a = Shell(scr_tab, "tab", **kw)
        a.tab, a.bpm, a.sig = t, bpm, "4/4"
        a.song = {"id": "s1"}
        a.press(SPACE)
        self.assertTrue(a.tplay)
        return a, a.clk.due

    def step(self, a):
        return scr_tab.step_ms(a)

    def test_notes_start_on_their_steps(self):
        notes = {(0, 0): "0", (0, 1): "2", (0, 2): "3", (0, 4): "5", (0, 7): "3",
                 (1, 0): "2", (1, 3): "0", (1, 6): "2", (1, 7): "3"}
        a, first = self.start(melody(notes))
        sm = self.step(a)
        self.assertEqual(sm, 250)
        a.loop(16 * sm + 400)
        due = sorted(first + (bar * 8 + st) * sm for bar, st in notes)
        self.assertEqual(len(a.sounds), len(due))
        self.assertOnTheGrid([t - d for (t, _), d in zip(a.sounds, due)])
        self.assertIsNone(a.tplay)
        self.assertIsNone(a.clk)

    def test_a_run_of_fast_notes_keeps_time_and_the_screen_waits_for_a_rest(self):
        # 16 steps a bar at 120 = 125 ms a step; a redraw takes 150
        notes = {(0, s): str(s % 4) for s in range(12)}   # 12 notes, then 4 steps rest
        notes.update({(1, s): "5" for s in (0, 1, 2, 3)})
        a, first = self.start(melody(notes, steps=16), draw_cost=150)
        sm = self.step(a)
        self.assertEqual(sm, 125)
        a.loop(32 * sm + 300)
        due = sorted(first + (bar * 16 + st) * sm for bar, st in notes)
        self.assertEqual(len(a.sounds), len(due))
        self.assertOnTheGrid([t - d for (t, _), d in zip(a.sounds, due)])
        # the redraws of the run all sit in the rest, none between two notes of the run
        for t0, t1 in a.draws[1:]:
            for t, _ in a.sounds:
                self.assertFalse(t0 < t < t1, "a note fell inside a redraw")
        self.assertGreaterEqual(len(a.draws), 2)

    def test_plain_tones_keep_time_too(self):
        notes = {(0, s): "3" for s in range(8)}
        a, first = self.start(melody(notes, bars=1), samples=False)
        sm = self.step(a)
        a.loop(8 * sm + 300)
        self.assertEqual(len(a.sounds), 8)
        self.assertOnTheGrid(lateness(a.sounds, first, [sm] * 8))

    def test_a_hammer_on_sounds_half_a_step_later(self):
        a, first = self.start(melody({(0, 0): "5h7", (0, 4): "3"}, bars=1))
        sm = self.step(a)
        a.loop(8 * sm + 300)
        self.assertEqual(len(a.sounds), 3)
        self.assertOnTheGrid([a.sounds[0][0] - first,
                              a.sounds[1][0] - (first + sm // 2),
                              a.sounds[2][0] - (first + 4 * sm)])

    def test_nothing_is_saved_to_the_card_while_it_plays(self):
        a, first = self.start(melody({(0, 0): "0", (1, 7): "0"}))
        a.saves = 0
        a.loop(1500)
        self.assertEqual(a.saves, 0)
        a.press(BACK)
        self.assertIsNone(a.clk)
        a.tick()
        self.assertEqual(a.saves, 1)  # autosave looks again once the run is over

    def test_silent_agrees_with_what_a_step_plays(self):
        from spad import examples
        t = melody({(0, 0): "0", (0, 3): "x", (1, 2): "12"})
        for bar in range(2):
            for st in range(8):
                self.assertEqual(tabs.silent(t, bar, st), not tabs.step_notes(t, bar, st))
        d = tabs.new_tab("drums", 1)
        tabs.set_cell(d, 0, 2, 0, "x")
        for st in range(d["steps"]):
            self.assertEqual(tabs.silent(d, 0, st), not tabs.step_notes(d, 0, st))
        self.assertTrue(examples.SONGS)


if __name__ == "__main__":
    unittest.main()
