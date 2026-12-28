"""Song packs (pack.py): what goes in comes out, on another card, as new songs. A pack
that was changed, cut, made with another key or filled with nonsense adds nothing."""
import hashlib, hmac, json, os, random, shutil, sys, tempfile, unittest, zlib
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "apps"), HERE]
import test_prompt  # noqa: F401  (sets up stand-ins for the picoware modules)
import test_track as tt
from devicecard import DeviceCard
from spad import examples, fmt, pack, seal, tabs, take
from spad.store import Store, ROOT
sys.path.insert(0, os.path.join(HERE, "..", "tools"))
import songpack  # noqa: E402

KEY = seal.key_ok("ABCDE-FGHIJ-KLMNO-PQRST-UVWX" + seal._mark("ABCDEFGHIJKLMNOPQRSTUVWX"))


def card():
    c = DeviceCard()
    for d in ("songs", "ideas", "exports"):
        c.premake(ROOT + "/" + d)
    return c


def made(store, sids=None, key=None, salt=None):
    """The bytes of a pack of these songs."""
    out = []
    w = pack.Writer(out.append, key, salt)
    for _ in pack.give(store, sids or [e["id"] for e in store.songs()], w, made="test"):
        pass
    data = b"".join(out)
    assert w.size == len(data)
    return data


def raw(lines, key=None, salt=b"S" * 16):
    """A pack made here, with the standard library only, of any lines at all."""
    body = zlib.compress("".join(json.dumps(o) + "\n" if not isinstance(o, str) else o
                                 for o in lines).encode())
    if not key:
        head = b"SPK1\0" + bytes(16) + body
        return head + hashlib.sha256(head).digest()
    ek, mk = seal.pack_keys(key, salt)
    b = bytearray(body)
    seal.Ctr(ek, plain=True).run(b)
    head = b"SPK1\1" + salt + bytes(b)
    return head + hmac.new(mk, head, hashlib.sha256).digest()


def taken(store, data, key=None, step=0):
    """Take a pack in, as the app does. Returns the songs that were added."""
    r = pack.Reader(lambda at, n: data[at:at + n], len(data), key)
    for _ in r.check():
        pass
    t = take.Taker(store)
    for o in r.lines():
        t.add(o)
    t.end()
    return t.made


def whole_song(store, sid):
    """Everything a song is, without the names of its files."""
    s = store.load_song(sid)
    secs, tbs = store.load_sections(s), store.load_tabs(s)
    return ({k: s.get(k) for k in ("title", "key", "mode", "tempo", "time", "capo", "tags", "wav")},
            [(secs[c]["type"], secs[c]["label"], secs[c]["lines"]) for c in s["order"]],
            [{k: v for k, v in tbs[t].items() if k != "id"} for t in s["tabs"]])


class Packs(unittest.TestCase):
    def setUp(self):
        self.c = card()
        self.st = Store(self.c)
        examples.add(self.st)
        s = self.st.load_song(self.st.songs()[0]["id"])
        s["wav"] = {"p": "/music/take 3.wav", "q": 1, "m": [400, 3010], "b": 2,
                    "x": [[0, 3, 0], [54, 4, 1]], "l": "/music/sp12ab34.wav", "o": 1}
        s["tags"] = ["demo", "caf\u00e9"]
        self.st.save_song(s)
        self.all = [e["id"] for e in self.st.songs()]

    def test_songs_come_out_as_they_went_in_on_another_card(self):
        for key in (None, KEY):
            data = made(self.st, key=key)
            other = Store(card())
            got = taken(other, data, key)
            self.assertEqual([t for _, t in got], [e["t"] for e in self.st.songs()])
            for sid, (new, _) in zip(self.all, got):
                a, b = whole_song(self.st, sid), whole_song(other, new)
                if a[0]["wav"]:  # the louder copy belongs to the card it was made on
                    a[0]["wav"] = {k: v for k, v in a[0]["wav"].items() if k not in "lo"}
                self.assertEqual(a, b)
            # repeats of a section are still one section, said twice
            s = other.load_song(got[1][0])
            src = self.st.load_song(self.all[1])
            self.assertEqual(len(set(s["order"])), len(set(src["order"])))
        self.assertLess(len(data), 9000)  # five songs

    def test_a_pack_is_what_the_format_says_with_ordinary_tools(self):
        data = made(self.st, self.all[:1])
        self.assertEqual((data[:4], data[4], data[5:21]), (b"SPK1", 0, bytes(16)))
        self.assertEqual(hashlib.sha256(data[:-32]).digest(), data[-32:])
        lines = [json.loads(x) for x in zlib.decompress(data[21:-32]).decode().split("\n") if x]
        self.assertEqual(lines[0], {"songpad": 1, "kind": "songs", "made": "test", "songs": 1})
        self.assertEqual(sorted(lines[1]["song"]),
                         ["capo", "id", "key", "mode", "order", "tabs", "tags", "tempo", "time", "title", "wav"])
        self.assertEqual([sorted(x)[0] for x in lines[2:]],
                         ["section"] * len(set(lines[1]["song"]["order"])) + ["tab"] * len(lines[1]["song"]["tabs"]))
        # encrypted: HKDF, AES-256 in counter mode from 0, HMAC over all that comes before
        salt = bytes(range(16))
        enc = made(self.st, self.all[:1], KEY, salt)
        prk = hmac.new(salt, KEY.encode(), hashlib.sha256).digest()
        t1 = hmac.new(prk, b"SongPad pack v1\x01", hashlib.sha256).digest()
        t2 = hmac.new(prk, t1 + b"SongPad pack v1\x02", hashlib.sha256).digest()
        self.assertEqual((enc[:5], enc[5:21]), (b"SPK1\1", salt))
        self.assertEqual(hmac.new(t2, enc[:-32], hashlib.sha256).digest(), enc[-32:])
        body = bytearray(enc[21:-32])
        seal.Ctr(t1, plain=True).run(body)
        self.assertEqual(bytes(body), data[21:-32])
        # and a pack made with ordinary tools is taken in
        for key in (None, KEY):
            got = taken(Store(card()), raw(lines, key), key)
            self.assertEqual(len(got), 1)

    def test_a_pack_never_replaces_anything(self):
        before = self.c.tree() if hasattr(self.c, "tree") else None
        data = made(self.st)
        n = len(self.all)
        for k in (1, 2):
            taken(self.st, data)
            self.assertEqual(len(self.st.songs()), n * (k + 1))
        for sid in self.all:  # the songs that were there are as they were
            self.assertTrue(self.st.load_song(sid))
        if before is not None:
            now = self.c.tree()
            for path in before:
                if not path.endswith("index.json"):
                    self.assertEqual(now.get(path) if isinstance(now, dict) else path in now,
                                     before.get(path) if isinstance(before, dict) else True, path)

    def test_a_changed_or_cut_pack_or_a_wrong_key_adds_nothing(self):
        other_key = seal.new_key()
        for key in (None, KEY):
            data = made(self.st, key=key)
            st = Store(card())
            bad = [data[:-1], data[:40], data + b"\0", b"", b"SPK1", b"RIFF" + data[4:],
                   data[:4] + b"\2" + data[5:]]
            for i in (4, 5, 20, 21, 22, len(data) // 2, len(data) - 33, len(data) - 32, len(data) - 1):
                bad.append(data[:i] + bytes([data[i] ^ 1]) + data[i + 1:])
            for b in bad:
                with self.assertRaises(pack.BadPack):
                    taken(st, b, key)
            if key:
                with self.assertRaises(pack.BadPack):
                    taken(st, data, other_key)
            self.assertEqual(st.songs(), [])
        with self.assertRaises(pack.BadPack):  # too large to be looked at
            pack.Reader(lambda at, n: b"SPK1\0", pack.MOST + 1)

    def test_nonsense_inside_a_sound_pack_adds_nothing_bad(self):
        head = {"songpad": 1, "kind": "songs"}
        song = {"title": "Ok", "order": ["c0aaaa"], "tabs": ["t0aaaa"]}
        sec = {"id": "c0aaaa", "lines": [{"t": "la", "c": []}]}
        st = Store(card())
        for lines in ([{"songpad": 2}], [head, "not json\n"], [head, "[1, 2]\n", "7\n", "\n"],
                      ["x" * (pack.LINE + 10) + "\n"], [head, {"song": {"title": "A" * 70000}}] * 2):
            try:
                taken(st, raw(lines))
            except pack.BadPack:
                pass
        self.assertLessEqual(len(st.songs()), 1)
        z = zlib.compress(b" " * (pack.MOST + 100))  # unpacks to more than is allowed
        head2 = b"SPK1\0" + bytes(16) + z
        with self.assertRaises(pack.BadPack):
            taken(st, head2 + hashlib.sha256(head2).digest())
        # every field, of the wrong kind or far too much of it
        st = Store(card())
        wild = [head,
                {"song": {"title": "Evil\x00\x1b[2J" + "T" * 90, "key": "H", "mode": 3, "tempo": 10 ** 9,
                          "time": "17/16", "capo": -4, "tags": "x", "id": "../../apps",
                          "order": ["c0aaaa", "../../x", 5, "c0bbbb", "c0aaaa", "c0cccc"] + ["c0aaaa"] * 500,
                          "tabs": ["t0aaaa", "t0bbbb", "t0cccc", "../t", "t0dddd"],
                          "wav": {"p": "/music/../picoware/x.wav"}, "rev": "x"}},
                {"section": dict(sec, id="../../x")}, {"section": {"id": "c0cccc", "lines": 5}},
                {"section": {"id": "c0aaaa", "type": "rant", "label": ["x"],
                             "lines": [{"t": "A" * 5000, "c": [[10 ** 9, "G"], ["x", "G"], [2, 5], [3, "G" * 99],
                                                             [1, "Am"], [0, "\x00"]] + [[4, "D"]] * 99},
                                       "x", {"t": 5, "c": "x"}] + [{"t": "z", "c": []}] * 999}},
                {"section": dict(sec, id="c0bbbb"), "tab": {"id": "t0bbbb"}},
                {"tab": {"id": "t0aaaa", "inst": "guitar", "steps": 8, "strings": 99, "tuning": "x",
                         "name": "N" * 500, "bars": [{"n": [[0, 0, "3"], [9, 0, "3"], [0, 9, "3"], [1, 1, "99999999"],
                                                           [2, 2, "5h7"], [3, 3, "rm -rf"], [4, 4, ""], "x", [5]]},
                                                     {"n": "x"}, {}] + [{"n": []}] * 999}},
                {"tab": {"id": "t0cccc", "inst": "drums", "steps": 4, "rows": ["HH", "XX", "HH", "BD"],
                         "bars": [{"HH": "x-x-", "BD": "o", "SD": "oooo"}, {"HH": "x-\x00-", "BD": 5}]}},
                {"tab": {"id": "t0dddd", "inst": "theremin", "steps": 4, "bars": []}},
                {"tab": {"id": "t0dddd", "inst": "drums", "steps": 400, "rows": ["HH"], "bars": []}},
                {"song": "x"}, {"section": sec},  # (belongs to no song)
                {"song": dict(song, title="")}, {"section": sec}, {"mystery": 1}]
        got = taken(st, raw(wild))
        self.assertEqual([t for _, t in got], ["Evil[2J" + "T" * 33, "Untitled"])
        s = st.load_song(got[0][0])
        self.assertEqual((s["key"], s["mode"], s["tempo"], s["time"], s["capo"], s["tags"], "wav" in s),
                         ("C", "major", 100, "4/4", 0, [], False))
        self.assertEqual(len(s["order"]), 199)  # c0aaaa and c0bbbb, as often as it said (cut at 200)
        self.assertEqual(len(set(s["order"])), 2)
        secs, tbs = st.load_sections(s), st.load_tabs(s)
        a = secs[s["order"][0]]
        self.assertEqual((a["type"], a["label"], len(a["lines"])), ("verse", "Verse", 199))
        self.assertEqual((len(a["lines"][0]["t"]), a["lines"][0]["c"][:2], len(a["lines"][0]["c"])),
                         (200, [[1, "Am"], [4, "D"]], 40))
        self.assertEqual(a["lines"][1], {"t": "", "c": []})
        g, d = [tbs[t] for t in s["tabs"]]
        self.assertEqual((g["strings"], g["tuning"], len(g["name"]), len(g["bars"])),
                         (6, list(tabs.GUITAR), 30, 100))
        self.assertEqual(g["bars"][0]["n"], [[0, 0, "3"], [2, 2, "5h7"]])
        self.assertEqual((d["rows"], d["bars"]), (["HH", "BD"], [{"HH": "x-x-", "BD": "----"},
                                                                 {"HH": "----", "BD": "----"}]))
        # nothing but song folders was written, under names made here
        for path in self.paths(st):
            self.assertTrue(path.startswith(ROOT + "/"), path)
            self.assertNotIn("..", path)
        # and the app's own code can show and play all of it
        for sid, _ in got:
            s = st.load_song(sid)
            secs, tbs = st.load_sections(s), st.load_tabs(s)
            fmt.to_chordpro(s, secs, tbs, 1)
            fmt.to_text(s, secs, tbs, -3)
            for t in tbs.values():
                for b in range(len(t["bars"])):
                    for step in range(t["steps"]):
                        tabs.step_sound(t, b, step)
                        tabs.step_notes(t, b, step)

    def paths(self, st):
        out = []

        def walk(d):
            for n in st.st.listdir(d):
                if n in (".", ".."):
                    continue
                p = d.rstrip("/") + "/" + n
                if st.st.is_directory(p):
                    walk(p)
                else:
                    out.append(p)
        walk("/")
        return out

    def test_a_card_that_stops_writing_leaves_no_half_song(self):
        data = made(self.st, self.all[1:2])
        st = Store(card())
        real, n = st.st.write, [0]

        def write(path, data_, mode="w"):
            n[0] += 1
            return False if n[0] == stop[0] else real(path, data_, mode)
        st.st.write = write
        failed = 0
        for k in range(1, 40):  # one write fails: the first, the second, ...
            stop = [k]
            n[0] = 0
            try:
                got = taken(st, data)
            except OSError:
                failed += 1
                self.assertEqual(st.songs(), [], k)
                self.assertEqual([p for p in self.paths(st) if "/songs/" in p], [], k)
                continue
            # (a write that is made again later, like the song's own file, may fail once)
            self.assertEqual([e["id"] for e in st.songs()], [got[0][0]], k)
            self.assertEqual(whole_song(st, got[0][0]), whole_song(self.st, self.all[1]), k)
            stop[0] = -1
            st.delete_song(got[0][0])
        self.assertGreater(failed, 3)

    def test_a_song_with_more_than_a_card_folder_holds(self):
        s = self.st.new_song("Long one")
        for i in range(40):  # (36 fit)
            sec = self.st.new_section(s)
            if not sec:
                break
            sec["lines"] = [{"t": "Section %d" % i, "c": []}]
            self.st.save_section(s["id"], sec)
        self.st.save_song(s)
        other = Store(card())
        got = taken(other, made(self.st, [s["id"]]))
        self.assertEqual(len(other.load_song(got[0][0])["order"]), 36)


class InTheApp(tt.Base):
    """Song > Export > Song pack, and Settings > Song packs, with stand-ins for the
    card and the display."""

    def setUp(self):
        super().setUp()
        os.makedirs(self.root + "/picoware/songpad/exports", exist_ok=True)
        self.typed = None
        self.a.ask = lambda title, initial, cb, n=0: cb(self.typed)

    def tearDown(self):
        p = self.a.pk
        if p and p.get("f"):
            p["f"].close()
        super().tearDown()

    def spk(self):
        d = self.root + "/picoware/songpad/exports"
        return sorted(n for n in os.listdir(d) if n.endswith(".spk"))

    def export(self, row):
        self.a.info_enter("export")
        self.pick("Song pack")
        if row:
            self.pick(row)
        for _ in range(400):
            if self.a.mode != "pack" or self.a.pk["m"] != "work":
                break
            self.idle(30)

    def take(self, name="Wayfaring_Stranger.spk"):
        a = self.a
        a.packs()
        self.idle()
        self.key(tt.ENTER)  # Open a song pack: the exports folder
        self.assertEqual(a.pk["m"], "pick")
        a.sel = [i for i, x in enumerate(a.pk["list"]) if x.startswith(name)][0]
        self.key(tt.ENTER)
        for _ in range(400):
            if a.pk["m"] != "work":
                break
            self.idle(30)

    def test_a_song_goes_out_and_comes_back_as_a_new_song(self):
        a = self.a
        self.export("Write it unencrypted")
        self.assertEqual((a.mode, a.pk), ("blades", None))
        self.assertEqual(self.spk(), ["Wayfaring_Stranger.spk"])
        self.assertTrue(a.msg.startswith("Saved Wayfaring_Stranger.spk, 0."), a.msg)
        self.assertNotIn("key", a.cfg)
        self.take()
        self.assertEqual(a.msg, "Added: Wayfaring Stranger")
        songs = a.store.songs()
        self.assertEqual([e["t"] for e in songs], ["Wayfaring Stranger"] * 2)
        self.assertEqual(whole_song(a.store, songs[0]["id"]), whole_song(a.store, songs[1]["id"]))
        self.assertEqual(a.pk["m"], "home")
        self.key(tt.BACK)
        self.assertEqual(a.pk, None)

    def test_the_first_pack_can_make_the_song_key_and_shows_it(self):
        a = self.a
        self.export("Make a key")
        key = seal.key_ok(a.cfg.get("key"))
        self.assertTrue(key)
        self.assertEqual(Store(self.card).settings().get("key"), key)  # (it is on the card)
        self.assertEqual((a.mode, a.pk["m"]), ("pack", "key"))
        self.idle()  # the key is on the screen
        with open(self.root + "/picoware/songpad/exports/" + self.spk()[0], "rb") as f:
            data = f.read()
        self.assertEqual(data[:5], b"SPK1\1")
        self.assertEqual(len(taken(Store(card()), data, key)), 1)
        self.key(tt.ENTER)
        self.assertEqual((a.mode, a.pk), ("blades", None))
        # from now on packs are encrypted without a question
        os.remove(self.root + "/picoware/songpad/exports/" + self.spk()[0])
        self.export(None)
        self.assertTrue(a.msg.startswith("Encrypted: "), a.msg)
        # and it opens its own packs
        self.take()
        self.assertEqual(len(a.store.songs()), 2)

    def test_a_pack_made_with_another_key_asks_for_it(self):
        a = self.a
        other = Store(card())
        examples.add(other)
        with open(self.root + "/picoware/songpad/exports/band.spk", "wb") as f:
            f.write(made(other, key=KEY))
        self.typed = "nonsense"
        self.take("band.spk")
        self.pick("Type the pack's key")
        self.assertEqual(a.msg, "Not a whole key: 25 letters and digits")
        self.assertEqual(len(a.store.songs()), 1)
        self.typed = seal.show_key(KEY).lower()
        self.take("band.spk")
        self.pick("Type the pack's key")
        for _ in range(400):
            if a.pk["m"] != "work":
                break
            self.idle(30)
        self.assertEqual(a.msg, "Added 5 songs")
        self.assertEqual(len(a.store.songs()), 6)
        self.assertEqual(a.cfg.get("key"), KEY)  # the band's key is now this device's too
        # a device with a key of its own says that the pack is not made with it
        a.cfg["key"] = seal.new_key()
        self.take("band.spk")
        self.assertTrue(a.pop)
        self.pick("Leave it")
        self.assertEqual(len(a.store.songs()), 6)

    def test_a_damaged_pack_and_a_file_that_is_no_pack_add_nothing(self):
        a = self.a
        data = made(a.store)
        d = self.root + "/picoware/songpad/exports/"
        for name, body, says in (("cut.spk", data[:-9], "This pack is damaged"),
                                 ("flip.spk", data[:30] + bytes([data[30] ^ 4]) + data[31:], "This pack is damaged"),
                                 ("text.spk", b"just some text, long enough to be looked at " * 3, "This is not a song pack"),
                                 ("none.spk", b"", "This is not a song pack")):
            with open(d + name, "wb") as f:
                f.write(body)
            self.take(name)
            self.assertEqual(a.msg, says, name)
            self.assertEqual(len(a.store.songs()), 1)
            self.assertEqual(a.pk["m"], "home")
            self.key(tt.BACK)

    def test_back_or_a_full_card_leaves_no_half_pack(self):
        a = self.a
        r = random.Random(5)
        for _ in range(30):  # a long song: writing it takes more than one go
            sec = a.store.new_section(a.song)
            sec["lines"] = [{"t": " ".join("%x" % r.getrandbits(24) for _ in range(6)), "c": []}
                            for _ in range(4)]
            a.store.save_section(a.song["id"], sec)
        a.store.save_song(a.song)
        real = a.store.load_section

        def load_section(*x):
            tt.World.ms += 30  # (the card takes its time)
            return real(*x)
        a.store.load_section = load_section
        a.info_enter("export")
        self.pick("Song pack")
        self.pick("Write it unencrypted")
        self.assertEqual(a.pk["m"], "work")
        self.idle(ticks=3)
        self.assertEqual(a.pk["m"], "work")
        self.key(tt.BACK)
        self.assertEqual((a.mode, a.msg, self.spk()), ("blades", "Stopped", []))
        self.card.full_at = self.card.wrote + 100
        self.export("Write it unencrypted")
        self.assertEqual((a.mode, a.msg, self.spk()), ("blades", "Could not write the pack", []))


class Tool(unittest.TestCase):
    """tools/songpack.py reads and writes the same files with Python's own libraries."""

    def setUp(self):
        self.st = Store(card())
        examples.add(self.st)
        self.sids = [e["id"] for e in self.st.songs()]

    def test_it_reads_what_songpad_writes(self):
        for key in (None, KEY):
            data = made(self.st, self.sids[:2], key, b"\x07" * 16)
            r = pack.Reader(lambda at, n: data[at:at + n], len(data), key)
            for _ in r.check():
                pass
            self.assertEqual(songpack.read_pack(data, key), list(r.lines()))
            self.assertEqual(songpack.is_encrypted(data), bool(key))

    def test_songpad_reads_what_it_writes(self):
        lines = songpack.read_pack(made(self.st))
        for key in (None, KEY):
            other = Store(card())
            got = taken(other, songpack.write_pack(lines, key), key)
            self.assertEqual([t for _, t in got], [e["t"] for e in self.st.songs()])
            for (new, _), old in zip(got, self.sids):
                self.assertEqual(whole_song(other, new), whole_song(self.st, old))
        # the same lines without their first one get a header of their own
        self.assertEqual(len(taken(Store(card()), songpack.write_pack(lines[1:]))), 5)
        # and the file it writes is the one SongPad writes, but for how small it got
        a, b = songpack.write_pack(lines, KEY, b"s" * 16), made(self.st, None, KEY, b"s" * 16)
        self.assertEqual(a[:21], b[:21])
        self.assertLess(len(a), len(b))

    def test_what_it_refuses(self):
        data = made(self.st, self.sids[:1], KEY)
        for bad, why in ((data[:-1], "damaged"), (data[:40] + bytes([data[40] ^ 1]) + data[41:], "damaged"),
                         (b"RIFF" + data[4:], "not a song pack"), (b"", "not a song pack"),
                         (data[:4] + b"\x02" + data[5:], "newer")):
            with self.assertRaises(songpack.Bad) as e:
                songpack.read_pack(bad, KEY)
            self.assertIn(why, str(e.exception))
        other = seal.new_key()
        for key, why in ((None, "needs its song key"), (other, "Wrong song key")):
            with self.assertRaises(songpack.Bad) as e:
                songpack.read_pack(data, key)
            self.assertIn(why, str(e.exception))
        # a small file that unpacks to more than SongPad reads
        with self.assertRaises(songpack.Bad) as e:
            songpack.read_pack(raw(['{"songpad": 1}', " " * (5 << 20)]))
        self.assertIn("too large", str(e.exception))
        with self.assertRaises(songpack.Bad):
            songpack.write_pack([{"section": {"id": "c00001", "lines": [{"t": "x" * 70000}]}}])

    def test_the_songs_as_text(self):
        lines = songpack.read_pack(made(self.st))
        text = songpack.show(lines)
        self.assertIn("Amazing Grace\n=============\nKey G major, 80 bpm, 3/4\n", text)
        self.assertIn("\n[Verse 1]\n G                 C         G\n"
                      "Amazing grace, how sweet the sound\n", text)
        self.assertIn("Melody (guitar, ", text)
        # nonsense in a pack is shown as far as it goes, never an error
        songpack.show([{"song": 3}, {"song": {"order": 5, "capo": "x"}}, {"section": {"lines": 4}},
                       {"section": {"id": "c1", "lines": [3, {"c": [3, [1], ["a", "b"], [2, 5]]}]}},
                       {"tab": {"bars": 9}}, {"section": {"id": [1]}},
                       {"song": {"order": ["c1", None]}}])

    def test_from_the_command_line(self):
        import io
        d = tempfile.mkdtemp()
        try:
            spk, jl, back = (os.path.join(d, n) for n in ("a.spk", "a.jsonl", "b.spk"))
            with open(spk, "wb") as f:
                f.write(made(self.st, self.sids[:1], KEY))
            out = io.StringIO()
            self.assertEqual(songpack.main(["lines", spk, "--key", seal.show_key(KEY).lower()], out), 0)
            with open(jl, "w", encoding="utf-8") as f:
                f.write(out.getvalue())
            out = io.StringIO()
            self.assertEqual(songpack.main(["make", jl, back], out), 0)
            self.assertIn("not encrypted", out.getvalue())
            with open(back, "rb") as f:
                self.assertEqual(len(taken(Store(card()), f.read())), 1)
            out = io.StringIO()
            self.assertEqual(songpack.main(["show", back], out), 0)
            self.assertIn("Amazing Grace", out.getvalue())
            out = io.StringIO()
            self.assertEqual(songpack.main(["key"], out), 0)
            self.assertTrue(seal.key_ok(out.getvalue()))
            err, sys.stderr = sys.stderr, io.StringIO()
            try:
                self.assertEqual(songpack.main(["show", spk, "--key", "ABC"], io.StringIO()), 1)
                self.assertEqual(songpack.main(["show", jl], io.StringIO()), 1)
                self.assertEqual(songpack.main(["show", os.path.join(d, "none.spk")], io.StringIO()), 1)
                said = sys.stderr.getvalue()
            finally:
                sys.stderr = err
            self.assertIn("not a whole song key", said)
            self.assertIn("not a song pack", said)
        finally:
            shutil.rmtree(d)


if __name__ == "__main__":
    unittest.main()
