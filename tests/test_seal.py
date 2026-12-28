"""The cryptography of song packs and the lock (seal.py), against the examples in the
standards it follows, and the packer (squeeze.py) against zlib."""
import os, sys, unittest, zlib
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "apps"))
from spad import seal, squeeze, aes_py

H = bytes.fromhex


class Standards(unittest.TestCase):
    def test_aes_256_is_fips_197(self):
        k = H("000102030405060708090a0b0c0d0e0f101112131415161718191a1b1c1d1e1f")
        for one in (aes_py.Aes(k), seal.aes(k), seal.aes(k, True)):
            self.assertEqual(one.encrypt(H("00112233445566778899aabbccddeeff")).hex(),
                             "8ea2b7ca516745bfeafc49904b496089")

    def test_counter_mode_is_sp_800_38a_also_in_odd_pieces(self):
        k = H("603deb1015ca71be2b73aef0857d77811f352c073b6108d72d9810a30914dff4")
        pt = H("6bc1bee22e409f96e93d7e117393172aae2d8a571e03ac9c9eb76fac45af8e51"
               "30c81c46a35ce411e5fbc1191a0a52eff69f2445df4f9b17ad2b417be66c3710")
        want = ("601ec313775789a5b7a7f504bbf3d228f443e3ca4d62b59aca84e990cacaf5c5"
                "2b0930daa23de94ce87017ba2d84988ddfc9c58db67aada613c2dd08457941a6")
        start = int("f0f1f2f3f4f5f6f7f8f9fafbfcfdfeff", 16)
        for plain in (False, True):
            b = bytearray(pt)
            seal.Ctr(k, start, plain).run(b)
            self.assertEqual(b.hex(), want)
            c, out = seal.Ctr(k, start, plain), b""
            for a, e in ((0, 1), (1, 17), (17, 18), (18, 50), (50, 64)):
                p = bytearray(pt[a:e])
                c.run(p)
                out += bytes(p)
            self.assertEqual(out.hex(), want)

    def test_hmac_hkdf_sha1_and_base32(self):
        self.assertEqual(seal.mac(b"Jefe", b"what do ya want for nothing?").hex(),  # RFC 4231
                         "5bdcc146bf60754e6a042426089575c75a003f089d2739839dec58b964ec3843")
        okm = seal.hkdf(H("0b" * 22), H("000102030405060708090a0b0c"), H("f0f1f2f3f4f5f6f7f8f9"), 42)
        self.assertEqual(okm.hex(), "3cb25f25faacd57a90434f64d0362f2a2d2d0a90cf1a5a4c5db02d56ecc4c5bf"
                                    "34007208d5b887185865")  # RFC 5869, case 1
        self.assertEqual(seal._sha1(b"abc").hex(), "a9993e364706816aba3e25717850c26c9cd0d89d")
        self.assertEqual(seal._sha1(b"a" * 200), seal.sha1(b"a" * 200).digest())
        for a, b in ((b"", ""), (b"f", "MY"), (b"fo", "MZXQ"), (b"foo", "MZXW6"), (b"foob", "MZXW6YQ"),
                     (b"fooba", "MZXW6YTB"), (b"foobar", "MZXW6YTBOI")):  # RFC 4648
            self.assertEqual((seal.b32e(a), seal.b32d(b)), (b, a))

    def test_authenticator_codes_are_rfc_6238(self):
        for t, code in ((59, "287082"), (1111111109, "081804"), (1111111111, "050471"),
                        (1234567890, "005924"), (2000000000, "279037"), (20000000000, "353130")):
            self.assertEqual(seal.totp(b"12345678901234567890", t // 30), code)

    def test_a_song_key_catches_a_typing_mistake(self):
        for _ in range(50):
            k = seal.new_key()
            self.assertEqual(len(k), 25)
            self.assertEqual(seal.key_ok(" " + seal.show_key(k).lower() + "\n"), k)
            wrong = k[:3] + ("A" if k[3] != "A" else "B") + k[4:]
            # (one check character: 31 of 32 mistakes are caught, and this one is seen here)
            if seal._mark(wrong[:24]) != wrong[24]:
                self.assertIsNone(seal.key_ok(wrong))
            self.assertIsNone(seal.key_ok(k[:-1]))
        self.assertIsNone(seal.key_ok(None))
        self.assertIsNone(seal.key_ok("!" * 25))


class Packing(unittest.TestCase):
    def pack(self, data, step=3000):
        out = []
        s = squeeze.Squeezer(out.append)
        for i in range(0, len(data), step):
            s.add(data[i:i + step])
        s.end()
        return b"".join(out)

    def unpack(self, z, step=700, **kw):
        pos = [0]

        def src():
            p = z[pos[0]:pos[0] + step]
            pos[0] += step
            return p
        return b"".join(squeeze.unsqueeze(src, **kw))

    def test_it_is_zlib_both_ways(self):
        words = b"".join(b'{"t": "Line %d of a song that says much the same", "c": [[%d, "G"]]}\n'
                         % (i, i % 7) for i in range(400))
        for d in (b"", b"a", b"abc" * 5, b"hello hello hello hello", bytes(range(256)) * 3,
                  b"x" * 70000, words):
            z = self.pack(d)
            self.assertEqual(self.unpack(z), d)
            self.assertEqual(zlib.decompress(z), d)
            for level in (0, 1, 6, 9):
                self.assertEqual(self.unpack(zlib.compress(d, level)), d)
        self.assertLess(len(self.pack(words)), len(words) // 3)

    def test_what_is_not_a_sound_stream_is_refused(self):
        z = self.pack(b"some words some words some words")
        for bad in (z[:-1], z[:5], b"\x78\x9c\x07", z[:-2] + b"\x00\x00", b"nope", b""):
            with self.assertRaises(ValueError):
                self.unpack(bad)
        with self.assertRaises(ValueError):  # a small file that unpacks to a huge one
            self.unpack(self.pack(b"y" * 50000), most=10000)


if __name__ == "__main__":
    unittest.main()
