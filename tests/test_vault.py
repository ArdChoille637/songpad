"""The encrypted files on the card: the passphrase and the keys (vault.py) against
Python's own PBKDF2, HMAC and a second AES, what a sealed file stands, the store
reading and writing through it, and a card changed over and back with the power going
at every step (convert.py)."""
import base64, hashlib, hmac, json, os, shutil, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "apps"))
sys.path.insert(0, os.path.dirname(__file__))
from spad import vault, aes_py, tabs
from spad.convert import Convert
from spad.store import Store, ROOT
from devicecard import DeviceCard
from test_core import FakeStorage


def box_for(phrase="correct horse battery", n=vault.LOW, salt=bytes(range(16))):
    s = vault.Stretch(phrase, salt, n)
    while not s.step():
        pass
    return vault.make(s.key(), salt, n)


def sealed(box, text):
    out = []
    assert box.seal(text, lambda piece, first: out.append(piece if first else str(piece, "ascii")) or True)
    return "".join(out)


def opened(box, text):
    data = text.encode() if isinstance(text, str) else text
    buf, n = box.open(data[:vault.CHUNK], lambda at: data[at:at + vault.CHUNK], len(data))
    return bytes(buf[:n]).decode(), bytes(buf[n:])


class Keys(unittest.TestCase):
    def test_the_slow_step_is_pbkdf2(self):
        for phrase, salt, n in (("password", b"salt", 1), ("password", b"salt", 2),
                                ("four words of mine \u266a", bytes(range(16)), 777),
                                ("x" * 100, b"s" * 16, 301)):
            s = vault.Stretch(phrase, salt, n)
            steps = 0
            while not s.step(100):
                steps += 1
            self.assertEqual(s.key(), hashlib.pbkdf2_hmac("sha256", phrase.encode(), salt, n, 32))
            self.assertEqual(steps, (n - 1) // 100)
        self.assertTrue(vault.check())

    def test_only_the_passphrase_unwraps_the_key(self):
        head, box = box_for()
        self.assertEqual(len(head), vault.HEAD)
        self.assertEqual(vault.rounds(head), vault.LOW)
        kek = hashlib.pbkdf2_hmac("sha256", b"correct horse battery", bytes(range(16)), vault.LOW, 32)
        again = vault.unwrap(kek, head)
        self.assertEqual(opened(again, sealed(box, "hello"))[0], "hello")
        wrong = hashlib.pbkdf2_hmac("sha256", b"correct horse batterY", bytes(range(16)), vault.LOW, 32)
        self.assertIsNone(vault.unwrap(wrong, head))
        for i in range(vault.HEAD):  # any bit of the 68 bytes changed: no key comes out
            bent = head[:i] + bytes([head[i] ^ 1]) + head[i + 1:]
            self.assertIsNone(vault.unwrap(kek, bent), i)
        self.assertIsNone(vault.unwrap(kek, head[:-1]))

    def test_two_cards_two_keys_and_never_the_same_file_twice(self):
        (h1, b1), (h2, b2) = box_for(), box_for()
        self.assertNotEqual(h1, h2)  # the same passphrase and salt: still another key
        a, b = sealed(b1, "the same words"), sealed(b1, "the same words")
        self.assertNotEqual(a, b)
        self.assertEqual(a[:4 + 88], b[:4 + 88])  # (the 68 bytes are the same in both)
        with self.assertRaises(vault.Bad):
            opened(b2, a)

    def test_a_file_is_what_the_written_format_says(self):
        """docs/vault.md, done here with Python's own hmac and a second AES."""
        salt, n, phrase = bytes(range(16)), vault.LOW, "correct horse battery"
        head, box = box_for(phrase, n, salt)
        text = json.dumps({"t": "Caf\u00e9 \u266a", "lines": ["x" * 50] * 120})
        raw = sealed(box, text)
        self.assertTrue(raw.startswith("SPV1"))
        data = base64.b64decode(raw[4:], validate=True)
        self.assertEqual(data[:68], head)
        self.assertEqual(data[:16], salt)
        self.assertEqual(int.from_bytes(data[16:20], "big"), n)
        kek = hashlib.pbkdf2_hmac("sha256", phrase.encode(), salt, n, 32)

        def hkdf(key, info):
            prk = hmac.new(salt, key, "sha256").digest()
            t1 = hmac.new(prk, info + b"\x01", "sha256").digest()
            return t1, hmac.new(prk, t1 + info + b"\x02", "sha256").digest()

        def ctr(key, start, data):
            a, out = aes_py.Aes(key), bytearray()
            for i in range(0, len(data), 16):
                ks = a.encrypt(((start + i // 16) % (1 << 128)).to_bytes(16, "big"))
                out += bytes(x ^ y for x, y in zip(data[i:i + 16], ks))
            return bytes(out)

        ek, mk = hkdf(kek, b"SongPad vault v1 wrap")
        self.assertEqual(hmac.new(mk, b"SPV1" + data[:52], "sha256").digest()[:16], data[52:68])
        key = ctr(ek, 0, data[20:52])
        fk, fm = hkdf(key, b"SongPad vault v1 file")
        self.assertEqual(hmac.new(fm, data[:-16], "sha256").digest()[:16], data[-16:])
        self.assertEqual(ctr(fk, int.from_bytes(data[68:84], "big"), data[84:-16]).decode(), text)


class Files(unittest.TestCase):
    def test_every_length_comes_back(self):
        head, box = box_for()
        for n in list(range(0, 40)) + [2303, 2304, 2305, 3052, 3053, 3054, 4607, 4608, 4609, 9216, 20001]:
            for unit in ("a", "\u00e9", "\u266a"):
                text = (unit * n)[:n]
                raw = sealed(box, text)
                self.assertEqual(len(raw) % 4, 0)
                got, rest = opened(box, raw)
                self.assertEqual(got, text, (n, unit))
                self.assertEqual(rest.strip(), b"")  # (spaces: what reads JSON skips them)

    def test_any_change_is_seen(self):
        head, box = box_for()
        raw = sealed(box, json.dumps({"lines": ["a line of a song"] * 400}))
        self.assertGreater(len(raw), 2 * vault.CHUNK)
        data = bytearray(base64.b64decode(raw[4:]))
        for at in list(range(0, 100)) + [len(data) // 2, len(data) - 17, len(data) - 16, len(data) - 1]:
            bent = bytearray(data)
            bent[at] ^= 0x20
            with self.assertRaises(vault.Bad, msg=at):
                opened(box, "SPV1" + base64.b64encode(bent).decode())
        for cut in (0, 3, 4, 100, 139, 140, len(raw) - 4, len(raw) - 3, vault.CHUNK, vault.CHUNK + 4):
            with self.assertRaises(Exception, msg=cut):
                opened(box, raw[:cut])
        with self.assertRaises(Exception):
            opened(box, raw + raw[4:])
        with self.assertRaises(Exception):
            opened(box, "SPV2" + raw[4:])
        with self.assertRaises(Exception):
            opened(box, raw[:5000] + "!!!!" + raw[5004:])

    def test_a_card_that_stops_writing_is_reported(self):
        head, box = box_for()
        got = []
        self.assertFalse(box.seal("x" * 9000, lambda piece, first: (got.append(1), len(got) < 2)[1]))
        self.assertEqual(len(got), 2)

    def test_the_start_of_a_file_tells_the_card(self):
        head, box = box_for()
        raw = sealed(box, "{}").encode()
        self.assertEqual(vault.head_of(raw), head)
        self.assertEqual(vault.head_of(raw[:vault.AT]), head)
        for other in (b"", b"SPV1", b'{"a": 1}', raw[:50], b"SPV1" + b"!" * 200, b"SPV1" + b"A" * 200):
            self.assertIsNone(vault.head_of(other))


def some_songs(st, n=3):
    ids = []
    for i in range(n):
        s = st.new_song("Song %d \u266a" % i)
        ids.append(s["id"])
        secs = {}
        for k in range(1 + i * 4):
            sec = st.new_section(s, "verse")
            sec["lines"] = [{"t": "line %d of %d \u00e9" % (j, k), "c": [[0, "Am"]]} for j in range(3 + 40 * (k == 2))]
            st.save_section(s["id"], sec)
            secs[sec["id"]] = sec
        tb = st.new_tab(s, tabs.new_tab("guitar", 2))
        st.save_song(s)
        st.snapshot(s, secs, {tb["id"]: tb}, 1000 + i, "test")
        st.save_muse(s["id"], {"v": 1, "sig": "x", "themes": []})
    st.add_idea("an idea \u266a", 1700000000, "202612")
    st.new_set("A set")
    return ids


def everything(st):
    """All a store can tell, as one value to compare."""
    out = {"index": st.index(), "sets": st.sets(), "ideas": st.list_ideas(), "cfg": st.settings()}
    for e in st.index():
        s = st.load_song(e["id"])
        out[e["id"]] = (s, [st.load_section(e["id"], k) for k in s["order"]],
                        [st.load_tab(e["id"], k) for k in s["tabs"]], st.revisions(e["id"]),
                        st.load_muse(e["id"]))
    return out


def files_of(card, kind=None):
    out = {}
    for p in sorted(card.files):
        if p.startswith(ROOT) and p.endswith(".json"):
            data = card.read(p, "rb")
            if kind is None or (data[:4] == b"SPV1") == kind:
                out[p] = data
    return out


def fresh():
    card = DeviceCard()
    for sub in ("songs", "ideas", "exports"):
        card.premake(ROOT + "/" + sub)
    return card, Store(card)


class InTheStore(unittest.TestCase):
    def test_with_the_keys_everything_is_written_sealed_and_read_back(self):
        card, st = fresh()
        head, st.box = box_for()
        st.save_settings(dict(st.settings(), key="ABC", theme=2))
        ids = some_songs(st)
        seen = everything(st)
        self.assertEqual(len(seen["index"]), 3)
        self.assertEqual(files_of(card, False), {})  # not one plain file of SongPad's
        self.assertGreater(len(files_of(card, True)), 20)
        for p, data in files_of(card).items():  # and no word of a song in any of them
            self.assertNotIn(b"line", data)
            self.assertNotIn(b"Song", data)
            self.assertEqual(data[4:4 + 88], base64.b64encode(head)[:88], p)
        again = Store(card)  # SongPad opened again: nothing without the keys ...
        self.assertTrue(again.shut())
        self.assertEqual(again.index(), [])
        self.assertIsNone(again.load_song(ids[0]))
        again.box = st.box   # ... everything with them
        self.assertEqual(everything(again), seen)

    def test_big_files_are_written_and_read_in_pieces(self):
        card, st = fresh()
        head, st.box = box_for()
        s = st.new_song("Long")
        sec = st.new_section(s, "verse")
        sec["lines"] = [{"t": "a long line of words number %d" % i, "c": []} for i in range(900)]
        calls = []
        write = card.write
        card.write = lambda p, data, mode="w": calls.append((mode, len(data))) or write(p, data, mode)
        self.assertTrue(st.save_section(s["id"], sec))
        card.write = write
        self.assertGreater(len(calls), 8)
        self.assertEqual(calls[0][0], "w")
        self.assertTrue(all(m == "b" for m, n in calls[1:]))
        self.assertTrue(all(n <= vault.CHUNK + 4 for m, n in calls))
        self.assertEqual(len(st.load_section(s["id"], sec["id"])["lines"]), 900)

    def test_a_damaged_sealed_file_is_taken_for_damaged_and_history_helps(self):
        card, st = fresh()
        head, st.box = box_for()
        ids = some_songs(st, 2)
        sid = ids[1]
        s = st.load_song(sid)
        p = st._item(sid, "sections", s["order"][0])
        data = card.read(p, "rb")
        card.files[p] = data[:200] + (b"B" if data[200:201] != b"B" else b"C") + data[201:]
        st2 = Store(card)
        st2.box = st.box
        got = st2.load_section(sid, s["order"][0])
        self.assertTrue(got and got["lines"])
        self.assertTrue(st2.rescued)

    def test_a_write_that_fails_is_reported(self):
        card, st = fresh()
        head, st.box = box_for()
        s = st.new_song("One")
        card.write = lambda *a, **k: False
        self.assertFalse(st.save_song(s))
        self.assertTrue(st.bad)

    def test_nothing_is_written_over_sealed_files_without_the_keys(self):
        card, st = fresh()
        head, st.box = box_for()
        some_songs(st, 1)
        before = dict(card.files)
        again = Store(card)
        again.need = bool(again.shut())
        self.assertIsNone(again.new_song("Plain over sealed"))
        self.assertFalse(again.save_settings({"theme": 1}))
        again.add_idea("x", 5, "202612")
        self.assertEqual({p: v for p, v in card.files.items() if p.endswith(".json")},
                         {p: v for p, v in before.items() if p.endswith(".json")})


def run(conv, stop_after=None):
    n = 0
    while not conv.step():
        n += 1
        if stop_after is not None and n >= stop_after:
            return None
    return n


class ChangingOver(unittest.TestCase):
    def setUp(self):
        self.card, st = fresh()
        st.save_settings(dict(st.settings(), key="KEY"))
        some_songs(st)
        self.card.write(ROOT + "/exports/Song.txt", "plain words for a friend")
        self.card.write(ROOT + "/songs/%s/track.bin" % st.index()[0]["id"], '{"n": 0}\n')
        self.seen = everything(st)
        self.plain = files_of(self.card)
        self.head, self.box = box_for()

    def store(self, plain=False):
        st = Store(self.card)
        st.box, st.plain = self.box, plain
        return st

    def test_on_and_off_again(self):
        st = self.store()
        c = Convert(st, True)
        run(c)
        self.assertEqual(c.files, len(self.plain) - 1)  # (the settings are the screen's to write)
        self.assertEqual((c.bad, c.songs), (0, 3))
        left = files_of(self.card, False)
        self.assertEqual(list(left), [ROOT + "/settings.json"])
        self.assertEqual(self.card.read(ROOT + "/exports/Song.txt"), "plain words for a friend")
        self.assertEqual(everything(self.store()), self.seen)
        c = Convert(self.store(), True, look=True)  # a check: all of them open
        run(c)
        self.assertEqual((c.files, c.bad), (len(self.plain) - 1, 0))
        c = Convert(self.store(True), False)
        run(c)
        self.assertEqual(c.files, len(self.plain) - 1)
        self.assertEqual(files_of(self.card), self.plain)  # byte for byte as before
        self.assertEqual(everything(Store(self.card)), self.seen)

    def test_the_power_goes_at_any_step_and_it_is_picked_up_again(self):
        whole = run(Convert(self.store(), True))
        run(Convert(self.store(True), False))
        self.assertEqual(files_of(self.card), self.plain)
        for stop in range(1, whole + 1):
            self.assertIsNone(run(Convert(self.store(), True), stop), stop)
            self.assertEqual(everything(self.store()), self.seen, stop)  # both kinds are read
            run(Convert(self.store(), True))  # SongPad opened again: the rest
            self.assertEqual(list(files_of(self.card, False)), [ROOT + "/settings.json"])
            self.assertEqual(everything(self.store()), self.seen, stop)
            self.assertIsNone(run(Convert(self.store(True), False), stop))
            self.assertEqual(everything(self.store(True)), self.seen, stop)
            run(Convert(self.store(True), False))
            self.assertEqual(files_of(self.card), self.plain, stop)

    def test_a_write_cut_short_is_written_again(self):
        for fault in (lambda w, p, data, mode: w(p, data[:len(data) // 2], mode),  # half, and "fine"
                      lambda w, p, data, mode: False):
            write, n = self.card.write, [0]

            def flaky(p, data, mode="w"):
                n[0] += 1
                return fault(write, p, data, mode) if n[0] % 9 == 0 else write(p, data, mode)
            self.card.write = flaky
            c = Convert(self.store(), True)
            run(c)
            self.card.write = write
            self.assertGreater(n[0], c.files + 3)  # (some were written twice)
            self.assertEqual(everything(self.store()), self.seen)
            run(Convert(self.store(True), False))
            self.assertEqual(files_of(self.card), self.plain)

    def test_a_card_that_stops_writing_stops_the_change(self):
        st = self.store()
        self.card.write = lambda *a, **k: False
        with self.assertRaises(OSError):
            run(Convert(st, True))
        del self.card.write
        self.assertEqual(files_of(self.card), self.plain)  # nothing was harmed

    def test_files_that_were_damaged_before_are_counted_and_left(self):
        victim = sorted(p for p in self.plain if "/sections/" in p)[0]
        self.card.files[victim] = b"\xff\xfe not text at all"
        c = Convert(self.store(), True)
        run(c)
        self.assertEqual(c.bad, 1)
        self.assertEqual(self.card.read(victim, "rb"), b"\xff\xfe not text at all")
        other = box_for("another passphrase")[1]
        st = self.store()
        st.box = other  # a file sealed with some other card's key
        c = Convert(st, False)
        run(c)
        self.assertEqual(c.files, 0)
        self.assertEqual(c.bad, len(self.plain) - 2)


class OnTheSimplestCard(unittest.TestCase):
    """The same through a folder on a computer (the simulator's kind of card)."""
    def test_round_trip(self):
        d = tempfile.mkdtemp()
        try:
            st = Store(FakeStorage(d))
            some_songs(st, 2)
            seen = everything(st)
            st.box = box_for()[1]
            run(Convert(st, True))
            st.save_settings(st.settings())
            for dp, dn, fn in os.walk(d):
                for f in fn:
                    if f.endswith(".json"):
                        with open(os.path.join(dp, f), "rb") as fh:
                            self.assertEqual(fh.read(4), b"SPV1", f)
            again = Store(FakeStorage(d))
            again.box = st.box
            self.assertEqual(everything(again), seen)
        finally:
            shutil.rmtree(d)


class OnAComputer(unittest.TestCase):
    """tools/vault.py does the format with Python's own libraries: what SongPad seals it
    opens, and what it seals SongPad opens."""
    PHRASE = "correct horse battery"

    def setUp(self):
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
        import io
        import vault as tool
        import card as card_tool
        self.tool, self.card_tool, self.io = tool, card_tool, io
        self.d = tempfile.mkdtemp()
        os.makedirs(self.d + "/picoware")
        self.st = st = Store(FakeStorage(self.d))
        st.save_settings(dict(st.settings(), key="KEY", theme=2))
        self.ids = some_songs(st)
        with open(self.d + ROOT + "/exports/Song.txt", "w") as f:
            f.write("plain words for a friend")
        with open(self.d + ROOT + "/songs/%s/track.bin" % self.ids[0], "wb") as f:
            f.write(b'{"n": 3}\nabc')
        self.seen = everything(st)
        self.plain = self.tree(self.d + ROOT)
        os.environ["SONGPAD_PASSPHRASE"] = self.PHRASE

    def tearDown(self):
        os.environ.pop("SONGPAD_PASSPHRASE", None)
        sys.path.remove(os.path.join(os.path.dirname(__file__), "..", "tools"))
        shutil.rmtree(self.d)

    def tree(self, d):
        out = {}
        for dp, dn, fn in os.walk(d):
            for f in fn:
                with open(os.path.join(dp, f), "rb") as fh:
                    out[os.path.relpath(os.path.join(dp, f), d)] = fh.read()
        return out

    def tool_says(self, *argv):
        out = self.io.StringIO()
        code = self.tool.main(list(argv), out)
        return code, out.getvalue()

    def songpad_encrypts(self):
        head, self.st.box = box_for(self.PHRASE)
        run(Convert(self.st, True))
        self.st._last = {}
        self.st.save_settings(self.st.settings())

    def test_the_tool_opens_what_songpad_sealed(self):
        self.songpad_encrypts()
        code, said = self.tool_says("list", self.d)
        self.assertEqual(code, 0)
        for i in range(3):
            self.assertIn("Song %d \u266a" % i, said)
        self.assertIn("3 songs", said)
        code, said = self.tool_says("show", self.d + ROOT + "/songs/%s/song.json" % self.ids[1])
        self.assertEqual(json.loads(said)["title"], "Song 1 \u266a")
        before = self.tree(self.d + ROOT)
        code, said = self.tool_says("open", self.d, self.d + "/copy")
        self.assertEqual(code, 0, said)
        self.assertEqual(self.tree(self.d + "/copy"), self.plain)  # byte for byte what was there
        self.assertEqual(self.tree(self.d + ROOT), before)         # and the card as it was
        self.assertIn("Nothing on", said)

    def test_the_wrong_passphrase_opens_nothing(self):
        self.songpad_encrypts()
        os.environ["SONGPAD_PASSPHRASE"] = self.PHRASE + " "
        for argv in (("list", self.d), ("open", self.d, self.d + "/copy"),
                     ("show", self.d + ROOT + "/index.json")):
            self.assertEqual(self.tool_says(*argv), (2, ""))
        self.assertFalse(os.path.exists(self.d + "/copy"))

    def test_a_damaged_file_is_named_and_the_rest_is_opened(self):
        self.songpad_encrypts()
        victim = sorted(p for p in self.plain if "sections" in p)[0]
        with open(os.path.join(self.d + ROOT, victim), "r+b") as f:
            f.seek(300)
            f.write(b"B" if f.read(1) != b"B" else b"C")
        code, said = self.tool_says("open", self.d, self.d + "/copy")
        self.assertEqual(code, 2)
        self.assertIn(victim, said)
        got = self.tree(self.d + "/copy")
        self.assertEqual({p: v for p, v in got.items() if p != victim},
                         {p: v for p, v in self.plain.items() if p != victim})

    def test_songpad_opens_what_the_tool_sealed(self):
        code, said = self.tool_says("seal", self.d, self.d + "/new", "--rounds", "7000")
        self.assertEqual(code, 0, said)
        self.assertEqual(self.tree(self.d + ROOT), self.plain)
        new = self.tree(self.d + "/new")
        self.assertEqual(set(new), set(self.plain))
        for p, data in new.items():
            self.assertEqual(data[:4] == b"SPV1", p.endswith(".json") and not p.startswith("exports"), p)
        shutil.rmtree(self.d + ROOT)
        shutil.move(self.d + "/new", self.d + ROOT)
        st = Store(FakeStorage(self.d))
        with open(self.d + st.shut(), "rb") as f:
            head = vault.head_of(f.read(vault.AT))
        self.assertEqual(vault.rounds(head), 7000)
        s = vault.Stretch(self.PHRASE, head[:16], 7000)
        while not s.step():
            pass
        st.box = vault.unwrap(s.key(), head)
        self.assertEqual(everything(st), self.seen)
        # and round again with the tool
        self.assertEqual(self.tool_says("open", self.d, self.d + "/copy")[0], 0)
        self.assertEqual(self.tree(self.d + "/copy"), self.plain)
        # what the tool refuses
        self.assertEqual(self.tool_says("seal", self.d, self.d + "/again")[0], 2)  # encrypted already
        self.assertEqual(self.tool_says("open", self.d, self.d + "/copy")[0], 2)   # there already
        self.assertEqual(self.tool_says("list", self.d + "/copy")[0], 2)           # nothing encrypted

    def test_a_card_that_was_being_changed_over(self):
        head, self.st.box = box_for(self.PHRASE)
        cfg = self.st.settings()
        box, self.st.box = self.st.box, None
        cfg["vault"] = {"st": "on", "h": base64.b64encode(head).decode()}
        self.st.save_settings(cfg)   # the mark, then the power went after some files
        self.st.box = box
        run(Convert(self.st, True), 9)
        kinds = {v[:4] == b"SPV1" for p, v in self.tree(self.d + ROOT).items() if p.endswith(".json")}
        self.assertEqual(kinds, {True, False})
        self.assertEqual(self.tool_says("open", self.d, self.d + "/copy")[0], 0)
        self.assertEqual(self.tree(self.d + "/copy"), self.plain)

    def test_the_other_card_tools_leave_an_encrypted_card_alone(self):
        self.songpad_encrypts()
        before = self.tree(self.d + ROOT)
        self.assertEqual(self.card_tool.problems(self.d + ROOT), [])  # (heal takes it for whole)
        with open(os.devnull, "w") as null:
            old, sys.stdout = sys.stdout, null
            try:
                self.assertEqual(self.card_tool.examples(self.d), 2)
                self.assertEqual(self.card_tool.songs(self.d), 0)
            finally:
                sys.stdout = old
        self.assertEqual(self.tree(self.d + ROOT), before)
        with open(self.d + ROOT + "/index.json", "r+b") as f:
            f.truncate(80)
        self.assertTrue(self.card_tool.problems(self.d + ROOT))


if __name__ == "__main__":
    unittest.main()
