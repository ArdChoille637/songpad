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


if __name__ == "__main__":
    unittest.main()
