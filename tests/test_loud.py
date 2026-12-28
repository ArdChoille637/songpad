"""The copy SongPad plays in place of a track (loud.py), on sound made here: louder where
the track is quiet, and light enough for the PicoCalc to play. The loops that run as
machine code on the PicoCalc run as plain Python."""
import math, os, struct, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "apps"))
from spad import loud, wave
from spad import hear as ears  # (test_track's app unloads spad.hear, this stays)

RATE = 22050   # (a rate the copy keeps: most of what is checked here is not about the rate)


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


def info_of(data):
    return wave.parse(lambda at, n: data[at:at + n], len(data))


def copy(data, g, reads=None, writes=None, full=10 ** 9, ends=10 ** 9, raw=False):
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
        if writes is not None:
            writes.append((len(out), len(b)))
        out.extend(bytes(b))
        return True
    info = info_of(data)
    c = loud.Copier(readinto, seek, write, info, g)
    seen = [0]
    while not c.step():
        assert seen[-1] <= c.pct <= 100
        seen.append(c.pct)
    assert c.pct == 100 and len(out) == loud.size(info), (c.pct, len(out), loud.size(info))
    if raw:
        return bytes(out)
    again = info_of(bytes(out))
    assert again[3] == 512 and again[4] == len(out) - 512
    return again, struct.unpack("<%dh" % (again[4] // 2), bytes(out[512:]))


def sine(hz, level, secs=0.5, rate=RATE):
    return [level * math.sin(2 * math.pi * hz * i / rate) for i in range(int(secs * rate))]


def rms(v):
    return math.sqrt(sum(x * x for x in v) / len(v))


def level(v):
    """How loud the copy's samples are, without the half level they all stand on."""
    return rms([x - 32 for x in v])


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
        self.assertLess(rms(err), 60)           # (a level is 64)
        # What the rounding leaves is a soft hiss that does not move with the tone.
        # Played as it is, the same tone has grit in it, 10 times more for its size.
        def slow(v, n=22):
            return rms([sum(v[i:i + n]) / n for i in range(0, len(v) - n, n)])
        plain = [(int(v * 32767) + 32768 >> 6 << 6) - 32768 + 32 - v * 32767 for v in quiet]
        self.assertGreater(slow(plain) / (rms(quiet) * 32767), 10 * slow(err) / rms(want))
        both = sum(e * w for e, w in zip(err, want)) / (len(err) * rms(err) * rms(want))
        self.assertLess(abs(both), 0.05)

    def test_a_track_that_is_loud_enough_keeps_its_level(self):
        tone = sine(440, 0.8)
        self.assertEqual(loud.gain(int(0.8 * 32767)), 0)
        _, out = copy(wav(tone), 0)
        self.assertAlmostEqual(level(out) / (rms(tone) * 32767), 1, delta=0.01)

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

    def test_every_kind_of_file_comes_out_with_one_channel_and_16_bits(self):
        mono = sine(500, 0.05, 1.0)
        two = [(v, -v / 2) for v in mono]
        for bits in (8, 16, 24):
            for frames in (mono, two):
                (rate, ch, b, _, _), out = copy(wav(frames, bits), 2560)
                self.assertEqual((rate, ch, b, len(out)), (RATE, 1, 16, len(mono)))
                self.assertTrue(all((v - 32) % 64 == 0 for v in out))
                # two channels: what both have together
                want = rms(mono) * 32767 * 10 * (0.25 if frames is two else 1)
                self.assertAlmostEqual(level(out) / want, 1, delta=0.12 if bits == 8 else 0.03)

    def test_a_high_rate_is_halved_until_the_picocalc_can_keep_up(self):
        for rate, to in ((8000, 8000), (11025, 11025), (32000, 32000), (39999, 39999),
                         (40000, 20000), (44100, 22050), (48000, 24000), (88200, 22050),
                         (96000, 24000), (192000, 24000), (44101, 22050)):
            self.assertEqual(loud.rate(rate), to)
        for rate, to in ((44100, 22050), (48000, 24000), (96000, 24000)):
            tone = sine(500, 0.05, 0.6, rate)
            (r, ch, b, _, _), out = copy(wav([(v, v) for v in tone], rate=rate), 2560)
            self.assertEqual((r, ch, b), (to, 1, 16))
            self.assertEqual(len(out), -(-len(tone) * to // rate))
            # the same tone, as loud and as long: it is not an octave up
            edge = len(out) // 8
            self.assertAlmostEqual(level(out[edge:-edge]) / (rms(tone) * 32767 * 10), 1, delta=0.03)
            ups = sum(1 for a, b in zip(out[edge:-edge], out[edge + 1:-edge]) if a < 32 <= b)
            self.assertAlmostEqual(ups / ((len(out) - 2 * edge) / to), 500, delta=25)

    def test_the_sound_stays_where_it_is_in_time(self):
        # one click, 100 ms in: the bars SongPad heard in the file fit its copy too
        for rate in (48000, 96000):
            x = [0.0] * (rate * 3 // 5)
            at = rate // 10
            x[at - 1:at + 2] = [0.3, 0.6, 0.3]
            (r, _, _, _, _), out = copy(wav(x, rate=rate), 256)
            top = max(range(len(out)), key=lambda i: out[i])
            self.assertEqual(top, at * r // rate)
            self.assertEqual(set(out[:top - 60]), {32})    # nothing before it
            self.assertEqual(set(out[top + 60:]), {32})

    def test_what_half_the_rate_cannot_hold_is_taken_out_first(self):
        # At 24000 a second nothing above 12000 Hz fits: left in, a tone of 16000 would
        # come out as one of 8000 that the track never had.
        low = copy(wav(sine(9000, 0.5, 0.5, 48000), rate=48000), 256)[1]
        high = copy(wav(sine(16000, 0.5, 0.5, 48000), rate=48000), 256)[1]
        mid = slice(len(low) // 8, -len(low) // 8)
        self.assertAlmostEqual(level(low[mid]) / (0.5 * 32767 / math.sqrt(2)), 1, delta=0.03)
        self.assertLess(level(high[mid]), 50)   # (the hiss of the rounding alone is 32)

    def test_a_file_that_is_light_and_loud_needs_no_copy(self):
        tone = sine(440, 0.5, 1.1)
        pad = b"JUNK" + struct.pack("<I", 460) + bytes(460)
        ok = info_of(wav(tone, extra=pad))
        self.assertEqual(ok[3], 512)
        self.assertTrue(loud.light(ok))
        for other in (wav(tone),                              # its sound starts inside a block
                      wav([(v, v) for v in tone], extra=pad),                  # two channels
                      wav(tone, 8, extra=pad), wav(tone, 24, extra=pad),
                      wav(tone, rate=44100, extra=pad)):
            self.assertFalse(loud.light(info_of(other)))

    def test_the_copy_is_laid_out_for_picowares_reader(self):
        writes = []
        tone = sine(440, 0.05, 0.3, 48000)   # (in stereo: long enough to be a track)
        data = wav([(v, v) for v in tone], rate=48000)
        out = copy(data, 2560, writes=writes, raw=True)
        # Picoware's own way through the file: RIFF, WAVE, then chunk after chunk,
        # skipping what it does not know, until "data". The sound starts right there.
        self.assertEqual((out[:4], out[8:12]), (b"RIFF", b"WAVE"))
        self.assertEqual(struct.unpack("<I", out[4:8])[0], len(out) - 8)
        at, fmt = 12, None
        while out[at:at + 4] != b"data":
            n = struct.unpack("<I", out[at + 4:at + 8])[0]
            if out[at:at + 4] == b"fmt ":
                fmt = struct.unpack("<HHIIHH", out[at + 8:at + 24])
            at += 8 + n + (n & 1)
        self.assertEqual(fmt, (1, 1, 24000, 48000, 2, 16))
        # It reads 256 samples at a time: for this copy that is one whole block of
        # the card each time, where the track itself takes three reads for as many.
        self.assertEqual(at + 8, 512)
        self.assertEqual(256 * fmt[4], 512)
        self.assertEqual(struct.unpack("<I", out[at + 4:at + 8])[0], len(out) - 512)
        # ... and it is written in whole blocks too, up to its last piece
        self.assertTrue(all(a % 512 == 0 for a, _ in writes))
        self.assertTrue(all(n % 512 == 0 for _, n in writes[:-1]))
        self.assertEqual(sum(n for _, n in writes), len(out))

    def test_the_card_is_read_in_whole_blocks(self):
        long = sine(100, 0.05, 1.0)
        for frames, bits in ((long, 16), (long, 8), ([(v, v) for v in long], 16),
                             (long, 24), ([(v, v) for v in long], 24)):
            reads = []
            data = wav(frames, bits, extra=b"LIST" + struct.pack("<I", 60) + b"x" * 60)
            info = info_of(data)
            self.assertNotEqual(info[3] % 512, 0)
            copy(data, 2560, reads=reads)
            self.assertGreater(len(reads), 4)
            self.assertEqual((info[3] + reads[0]) % 512, 0)
            self.assertTrue(all(r % 512 == 0 and r == reads[1] for r in reads[1:-1]), (bits, reads[:3]))
            self.assertEqual(sum(reads), info[4])    # and not a byte beyond the sound

    def test_it_takes_little_memory_whatever_the_file(self):
        for frames, bits, rate in (([0.1] * 9000, 8, 8000), ([(0.1, 0.1)] * 16000, 24, 96000),
                                   ([(0.1, 0.1)] * 16000, 16, 48000), ([0.1] * 16000, 16, 22050)):
            data = wav(frames, bits, rate)
            c = loud.Copier(lambda b: len(b), lambda at: None, lambda b: True, info_of(data), 256)
            held = len(c.src) + len(c.mix) * 2 + len(c.out) + len(c.taps) * 2
            self.assertLess(held, 20000, (bits, rate, held))

    def test_a_card_that_stops_is_noticed(self):
        data = wav(sine(100, 0.05, 1.0))
        with self.assertRaises(OSError):
            copy(data, 2560, full=30000)         # the card is full
        with self.assertRaises(OSError):
            copy(data, 2560, ends=20000)         # the card gives no more of the file
        with self.assertRaises(OSError):
            copy(data, 2560, full=10)            # not even the header went on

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
        for n in ("add", "sub", "mul", "lshift", "rshift", "or", "and", "mod", "floordiv",
                  "radd", "rsub", "rmul"):
            setattr(I, "__%s__" % n, op("__%s__" % n))

        class Row(list):
            """Numbers that stay of that kind when they are read back."""
            def __getitem__(self, i):
                return I(list.__getitem__(self, i))
        # the worst a file can hold: full scale, in the very pattern that the filter
        # answers to most (each sample has the sign of the tap it meets)
        for d in (1, 2, 4, 8):
            taps = loud.taps(d)
            h = len(taps) - 1
            full = [t - 32768 for t in taps[:h]] + [taps[h] - 32768] + [t - 32768 for t in reversed(taps[:h])]
            self.assertEqual(sum(full), 16384)
            self.assertLess(sum(abs(t) for t in full), 65536)
            n = 2 * h + 4 * d
            for sign in (1, -1):
                worst = [65535 if sign * full[k % len(full)] >= 0 else 0 for k in range(n + 2 * h)]
                for g in (256, loud.LEAST, 2560, loud.MOST):
                    for c1 in (0, 1):
                        par = loud.Copier(lambda b: len(b), lambda at: None, lambda b: True,
                                          (22050 * d, 1, 16, 512, 4 * n), g).par
                        par[0], par[5], par[7] = n, 0, c1   # (from its first sample on)
                        out = [0] * (2 * n)
                        loud.squeeze(Row(worst), Row(taps), out, Row(par))
                        self.assertTrue(all(0 <= b < 256 for b in out))
        for ch, w in ((1, 1), (2, 1), (1, 2), (2, 2), (2, 3)):
            src = [I(b) for b in (struct.pack("<4h", 32767, -32768, -32768, 32767) * 30)[:12 * ch * w]]
            mix = [0] * 40
            loud.mixdown(src, mix, Row([12, ch, w, 1, 4]))
            self.assertTrue(all(0 <= v < 65536 for v in mix))


if __name__ == "__main__":
    unittest.main()
