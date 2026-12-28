"""The track listener (hear.py, tempo.py, wave.py) and the lyric timing (flow.py), on tracks
made here, whose beats are known. The loops that run as machine code on the PicoCalc run
as plain Python."""
import math, os, random, struct, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "apps"))
from spad import flow, wave
from spad import hear as ears  # (test_track's app unloads spad.hear, this stays)

RATE = 16000
DRUMS = {  # beats of a bar: kick, snare, hats every (4 beats in a bar, the waltz has 3)
    "boom bap": ((0, 2.5), (1, 3), .5),
    "trap": ((0, .75, 2.5), (2,), .25),
    "no hats": ((0, 1.5, 2.5), (1, 3), 0),
    "waltz": ((0,), (1, 2), .5),
}


def track(bpm, bars, start=0.3, drums="boom bap", wobble=0.0, seed=1):
    """Samples (-1..1) and the times of all beats in seconds."""
    r = random.Random(seed)
    kick = [math.sin(2 * math.pi * 55 * i / RATE + 9 * (1 - math.exp(-i / 400))) * math.exp(-i / 1200)
            for i in range(4000)]
    snare = [(r.gauss(0, .7) + .4 * math.sin(2 * math.pi * 190 * i / RATE)) * math.exp(-i / 640) * .7
             for i in range(2500)]
    hat, last = [], 0
    for i in range(800):
        v = r.gauss(0, 1)
        hat.append((v - last) * math.exp(-i / 180) * .15)
        last = v
    nb = 3 if drums == "waltz" else 4
    beats = [start]
    for i in range(bars * nb):
        beats.append(beats[-1] + 60 / bpm * (1 + wobble * math.sin(i / 9)))
    out = [.1 * math.sin(2 * math.pi * 110 * i / RATE) for i in range(int((beats[-1] + .5) * RATE))]

    def put(snd, beat):
        i = int(beat)
        at = int((beats[i] + (beats[i + 1] - beats[i]) * (beat - i)) * RATE)
        for k, v in enumerate(snd[:len(out) - at]):
            out[at + k] += v
    kicks, snares, step = DRUMS[drums]
    for b in range(bars):
        for k in kicks:
            put(kick, nb * b + k)
        for k in snares:
            put(snare, nb * b + k)
        for k in range(int(nb / step) if step else 0):
            put(hat, nb * b + k * step)
    return [math.tanh(v * .8) for v in out], beats


def changing(bars3=12, bars4=8, bpm=(98, 100)):
    """A track that goes from 3/4 at 98 to 4/4 at 100: samples, the beats of both parts
    and the time of the change, all in seconds."""
    a, first = track(bpm[0], bars3, 0.0, "waltz")
    b, second = track(bpm[1], bars4, 0.0)
    cut = first[-1]
    return a[:int(cut * RATE)] + b, first[:-1], [cut + t for t in second[:-1]], cut


def marked(places):
    """The chunks with which a program for making music marks places in a file:
    [(seconds, name)]. Logic names them "Tempo: 98.0"."""
    cue, names = struct.pack("<I", len(places)), b"adtl"
    for i, (at, name) in enumerate(places):
        cue += struct.pack("<II4sIII", i + 1, int(at * RATE), b"data", 0, 0, int(at * RATE))
        text = name.encode() + b"\0"
        names += b"labl" + struct.pack("<II", 4 + len(text), i + 1) + text + b"\0" * (len(text) & 1)
    return b"cue " + struct.pack("<I", len(cue)) + cue + b"LIST" + struct.pack("<I", len(names)) + names


def wav(samples, bits=16, ch=1, extra=b"", tag=1, tail=b""):
    if bits == 16:
        d = b"".join(struct.pack("<h", int(v * 32767)) * ch for v in samples)
    elif bits == 24:
        d = b"".join(struct.pack("<i", int(v * 8388607))[:3] * ch for v in samples)
    else:
        d = b"".join(bytes([int(v * 127) + 128]) * ch for v in samples)
    fb = bits // 8 * ch
    body = extra + b"fmt " + struct.pack("<IHHIIHH", 16, tag, ch, RATE, RATE * fb, fb, bits)
    return b"RIFF" + struct.pack("<I", len(body) + len(d) + len(tail) + 12) + b"WAVE" + body \
        + b"data" + struct.pack("<I", len(d)) + d + tail


def info(data):
    return wave.parse(lambda at, n: data[at:at + n], len(data))


def marks(data):
    return wave.marks(lambda at, n: data[at:at + n], len(data), RATE)


def hear(data, quick=False, **kw):
    pos = [0]

    def readinto(buf):
        d = data[pos[0]:pos[0] + len(buf)]
        buf[:len(d)] = d
        pos[0] += len(d)
        return len(d)

    def seek(at):
        pos[0] = at
    kw.setdefault("cuts", marks(data))
    ln = ears.Listener(readinto, seek, info(data), kw.pop("nb", 4), quick, **kw)
    seen = [0]
    while not ln.step():
        assert seen[-1] <= ln.pct <= 100
        seen.append(ln.pct)
    return ln


class Listening(unittest.TestCase):
    def check(self, r, bpm, beats, bar=0, ms=8):
        self.assertAlmostEqual(r["bpm"], bpm, delta=0.05)
        g = wave.Grid(r)
        for i, t in enumerate(beats[:-1]):
            self.assertLess(abs(g.at(round(g.beat(t * 1000))) - t * 1000), ms)
        self.assertEqual(round(g.bar(beats[0] * 1000) * 4) % 4, bar)

    def test_steady_tracks(self):
        for i, (bpm, drums) in enumerate(((92, "boom bap"), (140, "trap"), (76.4, "no hats"))):
            x, beats = track(bpm, 10, .2 + .13 * i, drums)
            for quick in (False, True):
                ln = hear(wav(x), quick)
                self.assertEqual(ln.result["ev"], 1, drums)
                self.check(ln.result, bpm, beats)

    def test_every_kind_of_file(self):
        x, beats = track(100, 8)
        want = None
        for bits, ch in ((16, 1), (16, 2), (24, 2), (8, 1)):
            r = hear(wav(x, bits, ch)).result
            self.check(r, 100, beats)
            want = want or r["t0"]
            self.assertLess(abs((r["t0"] - want + 300) % 600 - 300), 4)
        # other chunks before the sound, and a length that promises more than there is
        data = wav(x, extra=b"LIST" + struct.pack("<I", 5) + b"hello\0")
        self.check(hear(data[:-3000]).result, 100, beats[:-2])

    def test_loose_timing_is_followed(self):
        x, beats = track(95, 14, wobble=.05)
        r = hear(wav(x)).result
        self.assertEqual(r["ev"], 0)
        g = wave.Grid(r)
        off = sorted(abs(g.at(round(g.beat(t * 1000))) - t * 1000) for t in beats[2:-2])
        self.assertLess(off[len(off) // 2], 25)

    def test_long_tracks_use_no_more_memory(self):
        x, beats = track(100, 8)
        ln = hear(wav(x), most=1500)
        self.assertLessEqual(ln.n, 1500)
        self.check(ln.result, 100, beats, ms=15)

    def test_files_it_cannot_use(self):
        x = [0.0] * RATE * 2
        good = wav(x)
        for bad in (b"", b"RIFF", good[:40], b"ID3" + good[3:], wav(x, tag=3), wav(x, tag=0xFFFE),
                    wav(x[:100]), good[:20] + b"\0" * 24 + good[44:]):
            with self.assertRaises(wave.BadWav):
                info(bad)

    def test_silence_and_noise_do_not_break_it(self):
        r = random.Random(4)
        for x in ([0.0] * RATE * 5, [r.uniform(-.5, .5) for _ in range(RATE * 5)], [0.0] * (RATE + 10)):
            res = hear(wav(x)).result
            g = wave.Grid(res)
            self.assertGreater(g.per, 0)

    def test_what_was_heard_is_checked_when_it_is_read_back(self):
        import json
        x, _ = track(100, 8)
        loose, _ = track(100, 16, wobble=.05)
        for data in (wav(x), wav(loose), wav([0.0] * RATE * 5)):
            res = json.loads(json.dumps(hear(data).result))
            self.assertTrue(wave.usable(res), res)
            for k, bad in (("per", 0), ("per", "600"), ("nb", 0), ("d", 2.5), ("col", 0),
                           ("v", 99), ("ms", None), ("bt", [5, 4, 9]), ("bt", "123"),
                           ("bt", [1.5, 2.5]), ("t0", 1e12), ("q", 7), ("bar", [[0, 4, 0]] * 2),
                           ("bar", []), ("bar", "x"), ("bar", [[0, 4]]), ("bar", [[0, 1, 0]]),
                           ("bar", [[0, 4, 4]]), ("bar", [[10 ** 6, 4, 0]]), ("bar", [[0, 4.0, 0]])):
                self.assertFalse(wave.usable(dict(res, **{k: bad})), (k, bad))
            self.assertFalse(wave.usable({k: v for k, v in res.items() if k != "per"}))
        for junk in (None, [], "x", {}, {"v": 1}):
            self.assertFalse(wave.usable(junk))

    def test_the_loops_fit_in_32_bits(self):
        class I(int):
            """A number that complains when it would not fit on the PicoCalc."""
        def op(name):
            f = getattr(int, name)

            def go(self, other):
                v = f(self, other)
                if not -2 ** 31 <= v < 2 ** 31:
                    raise OverflowError("%s %s %s" % (int(self), name, int(other)))
                return I(v)
            return go
        for n in ("add", "sub", "mul", "lshift", "rshift", "or", "radd", "rsub", "rmul"):
            setattr(I, "__%s__" % n, op("__%s__" % n))
        loud = b"".join(struct.pack("<h", v) for i in range(40) for v in [32767, -32768][i % 2:i % 2 + 1] * 50)
        for rate in (8000, 44100, 96000):
            ln = ears.Listener(lambda b: 0, lambda at: None, (rate, 1, 16, 44, rate * 40))
            q = [I(v) for v in ln.par]
            q[0] = I(2000)
            ears.scan([I(b) for b in loud], I(0), q)
            self.assertLess(max(int(v) for v in q[9:]) * 16, 2 ** 31)


class Parts(unittest.TestCase):
    """A track whose tempo or time signature changes on the way."""

    def test_what_the_name_of_a_mark_says(self):
        for name, want in ((b"Tempo: 98.0", (98.0, 0)), (b"tempo 120", (120, 0)), (b"100 BPM", (100, 0)),
                           (b"3/4", (0, 3)), (b"Verse 2", (0, 0)), (b"Tempo: 98.5 6/8\0junk 4/4", (98.5, 6)),
                           (b"Tempo: 98.0 take 100", (98.0, 0)), (b"", (0, 0)), (b"\xff\xfe 7", (0, 0)),
                           (b"Tempo: 9999", (0, 0)), (b"take 3/5", (0, 0)), (b"1.2.3 bpm", (0, 0)),
                           (b"3/", (0, 0)), (b"/4 bpm", (0, 0))):
            self.assertEqual(wave.hint(name), want, name)

    def test_marks_are_read_wherever_they_are_in_the_file(self):
        x = [0.0] * RATE * 3
        m = marked([(1.5, "Tempo: 100.0"), (0, "Tempo: 98.0"), (2, "Chorus"), (2.5, "6/8")])
        other = b"junk" + struct.pack("<I", 3) + b"abc\0"
        for data in (wav(x, tail=m), wav(x, extra=m), wav(x, extra=other, tail=other + m + other)):
            self.assertEqual(marks(data), [(0, 98.0, 0), (1500, 100.0, 0), (2500, 0, 6)])
        self.assertEqual(marks(wav(x)), [])
        for bad in (b"cue " + struct.pack("<II", 4, 10 ** 9), b"cue " + struct.pack("<I", 2 ** 31),
                    b"cue " + struct.pack("<I", 0), m[:40],
                    b"LIST" + struct.pack("<I", 2 ** 32 - 1) + b"adtllabl" + struct.pack("<I", 2 ** 32 - 1)):
            self.assertEqual(marks(wav(x, tail=bad)), [], bad)
        # a file that was cut off: what is still there
        self.assertEqual(marks(wav(x, tail=m[:-9])), [(0, 98.0, 0), (1500, 100.0, 0)])
        # more marks than are read: none, because half a map of the tempo is worse
        self.assertEqual(marks(wav(x, tail=marked([(i / 100, "Tempo: 90") for i in range(201)]))), [])

    def test_tempo_marks_give_every_beat_and_the_bars_are_heard(self):
        import json
        x, first, second, cut = changing()
        data = wav(x, tail=marked([(0, "Tempo: 98.0"), (cut, "Tempo: 100.0")]))
        for quick in (False, True):
            for nb in (4, 3):  # whatever time signature the song itself has
                r = json.loads(json.dumps(hear(data, quick, nb=nb).result))
                self.assertTrue(wave.usable(r), r)
                self.assertEqual((r["bar"], r["ev"]), ([[0, 3, 0], [36, 4, 0]], 1))
                g = wave.Grid(r)
                for i, t in enumerate(first + second):
                    self.assertLess(abs(g.at(i) - t * 1000), 2)
                self.assertEqual((g.where(35), g.where(36)), ((11, 2, 3), (12, 0, 4)))
                self.assertAlmostEqual(g.bar_at(12), cut * 1000, delta=1)
                self.assertEqual([round(g.bpm(t), 1) for t in (1000, cut * 1000 + 1000)], [98, 100])

    def test_marks_with_a_time_signature_are_where_its_bars_start(self):
        x, first, second, cut = changing(bpm=(100, 100))
        for names in (("3/4", "4/4"), ("Tempo: 100.0 3/4", "4/4")):
            r = hear(wav(x, tail=marked([(0, names[0]), (cut, names[1])]))).result
            self.assertTrue(wave.usable(r), r)
            g = wave.Grid(r)
            self.assertEqual([e[1:] for e in r["bar"]], [[3, 0], [4, 0]])
            self.assertAlmostEqual(g.bar_at(12), cut * 1000, delta=10)
            for t in first + second:
                self.assertLess(abs(g.at(round(g.beat(t * 1000))) - t * 1000), 10)

    def test_one_tempo_mark_helps_and_the_file_starts_on_a_one(self):
        x, beats = track(92, 10, 0.0, "trap")
        r = hear(wav(x, tail=marked([(0, "Tempo: 184.0")]))).result  # (as its maker counts it)
        self.assertNotIn("bar", r)
        self.assertAlmostEqual(r["bpm"], 184, delta=0.2)
        g = wave.Grid(r)
        self.assertLess(abs(g.bar_at(round(g.bar(0)))), 12)

    def test_a_tempo_that_changes_all_the_time_is_followed_from_its_map(self):
        x, beats = track(100, 12, 0.0, wobble=.05)
        m = marked([(beats[i], "Tempo: %.1f" % (60 / (beats[i + 1] - beats[i]))) for i in range(48)])
        r = hear(wav(x, tail=m)).result
        self.assertTrue(wave.usable(r))
        self.assertEqual((r["bar"], r["ev"]), ([[0, 4, 0]], 1))
        g = wave.Grid(r)
        for i, t in enumerate(beats[:48]):
            self.assertLess(abs(g.at(i) - t * 1000), 6)

    def test_a_map_that_starts_inside_a_beat_is_counted_back(self):
        x, first, second, cut = changing()
        late = int(0.25 * RATE)  # the file starts a quarter of a second into the track
        data = wav(x[late:], tail=marked([(0, "Tempo: 98.0"), (cut - 0.25, "Tempo: 100.0")]))
        r = hear(data).result
        self.assertEqual(r["bar"], [[0, 3, 2], [35, 4, 0]])
        g = wave.Grid(r)
        # (its first bar has lost its "1", so that one is not counted)
        self.assertAlmostEqual(g.bar_at(11), (cut - 0.25) * 1000, delta=1)
        self.assertAlmostEqual(g.at(0), (first[1] - 0.25) * 1000, delta=2)  # (98.0 is rounded)

    def test_the_songs_own_time_signature_stays_unless_the_track_is_clear(self):
        x, _ = track(100, 12)
        self.assertEqual(hear(wav(x)).result["nb"], 4)
        x, beats = track(120, 16, .2, "waltz")
        r = hear(wav(x), nb=3).result
        self.assertEqual(r["nb"], 3)
        self.assertAlmostEqual(r["bpm"], 120, delta=0.1)
        # silence and noise say nothing either way
        for nb in (3, 4):
            self.assertEqual(hear(wav([0.0] * RATE * 8), nb=nb).result["nb"], nb)


class TheGrid(unittest.TestCase):
    R = {"nb": 4, "per": 500.0, "t0": 100.0, "d": 1}

    def test_bars_and_beats(self):
        g = wave.Grid(self.R)
        self.assertEqual((g.beat(600), g.at(3), g.bar_at(0), g.bar(2600)), (1, 1600, 600, 1))

    def test_half_and_double_keep_beat_one(self):
        for d in range(4):
            r = dict(self.R, d=d)
            one = wave.Grid(r).bar_at(0)
            for half in (-1, 1):
                g = wave.Grid(r, half)
                self.assertAlmostEqual(g.bar(one) * 4 % 4, 0 if half > 0 or d < 8 else 0)
                self.assertAlmostEqual(g.bpm(), 120 * 2 ** half)

    def test_moving_and_nudging(self):
        self.assertEqual(wave.Grid(self.R, table=[[0, 4, 2]]).bar_at(0), 1100)
        self.assertEqual(wave.Grid(self.R, nudge=-20).at(0), 80)

    # nine beats in threes at 100, then twelve in fours at 120
    P = {"nb": 3, "d": 0, "per": 545.0, "t0": 0, "bar": [[0, 3, 0], [9, 4, 0]],
         "bt": [i * 600 for i in range(9)] + [5400 + i * 500 for i in range(12)]}

    def test_parts_with_bars_of_their_own(self):
        g = wave.Grid(self.P)
        self.assertEqual([g.where(b) for b in (-1, 0, 2, 3, 8, 9, 12, 13.7)],
                         [(-1, 2, 3), (0, 0, 3), (0, 2, 3), (1, 0, 3), (2, 2, 3), (3, 0, 4), (3, 3, 4), (4, 0, 4)])
        self.assertEqual([g.bar_at(k) for k in range(5)], [0, 1800, 3600, 5400, 7400])
        self.assertEqual([g.bar_beat(k) for k in (-1, 0, 3, 4)], [-3, 0, 9, 13])
        for t in (-700, 0, 1000, 5399, 5400, 9000, 12000):
            self.assertAlmostEqual(g.bar_at(g.bar(t)), t, places=3)
        self.assertEqual([round(g.bpm(t)) for t in (100, 6000)], [100, 120])
        self.assertEqual((g.table(), g.part(8.9), g.part(9)), (self.P["bar"], 0, 1))

    def test_a_part_that_ends_inside_a_bar_has_a_short_last_bar(self):
        g = wave.Grid(self.P, table=[[0, 4, 0], [9, 4, 0]])
        self.assertEqual([g.where(b) for b in (7, 8, 9)], [(1, 3, 4), (2, 0, 1), (3, 0, 4)])
        self.assertEqual((g.bar_at(2), g.bar_at(3), g.bar(5100)), (4800, 5400, 2.5))
        # beat 1 of a part moved by hand: the bar before it grows by that beat
        g = wave.Grid(self.P, table=[[0, 3, 0], [9, 4, 1]])
        self.assertEqual([g.where(b) for b in (8, 9, 10)], [(2, 2, 3), (3, 0, 1), (4, 0, 4)])
        self.assertEqual(g.table(), [[0, 3, 0], [9, 4, 1]])

    def test_a_table_with_nonsense_in_it(self):
        g = wave.Grid(self.P, table=[[5, 4, 0], [2, 4, 0], [9, 99, 0], [9, 4, 0], [9, 4, 1], [-3, 4, 0]])
        self.assertEqual(g.table(), [[5, 4, 0], [9, 4, 0]])
        self.assertEqual(wave.Grid(self.P, table=[[0, 99, 0]]).table(), self.P["bar"])
        self.assertEqual(wave.Grid(self.P, table=[[10 ** 6, 4, 0]]).bar_at(1), wave.Grid(self.P).at(10 ** 6 + 4))

    def test_half_and_double_keep_the_parts(self):
        self.assertEqual(wave.rescale(wave.rescale(self.P["bar"], 1), -1), self.P["bar"])
        g = wave.Grid(self.P, 1)
        self.assertEqual((g.table(), g.at(18), round(g.bpm(100))), ([[0, 3, 0], [18, 4, 0]], 5400, 200))
        g = wave.Grid(self.P, -1)
        self.assertEqual(len(g.table()), 2)
        self.assertLess(abs(g.bar_at(g.tab[1][2]) - 5400), 600)

    def test_uneven_beats(self):
        g = wave.Grid(dict(self.R, bt=[100, 600, 1200, 1600]))
        for t in (0, 100, 350, 900, 1599, 1600, 3000):
            self.assertAlmostEqual(g.at(g.beat(t)), t, places=3)
        self.assertEqual(g.at(1.5), 900)


class TheWords(unittest.TestCase):
    def test_syllables_cover_the_line(self):
        for t in ("I left the porch light on for you", "Rollin' down the avenue, baby - yeah!",
                  "rhythm", "", "...", "24 hours", "well-worn shoes"):
            cs = flow.cut(t)
            self.assertEqual(sorted(cs), cs)
            for a, b, _ in cs:
                self.assertLess(a, b)
        self.assertEqual([("running")[a:b] for a, b, _ in flow.cut("running")], ["run", "ning"])
        self.assertEqual(flow.pieces("mother"), ["mo", "ther"])

    def test_syllables_are_placed_in_order_and_inside_the_bar(self):
        r = random.Random(2)
        for n in range(1, 40):
            for steps in (4, 8, 16, 32):
                p = flow.place([r.choice((0, 0, 1, 2)) for _ in range(n)], steps)
                self.assertEqual(len(p), n)
                self.assertTrue(all(a < b for a, b in zip(p, p[1:])), (n, steps, p))
                self.assertTrue(0 <= p[0] and p[-1] < steps)

    def test_stressed_syllables_land_on_beats(self):
        t = "I left the porch light on for you"
        got = {t[a:b]: p for (a, b, _), p in zip(flow.cut(t), flow.place([c[2] for c in flow.cut(t)]))}
        self.assertEqual(got["left"] % 4, 0)
        self.assertEqual(got["porch"] % 4, 0)

    def test_lines_follow_the_bars_or_the_taps(self):
        g = wave.Grid({"nb": 4, "per": 500.0, "t0": 0.0, "d": 0})
        rows = [("Verse", "one two three")] * 4
        p = flow.Plan(g, rows, {"b": 2, "r": 1})
        self.assertEqual([p.start(i) for i in range(4)], [4000, 6000, 8000, 10000])
        self.assertEqual([p.at(t) for t in (0, 4000, 6500, 99999)], [-1, 0, 1, 3])
        p = flow.Plan(g, rows, {"m": [1000, 3500]})
        self.assertEqual([p.start(i) for i in range(4)], [1000, 3500, 6000, 8000])
        for a, b, ms in p.sylls(0):
            self.assertTrue(1000 <= ms < 3500)

    def test_crowded_lines(self):
        g = wave.Grid({"nb": 4, "per": 400.0, "t0": 0.0, "d": 0})
        p = flow.Plan(g, [("", "la " * 16), ("", "la la")], {})
        self.assertEqual((int(p.crowded(0)), p.crowded(1)), (10, 0))


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "make":  # a track for the simulator (sim.sh)
        with open(sys.argv[2], "wb") as f:
            # (it changes its tempo and time signature on the way, and says so in its marks)
            # ... and it is quiet, as a mix is before it is mastered: it gets a louder copy
            x, _, _, cut = changing(6, 8)
            f.write(wav([v / 8 for v in x], 16, 2, tail=marked([(0, "Tempo: 98.0"), (cut, "Tempo: 100.0")])))
    else:
        unittest.main()
