import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "apps"))
from spad import blades as bl


class Blades(unittest.TestCase):
    def test_layout_fills_width(self):
        for n in (1, 4, 5):
            for a in range(n):
                rs = bl.layout(n, a, 320)
                self.assertEqual([r[0] for r in rs], list(range(n)))
                self.assertEqual(rs[0][1], 0)
                self.assertEqual(rs[-1][1] + rs[-1][2], 320)  # no gap at the right edge
                for (i, x, w), nxt in zip(rs, rs[1:]):
                    self.assertEqual(x + w, nxt[1])           # blades touch, no overlap

    def test_layout_active_is_wide(self):
        rs = bl.layout(5, 2, 320)
        self.assertEqual(rs[2][2], 320 - 4 * bl.SPINE)
        self.assertTrue(all(w == bl.SPINE for i, x, w in rs if i != 2))
        self.assertEqual(bl.layout(0, 0, 320), [])

    def test_move_stops_at_ends(self):
        self.assertEqual(bl.move(0, -1, 4), 0)
        self.assertEqual(bl.move(3, 1, 4), 3)
        self.assertEqual(bl.move(1, 1, 4), 2)

    def test_scroll_for(self):
        self.assertEqual(bl.scroll_for(0, 3, 5), 0)
        self.assertEqual(bl.scroll_for(9, 0, 5), 5)
        self.assertEqual(bl.scroll_for(4, 2, 5), 2)

    def test_wrap(self):
        self.assertEqual(bl.wrap("hook porch light at dusk", 10), ["hook porch", "light at", "dusk"])
        self.assertEqual(bl.wrap("abcdefghijkl", 5), ["abcde", "fghij", "kl"])
        self.assertTrue(all(len(x) <= 7 for x in bl.wrap("a bb ccc dddddddddd e", 7)))

    def test_rgb565(self):
        self.assertEqual(bl.rgb(255, 255, 255), 0xFFFF)
        self.assertEqual(bl.rgb(0, 0, 0), 0)
        self.assertEqual(bl.rgb(255, 0, 0), 0xF800)

    def test_shade(self):
        self.assertEqual(bl.shade(0xFFFF, 100), 0xFFFF)
        self.assertEqual(bl.shade(0xFFFF, 0), 0)
        self.assertEqual(bl.shade(0x0000, 200), 0xFFFF)
        c = bl.THEMES[0][1][0]
        self.assertLess(bl.shade(c, 50) & 0x07E0, c & 0x07E0)      # darker green channel
        self.assertGreater(bl.shade(c, 150) & 0x001F, c & 0x001F)  # lighter blue channel

    def on_grid(self, c):
        """True if the PicoCalc's 8-bit screen can show c exactly (RGB332)."""
        r, g, b = (c >> 11) & 31, (c >> 5) & 63, c & 31
        return (r in [v * 255 // 7 >> 3 for v in range(8)]
                and g in [v * 255 // 7 >> 2 for v in range(8)]
                and b in [v * 255 // 3 >> 3 for v in range(4)])

    def test_snap_only_makes_colors_the_device_has(self):
        seen = set()
        for r in range(0, 256, 15):
            for g in range(0, 256, 15):
                for b in range(0, 256, 15):
                    c = bl.snap(r, g, b)
                    self.assertTrue(self.on_grid(c), (r, g, b))
                    seen.add(c)
        self.assertEqual(len(seen), 256)                 # every device color is reachable
        self.assertEqual(bl.snap(255, 255, 255), 0xFFFF)
        self.assertEqual(bl.snap(0, 0, 0), 0)

    def test_themes_and_shades_are_on_grid(self):
        self.assertGreaterEqual(len(bl.THEMES), 3)
        for name, cols in bl.THEMES:
            self.assertTrue(name)
            self.assertEqual(len(cols), 5)
            self.assertEqual(len(set(cols)), 5, name)       # no two blades share a color
            for c in cols:
                self.assertTrue(self.on_grid(c), name)
                self.assertNotEqual(c, 0, name)             # a black blade would vanish
                for pct in (40, 60, 75, 115, 135, 160):
                    self.assertTrue(self.on_grid(bl.shade(c, pct)))
        for c in (bl.BAR, bl.BARTEXT, bl.MUTED):
            self.assertTrue(self.on_grid(c))

    def test_ease(self):
        self.assertEqual(bl.ease(0, 300), 0)
        self.assertEqual(bl.ease(300, 300), 1000)
        self.assertEqual(bl.ease(999, 300), 1000)
        self.assertEqual(bl.ease(50, 0), 1000)              # animation off
        pts = [bl.ease(t, 300) for t in range(0, 301, 10)]
        self.assertEqual(pts, sorted(pts))                  # never moves backwards
        self.assertGreater(bl.ease(150, 300), 500)          # fast start...
        self.assertLess(pts[-1] - pts[-2], pts[1] - pts[0])  # ...soft landing

    def test_slide_by_progress(self):
        self.assertEqual(bl.slide(5, 0, 4, 320, 0, 1000), bl.layout(5, 0, 320))
        self.assertEqual(bl.slide(5, 0, 4, 320, 1000, 1000), bl.layout(5, 4, 320))
        for p in range(0, 1001, 37):
            rs = bl.slide(5, 3, 1, 320, p, 1000)
            self.assertEqual(rs[-1][1] + rs[-1][2], 320)
            self.assertTrue(all(w > 0 for _, _, w in rs))

    def test_slide_ends_match_layout_and_fills_width(self):
        self.assertEqual(bl.slide(5, 1, 2, 320, 0, 4), bl.layout(5, 1, 320))
        self.assertEqual(bl.slide(5, 1, 2, 320, 4, 4), bl.layout(5, 2, 320))
        for step in range(5):
            rs = bl.slide(4, 0, 1, 320, step, 4)
            self.assertEqual(rs[-1][1] + rs[-1][2], 320)
            for (i, x, w), nxt in zip(rs, rs[1:]):
                self.assertEqual(x + w, nxt[1])


class Shapes(unittest.TestCase):
    def test_every_diatonic_chord_has_a_correct_shape(self):
        from spad import shapes, theory
        seen = 0
        for key in ("C", "G", "D", "A", "E", "B", "F#", "F", "Bb", "Eb", "Ab", "Db"):
            for mode in ("major", "minor"):
                for sev in (False, True):
                    for ch in theory.diatonic(key, mode, sev):
                        fr = shapes.shape(ch)
                        self.assertIsNotNone(fr, ch)
                        self.assertEqual(len(fr), 6)
                        root, qual, _ = theory.split_chord(ch)
                        r = theory.note_index(root)
                        want = set((r + t) % 12 for t in shapes.TONES[qual])
                        got = set(shapes.notes(fr))
                        self.assertTrue(got <= want, "%s plays wrong notes: %s" % (ch, fr))
                        self.assertIn(r, got, ch)                                  # has its root
                        self.assertIn((r + shapes.TONES[qual][1]) % 12, got, ch)   # and its third
                        if len(shapes.TONES[qual]) == 4:
                            self.assertIn((r + shapes.TONES[qual][3]) % 12, got, ch)  # and its 7th
                        used = [f for f in fr if f > 0]
                        self.assertLessEqual(max(used) - shapes.window(fr), 4, ch)  # fits 5 frets drawn
                        seen += 1
        self.assertEqual(seen, 12 * 2 * 2 * 7)

    def test_open_shapes_and_label(self):
        from spad import shapes
        self.assertEqual(shapes.label(shapes.shape("C")), "x 3 2 0 1 0")
        self.assertEqual(shapes.shape("E"), (0, 2, 2, 1, 0, 0))
        self.assertEqual(shapes.shape("Am"), (-1, 0, 2, 2, 1, 0))
        self.assertEqual(shapes.shape("F"), (1, 3, 3, 2, 1, 1))
        self.assertEqual(shapes.window(shapes.shape("F")), 1)
        self.assertIsNone(shapes.shape("Csus4"))

    def test_voicings(self):
        from spad import shapes, theory
        self.assertEqual(shapes.voicings("Csus4"), [])
        v = shapes.voicings("C")
        self.assertEqual(v[0], (-1, 3, 2, 0, 1, 0))          # the open shape comes first
        self.assertEqual(len(v), 3)
        self.assertEqual(len(set(v)), len(v))                # no repeats
        self.assertEqual(shapes.voicings("G")[1], (3, 5, 5, 4, 3, 3))  # then lowest on the neck
        for ch in ("C", "F#m", "Bb7", "Ebmaj7", "Am7", "Bdim", "Em7b5"):
            root, qual, _ = theory.split_chord(ch)
            want = set((theory.note_index(root) + t) % 12 for t in shapes.TONES[qual])
            for fr in shapes.voicings(ch):
                self.assertTrue(set(shapes.notes(fr)) <= want, "%s %s" % (ch, fr))
                self.assertEqual(shapes.shape(ch), shapes.voicings(ch)[0])

    def test_freqs(self):
        from spad import shapes, theory
        self.assertEqual(theory.midi_hz(69), 440)
        self.assertEqual(theory.midi_hz(57), 220)
        self.assertEqual(theory.midi_hz(81), 880)
        e = shapes.freqs((0, 2, 2, 1, 0, 0), 0)
        self.assertEqual(len(e), 6)
        self.assertEqual(e, sorted(e))                       # low string to high
        self.assertEqual(e[0], 82)                           # open low E
        self.assertEqual(e[-1], 330)                         # open high E
        self.assertEqual(shapes.freqs((0, 2, 2, 1, 0, 0))[0], 165)   # up an octave by default
        self.assertEqual(len(shapes.freqs((-1, -1, 0, 2, 3, 2))), 4)  # muted strings are silent


if __name__ == "__main__":
    unittest.main()
