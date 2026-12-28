"""The backup of everything: what it holds (songs, sets, ideas, settings), the text
parts it is cut into for QR codes (armor.py), putting those together again from a
note that was copied by hand, and the screens: Back up everything, the codes, and
restoring from the text."""
import base64, hashlib, io, os, random, shutil, sys, tempfile, unittest
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "apps"), HERE]
import test_prompt  # noqa: F401  (sets up stand-ins for the picoware modules)
import test_track as tt
import test_pack as tp
from spad import armor, examples, pack, qr, seal, take
from spad.store import Store

B = tt.B

KEY = tp.KEY


def everything(st):
    """A card with songs (one pinned), two sets, ideas of two months, and settings."""
    examples.add(st)
    ids = [e["id"] for e in st.songs()]
    st.set_pin(ids[3], True)
    sets = [{"id": "l0001", "name": "Friday", "songs": [ids[4], ids[0], ids[4]]},
            {"id": "l0002", "name": "Empty", "songs": []}]
    st.save_sets(sets)
    st.add_idea("a bridge in a minor key", 1700000000, "2026-11")
    st.add_idea("rhyme: river / deliver", 1700000100, "2026-12")
    st.add_idea("caf\u00e9 at closing time", 1700000200, "2026-12")
    cfg = st.settings()
    cfg.update({"anim": "quick", "theme": 2, "click": 0, "key": KEY})
    st.save_settings(cfg)
    return ids


def made(st, key=None):
    out = []
    w = pack.Writer(out.append, key)
    for _ in pack.give(st, [e["id"] for e in st.songs()], w, "backup", "test"):
        pass
    return b"".join(out)


def restored(st, data, key=None):
    r = pack.Reader(lambda at, n: data[at:at + n], len(data), key)
    for _ in r.check():
        pass
    t = take.Taker(st)
    for o in r.lines():
        t.add(o)
    t.end()
    return t


def parts_of(data, v=19):
    per = armor.room(qr.capacity(v))
    n = armor.count(len(data), per)
    return [armor.part(data[(k - 1) * per:k * per], armor.ident(data), k, n) for k in range(1, n + 1)]


def joined(text):
    raw = text if isinstance(text, bytes) else text.encode()
    p = armor.Parts(lambda at, n: raw[at:at + n], len(raw))
    for _ in p.scan():
        pass
    got = b""
    while len(got) < p.out:
        got += p.get(len(got), 700)
    return got


class WhatABackupHolds(unittest.TestCase):
    def setUp(self):
        self.st = Store(tp.card())
        self.ids = everything(self.st)

    def test_everything_comes_back_on_an_empty_card(self):
        for key in (None, KEY):
            other = Store(tp.card())
            t = restored(other, made(self.st, key), key)
            self.assertEqual((len(t.made), t.sets, t.ideas, t.kind), (5, 2, 3, "backup"))
            new = [e["id"] for e in other.index()]
            for a, b in zip([e["id"] for e in self.st.songs()], [i for i, _ in t.made]):
                self.assertEqual(tp.whole_song(other, b), tp.whole_song(self.st, a))
            self.assertEqual(set(new), {i for i, _ in t.made})
            self.assertFalse(set(new) & set(self.ids))  # (new names, as for any pack)
            # the pin, and the sets with the same songs in the same order
            title = {e["id"]: e["t"] for e in other.index()}
            self.assertEqual([e["t"] for e in other.index() if e.get("p")], ["Greensleeves"])
            self.assertEqual([(s["name"], [title[i] for i in s["songs"]]) for s in other.sets()],
                             [("Friday", ["Wayfaring Stranger", "Amazing Grace", "Wayfaring Stranger"]),
                              ("Empty", [])])
            self.assertEqual([(i["text"], i["ts"]) for i in other.list_ideas()],
                             [(i["text"], i["ts"]) for i in self.st.list_ideas()])
            self.assertEqual(sorted(other._ls(other.root + "/ideas")),
                             ["ideas-2026-11.json", "ideas-2026-12.json"])
            self.assertEqual(t.cfg, {"anim": "quick", "theme": 2, "uisound": 0, "click": 0, "inst": 1})

    def test_the_song_key_is_never_in_a_backup(self):
        import zlib
        text = zlib.decompress(made(self.st)[21:-32]).decode()
        self.assertNotIn(KEY, text)
        self.assertNotIn('"key": "' + KEY[:5], text)
        self.assertIn('"settings"', text)

    def test_a_song_pack_cannot_bring_sets_ideas_or_settings(self):
        lines = [{"songpad": 1, "kind": "songs"}, {"set": {"name": "Sneaked in", "songs": []}},
                 {"idea": {"ym": "2026-12", "ts": 1, "text": "not yours"}},
                 {"settings": {"theme": 2}}]
        other = Store(tp.card())
        t = restored(other, tp.raw(lines))
        self.assertEqual((other.sets(), other.list_ideas(), t.cfg), ([], [], None))

    def test_nonsense_in_a_backup_is_left_out(self):
        other = Store(tp.card())
        t = restored(other, tp.raw([
            {"songpad": 1, "kind": "backup"},
            {"song": {"id": "s00aaaa", "title": "One", "order": [], "tabs": [], "pin": 1}},
            {"set": {"name": "x" * 90, "songs": ["s00aaaa", "../../etc", 7, "s99zzzz", "s00aaaa"]}},
            {"set": 5}, {"set": {"songs": "s00aaaa"}},
            {"idea": {"ym": "2026-12", "ts": "now", "text": "kept, with the time set to 0"}},
            {"idea": {"ym": "../../x", "ts": 1, "text": "a path for a month"}},
            {"idea": {"ym": "2026/12", "ts": 1, "text": "another"}},
            {"idea": {"ym": "2026-12", "ts": 1, "text": ""}}, {"idea": [1, 2]},
            {"settings": {"anim": "spin", "theme": 99, "click": True, "inst": 0, "key": KEY,
                          "uisound": "1"}}]))
        new = t.made[0][0]
        sets = other.sets()
        self.assertEqual([(len(s["name"]), s["songs"]) for s in sets],
                         [(40, [new, new]), (3, [])])
        self.assertEqual([(i["text"], i["ts"]) for i in other.list_ideas()],
                         [("kept, with the time set to 0", 0)])
        self.assertEqual(other._ls(other.root + "/ideas"), ["ideas-2026-12.json"])
        self.assertEqual(t.cfg, {"inst": 0})

    def test_a_card_that_stops_writing_says_so(self):
        other = Store(tp.card())
        data = made(self.st)
        other.save_sets = lambda sets: False
        with self.assertRaises(OSError):
            restored(other, data)


class Parts(unittest.TestCase):
    def setUp(self):
        random.seed(11)
        self.data = bytes(random.randrange(256) for _ in range(5003)) + b"the end of it"

    def test_a_part_is_what_the_description_says(self):
        """Made again here with Python's own base32 and SHA-256 only."""
        for k, total, kk, tt_ in ((3, 9, "AD", "AJ"), (33, 1000, "BB", "7I")):
            data = self.data[k:k + 700]
            body = (base64.b32encode(self.data[-3:]).decode()[:4] + kk + tt_
                    + base64.b32encode(data).decode().rstrip("="))
            check = base64.b32encode(hashlib.sha256(body.encode()).digest()[:3]).decode()[:4]
            self.assertEqual(armor.part(data, armor.ident(self.data), k, total), "SPB1" + body + check)

    def test_the_parts_fit_their_codes_and_use_only_what_a_code_holds(self):
        for v in (12, 19, 32):
            texts = parts_of(self.data, v)
            for k, t in enumerate(texts):
                self.assertLessEqual(len(t), qr.capacity(v))
                self.assertTrue(set(t) <= set(qr.ALNUM))
                self.assertEqual(t[:4], "SPB1")
                self.assertNotIn("1", t[4:])  # so a part cannot hold another one's start
                qr.make(t, v)
                # ordinary base32, as Python's own library reads it
                per = armor.room(qr.capacity(v))
                body = t[12:-4]
                self.assertEqual(base64.b32decode(body + "=" * (-len(body) % 8)),
                                 self.data[k * per:(k + 1) * per])
            self.assertEqual(joined("\n".join(texts)), self.data)

    def test_a_note_copied_by_hand_is_put_together_again(self):
        texts = parts_of(self.data)
        order = texts[:]
        random.shuffle(order)
        self.assertNotEqual(order, texts)
        for name, text in (
                ("any order", "\n".join(order)),
                ("nothing between them", "".join(texts)),
                ("small letters", " ".join(order).lower()),
                ("lines broken as mail breaks them",
                 "\r\n".join("\n".join(t[i:i + 76] for i in range(0, len(t), 76)) for t in order)),
                ("other words around them", "My backup, 28 December\n\n" + "".join(
                    "Code %d:\n%s\nPASTED 12:0%d\n\n" % (i, t, i) for i, t in enumerate(order))),
                ("some of them twice", "\n".join(order + order[:3])),
                ("a line break in the first four letters", "\n".join(order).replace("SPB1", "SP\nB1", 2)),
                ("a text file of two bytes a letter", "\n".join(order).encode("utf-16")),
                ("part of an older backup in the same note",
                 "\n".join(parts_of(b"an older one" * 200)[:2] + order))):
            self.assertEqual(joined(text), self.data, name)

    def test_what_cannot_be_put_together_says_why(self):
        texts = parts_of(self.data)
        self.assertGreater(len(texts), 6)
        for text, why in (
                ("\n".join(texts[:3] + texts[4:]), "Missing: part 4 of %d" % len(texts)),
                ("\n".join(texts[2:]), "Missing: parts 1, 2 of %d" % len(texts)),
                ("\n".join(texts[:-1] + [texts[-1][:-9]]), "Missing: part %d of" % len(texts)),
                ("\n".join(texts[:2] + [texts[2][:500] + "A" + texts[2][501:]] + texts[3:]),
                 "Missing: part 3 of"),
                ("\n".join(texts[6:]), "Missing: parts 1, 2, 3, 4, 5 ... of"),
                ("no parts in here, 1234 SPB", "No backup parts"),
                ("", "No backup parts"),
                ("\n".join(texts + parts_of(b"another whole one" * 100)), "Two backups"),
                # the same file cut for another size of squares does not mix with this cut
                ("\n".join(texts[:3] + parts_of(self.data, 32)[1:]), "Missing")):
            with self.assertRaises(ValueError) as e:
                joined(text)
            self.assertIn(why, str(e.exception))
            self.assertLess(len(str(e.exception)), 38)  # (fits the line it is shown on)

    def test_too_many_parts_are_refused(self):
        with self.assertRaises(ValueError):
            armor.part(b"x", "ABCD", 1024, 1024)
        with self.assertRaises(ValueError):
            armor.part(b"x", "ABCD", 3, 2)
        armor.part(b"x", "ABCD", 1023, 1023)


class InTheApp(tt.Base):
    """Settings > Packs + backup, with stand-ins for the card and the display."""

    def setUp(self):
        super().setUp()
        os.makedirs(self.root + "/picoware/songpad/exports", exist_ok=True)
        os.makedirs(self.root + "/picoware/songpad/ideas", exist_ok=True)
        a = self.a
        self.typed = None
        a.ask = lambda title, initial, cb, n=0: cb(self.typed)
        a.store.save_sets([{"id": "l0001", "name": "Friday", "songs": [self.sid]}])
        a.store.add_idea("a bridge in a minor key", 1700000000, "2026-12")
        a.back()  # (out of the song)
        self.dir = self.root + "/picoware/songpad/exports"

    def tearDown(self):
        p = self.a.pk
        if p and p.get("f"):
            p["f"].close()
        super().tearDown()

    def work(self):
        for _ in range(2000):
            if not self.a.pk or self.a.pk["m"] != "work":
                break
            self.idle(30)

    def back_up(self, row=None):
        a = self.a
        a.packs()
        self.idle()
        self.key(tt.DOWN)
        self.key(tt.ENTER)  # Back up everything
        if row:
            self.pick(row)
        self.work()

    def picture(self):
        """The code that is on the screen, read off its pixels: (squares wide, text of
        the part it has to be, or None when the squares are not that part's)."""
        from spad import scr_qr
        a, d = self.a, self.d
        q = a.qr
        v, px, _ = scr_qr.SIZES[q["i"]]
        n = qr.size(v)
        x0, y0 = (tt.SIDE - n * px) // 2, (tt.SIDE - 12 - n * px) // 2
        light = d.px[0]
        with open(self.root + q["path"], "rb") as f:
            data = f.read()
        per = armor.room(qr.capacity(v))
        text = armor.part(data[(q["k"] - 1) * per:q["k"] * per], armor.ident(data), q["k"], q["n"])
        _, stride, m = qr.make(text, v)
        for y in range(n):
            for x in range(n):
                want = (m[y * stride + (x >> 3)] >> (x & 7)) & 1
                for dx, dy in ((0, 0), (px - 1, px - 1)):  # two corners of the square
                    got = d.px[(y0 + y * px + dy) * tt.SIDE + x0 + x * px + dx] != light
                    if got != bool(want):
                        return n, None
        # the light border a reader needs: four squares on every side
        for i in range(-4 * px, (n + 4) * px):
            for j in range(1, 4 * px + 1):
                for x, y in ((x0 + i, y0 - j), (x0 + i, y0 + n * px - 1 + j), (x0 - j, y0 + i),
                             (x0 + n * px - 1 + j, y0 + i)):
                    if d.px[y * tt.SIDE + x] != light:
                        return n, None
        return n, text

    def test_a_backup_is_written_and_shown_as_codes(self):
        a = self.a
        self.back_up()
        self.assertEqual(os.listdir(self.dir), ["backup.spk"])
        self.assertTrue(a.pop["t"].startswith("Backup: 0."), a.pop["t"])
        with open(self.dir + "/backup.spk", "rb") as f:
            data = f.read()
        self.assertEqual(restored(Store(tp.card()), data).made[0][1], "Wayfaring Stranger")
        self.pick("Show it as QR codes")
        self.assertEqual((a.mode, a.pk, a.qr["k"]), ("qr", None, 0))
        self.assertNotIn("spad.scr_pack", sys.modules)  # (its memory is free for the codes)
        self.assertNotIn("spad.squeeze", sys.modules)
        self.idle()
        self.assertFalse(self.vm.low_power_mode_allowed)  # the screen stays bright
        seen = {}
        for size in range(3):
            texts = []
            total = a.qr["n"]
            for k in range(1, total + 1):
                self.key(tt.ENTER)
                self.idle()
                self.assertEqual(a.qr["k"], k)
                n, text = self.picture()
                self.assertTrue(text, "code %d of %d, %d squares" % (k, total, n))
                texts.append(text)
            seen[n] = texts
            self.assertEqual(joined("\n".join(reversed(texts))), data)
            self.key(tt.LEFT)
            self.idle()
            self.assertEqual(a.qr["k"], max(1, total - 1))
            self.assertTrue(self.picture()[1])
            if total > 1:
                self.key(tt.ENTER)
            self.key(tt.ENTER)  # after the last one: the first page again
            self.assertEqual((a.qr["k"], a.msg), (0, "That was the last code"))
            self.key(B.BUTTON_S)
            self.assertEqual(a.qr["k"], 0)
        self.assertEqual(sorted(seen), [65, 93, 145])
        self.assertGreater(len(seen[65]), len(seen[93]))
        self.key(tt.ENTER)
        self.key(tt.BACK)  # from a code: the first page
        self.assertEqual((a.mode, a.qr["k"]), ("qr", 0))
        self.key(tt.BACK)
        self.assertEqual((a.mode, a.qr), ("blades", None))
        self.key(tt.DOWN)
        self.assertTrue(self.vm.low_power_mode_allowed)

    def restore(self, name, text):
        a = self.a
        with open(self.dir + "/" + name, "wb") as f:
            f.write(text if isinstance(text, bytes) else text.encode())
        a.packs()
        self.idle()
        self.key(tt.ENTER)
        a.sel = [i for i, x in enumerate(a.pk["list"]) if x.startswith(name)][0]
        self.key(tt.ENTER)
        self.work()

    def test_the_text_of_the_codes_restores_everything(self):
        a = self.a
        a.cfg["theme"] = 2
        a.store.save_settings(a.cfg)
        self.back_up()
        self.pick("Done")
        self.assertEqual(a.pk["m"], "home")
        self.key(tt.BACK)
        with open(self.dir + "/backup.spk", "rb") as f:
            texts = parts_of(f.read(), 12)
        self.assertGreater(len(texts), 1)
        a.cfg["theme"] = 0
        random.seed(2)
        random.shuffle(texts)
        self.restore("from my phone.txt", "Backup 28 Dec\n\n" + "\n\n".join(texts))
        self.assertEqual(a.msg, "Restored: 1 songs, 1 sets, 1 ideas")
        songs = a.store.songs()
        self.assertEqual([e["t"] for e in songs], ["Wayfaring Stranger"] * 2)
        self.assertEqual(tp.whole_song(a.store, songs[0]["id"]), tp.whole_song(a.store, songs[1]["id"]))
        self.assertEqual([(s["name"], s["songs"]) for s in a.store.sets()],
                         [("Friday", [self.sid]), ("Friday", [songs[1]["id"]])])
        self.assertEqual(len(a.store.list_ideas()), 2)
        self.assertEqual((a.cfg["theme"], a.store.settings()["theme"]), (2, 2))
        # the backup file itself is opened the same way
        self.key(tt.BACK)
        with open(self.dir + "/backup.spk", "rb") as f:
            self.restore("backup.spk", f.read())
        self.assertEqual(a.msg, "Restored: 1 songs, 1 sets, 1 ideas")
        self.assertEqual(len(a.store.songs()), 3)

    def test_a_note_with_a_part_missing_restores_nothing(self):
        a = self.a
        self.back_up()
        self.pick("Done")
        self.key(tt.BACK)
        with open(self.dir + "/backup.spk", "rb") as f:
            texts = parts_of(f.read(), 12)
        self.restore("notes.txt", "\n".join(texts[:1] + texts[2:]))
        self.assertEqual(a.msg, "Missing: part 2 of %d" % len(texts))
        self.assertEqual((a.pk["m"], len(a.store.songs()), len(a.store.sets())), ("home", 1, 1))
        self.key(tt.BACK)
        self.restore("empty.txt", "nothing of ours in here")
        self.assertEqual(a.msg, "No backup parts in this file")
        self.assertEqual(len(a.store.songs()), 1)

    def test_with_a_song_key_the_backup_is_encrypted_and_asks_for_it(self):
        a = self.a
        a.cfg["key"] = KEY
        self.back_up("Encrypted with the song key")
        self.pick("Show it as QR codes")
        self.assertTrue(a.qr["locked"])
        self.key(tt.BACK)
        with open(self.dir + "/backup.spk", "rb") as f:
            data = f.read()
        self.assertEqual(data[4], 1)
        texts = parts_of(data)
        # on a device that has no key yet: it is asked for, and kept afterwards
        del a.cfg["key"]
        self.typed = seal.show_key(KEY)
        self.restore("notes.txt", "\n".join(texts))
        self.assertEqual(a.pop["t"], "This pack needs its song key")
        self.pick("Type the pack's key")
        self.work()
        self.assertEqual(a.msg, "Restored: 1 songs, 1 sets, 1 ideas")
        self.assertEqual(a.cfg.get("key"), KEY)
        self.assertEqual(len(a.store.songs()), 2)
        # with another key on the device
        self.key(tt.BACK)
        a.cfg["key"] = seal.new_key()
        self.restore("notes.txt", "\n".join(texts))
        self.assertEqual(a.pop["t"], "Not made with your song key")
        self.pick("Leave it")
        self.assertEqual(len(a.store.songs()), 2)
        # not encrypted, when that is what was asked for
        self.key(tt.BACK)
        self.back_up("Not encrypted")
        self.pick("Done")
        with open(self.dir + "/backup.spk", "rb") as f:
            self.assertEqual(f.read()[4], 0)

    def test_back_stops_a_backup_and_leaves_no_half_file(self):
        a = self.a
        for i in range(30):
            s = a.store.new_song("Song %d" % i)
            sec = a.store.new_section(s, "verse")
            sec["lines"] = [{"t": "line %d of song %d, long enough to take a while" % (k, i), "c": []}
                            for k in range(30)]
            a.store.save_section(s["id"], sec)
            a.store.save_song(s)
        a.packs()
        self.idle()
        self.key(tt.DOWN)
        self.key(tt.ENTER)
        self.idle(30, 2)
        self.assertEqual(a.pk["m"], "work")
        self.assertFalse(self.vm.low_power_mode_allowed)  # (a long backup is not slowed down)
        self.key(tt.BACK)
        self.assertEqual((a.pk["m"], a.msg, os.listdir(self.dir)), ("home", "Stopped", []))


class Tool(unittest.TestCase):
    """tools/songpack.py does the same with Python's own libraries."""

    def setUp(self):
        self.st = Store(tp.card())
        everything(self.st)
        self.sp = tp.songpack

    def test_both_cut_a_file_alike_and_read_each_other(self):
        data = made(self.st, KEY)
        for name, v in (("large", 12), ("middle", 19), ("small", 32)):
            texts = self.sp.cut_parts(data, self.sp.SIZES[name])
            self.assertEqual(texts, parts_of(data, v))
            random.seed(v)
            random.shuffle(texts)
            note = "Backup\n\n" + "\n\n".join(t.lower() for t in texts) + "\nthat was all"
            self.assertEqual(self.sp.join_parts(note), data)
            self.assertEqual(self.sp.join_parts(note.encode("utf-16")), data)
            self.assertEqual(joined(note), data)
            if len(texts) > 1:
                with self.assertRaises(self.sp.Bad) as e:
                    self.sp.join_parts("\n".join(texts[1:]))
                self.assertIn("Missing: part", str(e.exception))
        for text, why in (("nothing here", "No backup parts"),
                          ("\n".join(self.sp.cut_parts(data) + self.sp.cut_parts(made(self.st))), "Two backups")):
            with self.assertRaises(self.sp.Bad) as e:
                self.sp.join_parts(text)
            self.assertIn(why, str(e.exception))

    def test_a_backup_as_text(self):
        text = self.sp.show(self.sp.read_pack(made(self.st)))
        self.assertIn("\nSets\n====\nFriday: Wayfaring Stranger, Amazing Grace, Wayfaring Stranger\n"
                      "Empty: (empty)\n", text)
        self.assertIn("\nIdeas\n=====\n2026-11  a bridge in a minor key\n", text)
        self.assertIn("\nSettings\n========\nanim quick, click 0", text)
        self.assertNotIn(KEY, text)
        self.assertIn("Greensleeves\n============\n", text)
        # nonsense is shown as far as it goes, never an error
        self.sp.show([{"set": {"songs": [3, None, "x"]}}, {"set": 4}, {"idea": {"ym": 5}}, {"idea": []},
                      {"settings": {"a": [1]}}, {"settings": 7}])

    def test_from_the_command_line(self):
        d = tempfile.mkdtemp()
        try:
            spk, note, back = (os.path.join(d, n) for n in ("backup.spk", "note.txt", "again.spk"))
            with open(spk, "wb") as f:
                f.write(made(self.st, KEY))
            out = io.StringIO()
            self.assertEqual(self.sp.main(["parts", spk, "--size", "large"], out), 0)
            texts = out.getvalue().split()
            self.assertGreater(len(texts), 3)
            self.assertTrue(all(len(t) <= 535 for t in texts))
            with open(note, "w") as f:
                f.write("From my phone:\n" + "\n\n".join(reversed(texts)))
            out = io.StringIO()
            self.assertEqual(self.sp.main(["join", note, back], out), 0)
            with open(spk, "rb") as f, open(back, "rb") as g:
                self.assertEqual(f.read(), g.read())
            # the note itself can be shown
            out = io.StringIO()
            self.assertEqual(self.sp.main(["show", note, "--key", seal.show_key(KEY)], out), 0)
            self.assertIn("Friday: Wayfaring Stranger", out.getvalue())
            err, sys.stderr = sys.stderr, io.StringIO()
            try:
                with open(note, "w") as f:
                    f.write("\n".join(texts[:-1]))
                self.assertEqual(self.sp.main(["join", note, back], io.StringIO()), 1)
                self.assertEqual(self.sp.main(["join", spk, back], io.StringIO()), 0)  # (a pack is whole)
                self.assertEqual(self.sp.main(["parts", note], io.StringIO()), 1)
                said = sys.stderr.getvalue()
            finally:
                sys.stderr = err
            self.assertIn("Missing: part %d of %d" % (len(texts), len(texts)), said)
        finally:
            shutil.rmtree(d)


if __name__ == "__main__":
    unittest.main()
