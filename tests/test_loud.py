"""The louder copy of a quiet track (loud.py), on sound made here. The loop that runs as
machine code on the PicoCalc runs as plain Python."""
import math, os, struct, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "apps"))
from spad import loud, wave
from spad import hear as ears  # (test_track's app unloads spad.hear, this stays)

RATE = 44100


def wav(frames, bits=16, rate=RATE, extra=b""):
    """`frames`: one number (-1..1) for a mono file, or a pair for each frame."""
    ch = 1 if isinstance(frames[0], float) else 2
    d = bytearray()
    for f in frames:
        for v in ((f,) if ch == 1 else f):
            if bits == 16:
                d += struct.pack("<h", int(round(v * 32767)))
            elif bits == 24:
                d += struct.pack("<i", int(round(v * 8388607)))[:3]
            else:
                d += bytes([int(round(v * 127)) + 128])
    fb = bits // 8 * ch
    body = extra + b"fmt " + struct.pack("<IHHIIHH", 16, 1, ch, rate, rate * fb, fb, bits)
    return b"RIFF" + struct.pack("<I", len(body) + len(d) + 12) + b"WAVE" + body \
        + b"data" + struct.pack("<I", len(d)) + bytes(d) + b"LIST\x04\x00\x00\x00junk"


def copy(data, g, mono=False, reads=None, full=10 ** 9, ends=10 ** 9):
    """The copy of a file, as (its header's numbers, its samples)."""
    pos, out = [0], bytearray()

    def readinto(buf):
        d = data[pos[0]:min(ends, pos[0] + len(buf))]
        buf[:len(d)] = d
        pos[0] += len(d)
        if reads is not None:
            reads.append(len(buf))
        return len(d)

    def seek(at):
        pos[0] = at

    def write(b):
        if len(out) + len(b) > full:
            return False
        out.extend(bytes(b))
        return True
    info = wave.parse(lambda at, n: data[at:at + n], len(data))
    c = loud.Copier(readinto, seek, write, info, g, mono)
    seen = [0]
    while not c.step():
        assert seen[-1] <= c.pct <= 100
        seen.append(c.pct)
    assert c.pct == 100 and len(out) == loud.size(info, mono)
    again = wave.parse(lambda at, n: bytes(out[at:at + n]), len(out))
    assert again[3] == 44 and again[4] == len(out) - 44
    return again, struct.unpack("<%dh" % (again[4] // 2), bytes(out[44:]))


def sine(hz, level, secs=0.5, rate=RATE):
    return [level * math.sin(2 * math.pi * hz * i / rate) for i in range(int(secs * rate))]


def rms(v):
    return math.sqrt(sum(x * x for x in v) / len(v))


class HowMuch(unittest.TestCase):
    def test_a_quiet_track_gets_what_it_lacks_and_a_loud_one_is_left_alone(self):
        self.assertEqual(loud.gain(32767), 0)
        self.assertEqual(loud.gain(30000), 0)        # under 3 dB to win
        # a track at a tenth of full scale: up to where the loud moments go
        self.assertAlmostEqual(loud.gain(3277) / 256, 10 * loud.KNEE / 32767, delta=0.05)
        self.assertAlmostEqual(loud.db(loud.gain(3277)), 18.6, delta=0.05)
        self.assertEqual(loud.gain(3), loud.MOST)    # mostly hiss: not all the way up
        self.assertEqual(loud.gain(0), loud.MOST)

    def test_the_listener_says_how_high_the_loud_moments_reach(self):
        # a steady tone at a tenth of full scale, with one click at full scale in it
        tone = sine(440, 0.1, 3.0, 16000)
        tone[20000] = 1.0
        data = wav(tone, rate=16000)
        info = wave.parse(lambda at, n: data[at:at + n], len(data))
        pos = [0]

        def readinto(buf):
            d = data[pos[0]:pos[0] + len(buf)]
            buf[:len(d)] = d
            pos[0] += len(d)
            return len(d)
        ln = ears.Listener(readinto, lambda at: pos.__setitem__(0, at), info)
        while not ln.step():
            pass
        top = ln.result["top"]
        self.assertTrue(3277 <= top <= 3277 * 1.05, top)   # the tone, not the click
        self.assertTrue(wave.usable(ln.result))


class TheName(unittest.TestCase):
    def test_the_copy_lies_next_to_the_file_under_a_short_name(self):
        n = loud.name("/music/My Song (final mix).wav", 123456)
        self.assertEqual(n[:7], "/music/")
        self.assertRegex(n[7:], r"^sp[0-9a-f]{6}\.wav$")
        self.assertTrue(loud.is_copy(n[7:]) and loud.is_copy(n[7:].upper()))
        self.assertEqual(n, loud.name("/music/My Song (final mix).WAV", 123456))
        self.assertNotEqual(n, loud.name("/music/My Song (final mix).wav", 123457))
        self.assertNotEqual(n, loud.name("/music/My Song (rough mix).wav", 123456))
        self.assertEqual(loud.name("/a.wav", 5)[:3], "/sp")
        for other in ("song.wav", "spring.wav", "sp12345.wav", "sp1234567.wav", "spxyzxyz.wav", "sp123456.mp3"):
            self.assertFalse(loud.is_copy(other), other)


class TheCopy(unittest.TestCase):
    def test_louder_and_on_the_levels_the_picocalc_has(self):
        quiet = sine(440, 0.05)
        g = loud.gain(int(0.05 * 32767))
        (rate, ch, bits, _, _), out = copy(wav(quiet), g)
        self.assertEqual((rate, ch, bits, len(out)), (RATE, 1, 16, len(quiet)))
        # each sample is the middle of one of the 1024 levels: Picoware keeps it whole
        self.assertTrue(all((v - 32) % 64 == 0 and -32768 < v < 32768 for v in out))
        self.assertAlmostEqual(rms(out) / (rms(quiet) * 32767), g / 256, delta=0.1)
        # ... and what Picoware plays is the track, 17 times louder
        want = [v * 32767 * g / 256 for v in quiet]
        err = [o - w for o, w in zip(out, want)]
        self.assertLess(rms(err), 150)          # (a level is 64)
        # The rounding noise lies high up: averaged over a millisecond, nearly nothing
        # is left of it. Played as it is, the same tone has 20 times more of it for
        # its size, and there it is grit that moves with the tone.
        def slow(v, n=44):
            return rms([sum(v[i:i + n]) / n for i in range(0, len(v) - n, n)])
        self.assertLess(slow(err), 3)
        plain = [(int(v * 32767) + 32768 >> 6 << 6) - 32768 + 32 - v * 32767 for v in quiet]
        self.assertGreater(slow(plain) / (rms(quiet) * 32767), 20 * slow(err) / rms(want))

    def test_silence_stays_silence(self):
        _, out = copy(wav([0.0] * 12000 + sine(300, 0.02, 0.1) + [0.0] * 12000), 2560)
        self.assertEqual(set(out[:12000]), {32})
        self.assertEqual(set(out[-11000:]), {32})
        self.assertGreater(rms(out[12000:-12000]), 3000)

    def test_peaks_above_the_rest_are_rounded_off_not_cut(self):
        # a tone at a tenth, and a burst four times as high: with 10 times the gain
        # the burst would reach 4 times full scale
        burst = sine(200, 0.1, 0.2) + sine(200, 0.4, 0.2) + sine(200, 0.1, 0.2)
        _, out = copy(wav(burst), loud.gain(3277))
        n = len(out) // 3
        self.assertTrue(all(-32768 < v < 32768 for v in out))
        top = max(out[n:2 * n])
        self.assertTrue(32767 * 0.95 < top <= 32736, top)
        # round: near its top the burst still rises and falls, it is not flat
        flat = sum(1 for v in out[n:2 * n] if v == top)
        self.assertLess(flat, n // 20)
        # and it keeps its sign and its shape: up where the tone is up
        for i in range(n + 5, 2 * n - 5, 7):
            if abs(burst[i]) > 0.05:
                self.assertEqual(out[i] > 0, burst[i] > 0)
        # the tone around it is not bent: it reaches the place kept for the loud moments
        self.assertAlmostEqual(max(out[:n]) / loud.KNEE, 1.0, delta=0.02)
        self.assertAlmostEqual(rms(out[:n]) / (rms(burst[:n]) * 32767), loud.gain(3277) / 256, delta=0.1)

    def test_every_kind_of_file(self):
        mono = sine(500, 0.05, 1.0)
        two = [(v, -v / 2) for v in mono]
        for bits in (8, 16, 24):
            for frames in (mono, two):
                for one in (False, True):
                    (rate, ch, b, _, _), out = copy(wav(frames, bits), 2560, one)
                    self.assertEqual((rate, b), (RATE, 16))
                    self.assertEqual(ch, 1 if one or frames is mono else 2)
                    self.assertEqual(len(out), len(mono) * ch)
                    self.assertTrue(all((v - 32) % 64 == 0 for v in out))
                    left = out[::ch]
                    want = rms(mono) * 32767 * 10 * (0.25 if one and frames is two else 1)
                    self.assertAlmostEqual(rms(left) / want, 1, delta=0.12 if bits == 8 else 0.03)
                    if ch == 2:   # each channel is its own
                        self.assertAlmostEqual(rms(out[1::2]) / want, 0.5, delta=0.03)
        for rate in (11025, 32000, 48000):   # less noise shaping where there is less room
            (r, _, _, _, _), out = copy(wav(mono, rate=rate), 2560)
            self.assertEqual(r, rate)
            self.assertAlmostEqual(rms(out) / (rms(mono) * 32767 * 10), 1, delta=0.03)

    def test_the_card_is_read_in_whole_blocks(self):
        reads = []
        long = sine(100, 0.05, 1.0)
        data = wav(long, extra=b"LIST" + struct.pack("<I", 60) + b"x" * 60)
        info = wave.parse(lambda at, n: data[at:at + n], len(data))
        self.assertNotEqual(info[3] % 512, 0)
        copy(data, 2560, reads=reads)
        self.assertEqual((info[3] + reads[0]) % 512, 0)
        self.assertTrue(all(r == loud.CHUNK for r in reads[1:-1]))
        self.assertEqual(sum(reads), info[4])    # and not a byte beyond the sound

    def test_a_card_that_stops_is_noticed(self):
        data = wav(sine(100, 0.05, 1.0))
        with self.assertRaises(OSError):
            copy(data, 2560, full=30000)         # the card is full
        with self.assertRaises(OSError):
            copy(data, 2560, ends=20000)         # the card gives no more of the file
        with self.assertRaises(OSError):
            copy(data, 2560, full=10)            # not even the header went on

    def test_the_loop_fits_in_32_bits(self):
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
        for n in ("add", "sub", "mul", "lshift", "rshift", "or", "and", "mod", "floordiv",
                  "radd", "rsub", "rmul"):
            setattr(I, "__%s__" % n, op("__%s__" % n))
        worst = struct.pack("<4h", 32767, -32768, -32768, 32767) * 500
        for g in (loud.LEAST, 2560, loud.MOST):
            for ch, oc in ((1, 1), (2, 2), (2, 1)):
                for c in ((2, 1), (1, 0), (0, 0)):
                    q = [I(v) for v in [len(worst) // (2 * ch), ch, 2, oc, g, c[0], c[1], 12345, 23456,
                                        16777216, 16777216, 0, 16777216, 16777216, 0]]
                    out = [0] * (len(worst) // ch * oc)
                    loud.louder([I(b) for b in worst], out, q)
                    self.assertTrue(all(0 <= b < 256 for b in out))


if __name__ == "__main__":
    unittest.main()
