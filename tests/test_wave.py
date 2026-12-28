"""The track listener (wave.py) and the lyric timing (flow.py), on tracks made here, whose
beats are known. The loops that run as machine code on the PicoCalc run as plain Python."""
import math, os, random, struct, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "apps"))
from spad import flow, wave

RATE = 16000
DRUMS = {  # beats of a 4-beat bar: kick, snare, hats every
    "boom bap": ((0, 2.5), (1, 3), .5),
    "trap": ((0, .75, 2.5), (2,), .25),
    "no hats": ((0, 1.5, 2.5), (1, 3), 0),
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
    beats = [start]
    for i in range(bars * 4):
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
            put(kick, 4 * b + k)
        for k in snares:
            put(snare, 4 * b + k)
        for k in range(int(4 / step) if step else 0):
            put(hat, 4 * b + k * step)
    return [math.tanh(v * .8) for v in out], beats


def wav(samples, bits=16, ch=1, extra=b"", tag=1):
    if bits == 16:
        d = b"".join(struct.pack("<h", int(v * 32767)) * ch for v in samples)
    elif bits == 24:
        d = b"".join(struct.pack("<i", int(v * 8388607))[:3] * ch for v in samples)
    else:
        d = b"".join(bytes([int(v * 127) + 128]) * ch for v in samples)
    fb = bits // 8 * ch
    body = extra + b"fmt " + struct.pack("<IHHIIHH", 16, tag, ch, RATE, RATE * fb, fb, bits)
    return b"RIFF" + struct.pack("<I", len(body) + len(d) + 12) + b"WAVE" + body \
        + b"data" + struct.pack("<I", len(d)) + d


def info(data):
    return wave.parse(lambda at, n: data[at:at + n], len(data))


def hear(data, quick=False, **kw):
    pos = [0]

    def readinto(buf):
        d = data[pos[0]:pos[0] + len(buf)]
        buf[:len(d)] = d
        pos[0] += len(d)
        return len(d)

    def seek(at):
        pos[0] = at
    ln = wave.Listener(readinto, seek, info(data), 4, quick, **kw)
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
                           ("bt", [1.5, 2.5]), ("t0", 1e12), ("q", 7)):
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
            ln = wave.Listener(lambda b: 0, lambda at: None, (rate, 1, 16, 44, rate * 40))
            q = [I(v) for v in ln.par]
            q[0] = I(2000)
            wave.scan([I(b) for b in loud], I(0), q)
            self.assertLess(max(int(v) for v in q[9:]) * 16, 2 ** 31)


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
        self.assertEqual(wave.Grid(self.R, shift=1).bar_at(0), 1100)
        self.assertEqual(wave.Grid(self.R, nudge=-20).at(0), 80)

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
            f.write(wav(track(92, 12, .4)[0], 16, 2))
    else:
        unittest.main()
