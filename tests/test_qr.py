"""The QR codes of the backup (qr.py). The squares of 80 codes, two for every size
there is, were compared one by one with the ones the Python library `qrcode` makes,
and the pictures were read back with the reader ZXing; what was right then is kept
here as check sums, so the tests need neither. The arithmetic of the check bytes is
checked again here, in another way than the code does it."""
import hashlib, os, sys, unittest
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "apps"), HERE]
import test_prompt  # noqa: F401  (sets up stand-ins for the picoware modules)
from spad import qr

RIGHT = """
9be838c23198 6b6e10cc2a86 0942bc74d5ac e325a64aca16 97b0cd115bbe 5f9d30d1348b 818fb7b43153 fc6ea0ab5d51
3c7019b13d70 91d17d8eb80d 375387945b21 a76a55a5dc35 cab87a951e81 242658b682f8 f6534e693fdb c2ed3a2b398c
bfcca296f790 ba5b814e1fd6 b21a6d213ae6 4a28c9a52f03 cc6151a7c8ec be8c1bfc8d8b 35f47120ade4 317ac93287e2
59b413dd1ad4 22164676b8eb 1c21c18208cb c0e88cabfd7e 3fbc9f430548 5a47df5a4e52 1b911bf5e2ef b557d6207d1a
f8c42ec2439a 0a7b6409bee9 fb8125bf527c 0543de12941c 10f50f50a042 8ed2e4ae9fb2 9e2715354f8a d45ef1369ac4
8d733fd0a7b9 ce6a5708536d 98992fa26974 8d8df79a0789 fe4f47355451 4d26d30186b0 9229e49d8243 c7971e07a970
bd9e7fc55454 65fe2ada20d9 ffe09d77be19 510db2bf5fb2 6d79ea22d6ba 9a4d3011862b 663013fa952d f53ec3b63888
e31041499df5 51efd578f377 e7349d7ac5de f240d5cad895 bb96e5b90396 34a9068568e8 17ec7dd8da38 e1039c909b43
f993131cc2d8 3090de4ef5d6 747adcfc92c0 65be16e20988 d2d74d2147a6 96bfeaea4455 1f55752ed315 4bbc4920c102
09db755eef8e fa1f55c39741 1ce4417dedf8 e0c9fcbc239a 54a1d7f87172 47042a273452 decd538ac6c2 19ce167c8878
""".split()

# the same for text of any kind, which goes in as bytes (the lock's set-up link)
RIGHT_RAW = """
0e7f41c466fd c52c91cc63d5 a20fbf792978 c111c7c6b4ed 3fa70ccd5ca3 02a7fbd6986e bc19dcf76483 42f9ff591188
1d0ec76251f2 0312aa84ebb5 68a1778ff5b9 f05dca057abb e10acd5c41b8 712543f0b628 160d33492716 cb65a4b594c6
""".split()


def raw_for(v, n):
    x, out = v * 104729 + n, []
    for _ in range(n):
        x = (x * 1103515245 + 12345) & 0x7FFFFFFF
        out.append(chr(33 + (x >> 16) % 94))
    return "".join(out)


def text_for(v, n):
    """Text that needs no random numbers: every character comes around."""
    x, out = v * 7919 + n, []
    for _ in range(n):
        x = (x * 1103515245 + 12345) & 0x7FFFFFFF
        out.append(qr.ALNUM[(x >> 16) % 45])
    return "".join(out)


def dark(code, x, y):
    n, stride, m = code
    return (m[y * stride + (x >> 3)] >> (x & 7)) & 1


def times(a, b):
    """a * b in the field the check bytes live in, the slow way."""
    r = 0
    while b:
        if b & 1:
            r ^= a
        a <<= 1
        if a & 256:
            a ^= 0x11D
        b >>= 1
    return r


class Codes(unittest.TestCase):
    def test_every_size_is_the_code_a_reference_makes(self):
        got = []
        for v in range(1, 41):
            for n in (qr.capacity(v), qr.capacity(v) // 3 + 1):
                size, stride, m = qr.make(text_for(v, n), v)
                self.assertEqual((size, len(m)), (17 + 4 * v, size * stride))
                got.append(hashlib.sha256(bytes(m)).hexdigest()[:12])
        self.assertEqual(got, RIGHT)

    def test_text_of_any_kind_goes_in_as_bytes(self):
        got = []
        # (how many bytes each holds: the numbers in the standard's table)
        for v, most in ((1, 17), (2, 32), (5, 106), (9, 230), (10, 271), (26, 1367), (27, 1465),
                        (40, 2953)):
            for n in (most, most // 2):
                got.append(hashlib.sha256(bytes(qr.make(raw_for(v, n), v, True)[2])).hexdigest()[:12])
            with self.assertRaises(ValueError):
                qr.make("x" * (most + 1), v, True)
        self.assertEqual(got, RIGHT_RAW)
        # letters outside ASCII count as the bytes they are written with
        qr.make("caf\u00e9" * 3 + "ab", 1, True)
        with self.assertRaises(ValueError):
            qr.make("caf\u00e9" * 3 + "abc", 1, True)
        # and capitals are a different code as bytes than as capitals
        self.assertNotEqual(qr.make("SONGPAD", 1, True)[2], qr.make("SONGPAD", 1)[2])

    def test_how_much_a_code_holds(self):
        # (the numbers in the standard's table for the lowest error correction)
        for v, chars in ((1, 25), (2, 47), (9, 335), (10, 395), (12, 535), (19, 1153),
                         (26, 1990), (27, 2132), (32, 2840), (40, 4296)):
            self.assertEqual(qr.capacity(v), chars)
            qr.make("A" * chars, v)
            with self.assertRaises(ValueError):
                qr.make("A" * (chars + 1), v)
        for bad in ("a", "A_B", "\n", "É"):
            with self.assertRaises(ValueError):
                qr.make(bad, 3)

    def test_the_check_bytes_are_right(self):
        """Every block, read as a polynomial, has to be zero at the first powers of 2:
        that is all Reed-Solomon asks, and what lets a reader mend a damaged code."""
        exp, log = qr._tables()
        for deg in sorted(set(qr._EC)):
            gen = qr._generator(deg, exp, log)
            self.assertTrue(all(gen), deg)
            data = bytes((i * 37 + deg) & 255 for i in range(90))
            block = data + bytes(qr._check(data, 0, len(data), gen, exp, log))
            root = 1
            for _ in range(deg):
                acc = 0
                for b in block:
                    acc = times(acc, root) ^ b
                self.assertEqual(acc, 0, deg)
                root = times(root, 2)
        # a part of the data only, as the blocks of a large code are
        gen = qr._generator(30, exp, log)
        data = bytes(range(200))
        self.assertEqual(qr._check(data, 50, 60, gen, exp, log), qr._check(data[50:110], 0, 60, gen, exp, log))

    def test_the_marks_a_reader_looks_for(self):
        for v in (1, 7, 12, 19, 32, 40):
            code = qr.make("SONGPAD", v)
            n = code[0]
            for cx, cy in ((3, 3), (n - 4, 3), (3, n - 4)):  # the three corner marks
                for d in range(-3, 4):
                    ring = max(abs(d), 0)
                    self.assertEqual(dark(code, cx + d, cy), 0 if ring == 2 else 1)
                    self.assertEqual(dark(code, cx, cy + d), 0 if ring == 2 else 1)
            for i in range(8, n - 8):  # the dotted lines between them
                self.assertEqual(dark(code, i, 6), 1 - i % 2)
                self.assertEqual(dark(code, 6, i), 1 - i % 2)
            self.assertEqual(dark(code, 8, n - 8), 1)

    def test_the_sizes_the_backup_uses_fit_the_screen(self):
        from spad import scr_qr, armor
        for v, px, _ in scr_qr.SIZES:
            n = qr.size(v)
            self.assertLessEqual((n + 8) * px, 320 - 12)  # with its light border, over the note
            self.assertEqual(armor.room(qr.capacity(v)) % 5, 0)
            self.assertLessEqual(len(armor.part(bytes(armor.room(qr.capacity(v))), "ABCD", 1, 2)),
                                 qr.capacity(v))


if __name__ == "__main__":
    unittest.main()
