"""The encryption in the app itself (scr_vault.py): Settings > Encrypt the card, the
passphrase when SongPad opens, the six-digit code after it, turning it off again, and
the power going while a card is changed over."""
import json, os, sys, unittest
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "apps"), HERE]
import test_prompt as tp
import test_track as tt
import test_lock as tl
from spad import vault

B = tt.B
PHRASE = "four words of mine"


def json_files(root):
    out = {}
    for dp, dn, fn in os.walk(root + "/picoware/songpad"):
        for f in fn:
            if f.endswith(".json"):
                with open(os.path.join(dp, f), "rb") as fh:
                    out[os.path.join(dp, f)[len(root):]] = fh.read()
    return out


class Gate(tt.Base):
    digits, screen, lock_on = tl.InTheApp.digits, tl.InTheApp.screen, tl.InTheApp.turn_on

    def setUp(self):
        self.high, vault.HIGH = vault.HIGH, vault.LOW  # (the fewest rounds: the tests wait for them)
        super().setUp()
        vm = self.vm
        vm.time, vm.wifi, vm.gmt_offset, vm.exits = tl.Clock(), tl.WiFi(), 0, 0
        vm.back = lambda: setattr(vm, "exits", vm.exits + 1)
        tl.Clock.reads0 = tl.NOW - 1
        a = self.a
        a.cfg["theme"] = 2
        a.cfg["key"] = "ABCDEFGHIJKLMNOPQRSTUVWXY"
        a.store.save_settings(a.cfg)
        a.store.add_idea("an idea that must stay mine", 1798000000, "2026-12")
        a.flush(True)
        self.assertTrue(a.store.revisions(self.sid))
        self.a = self.pad()
        self.said = []
        draw_text = self.d.text

        def text(pos, words, color, size=1):
            self.said.append(words)
            draw_text(pos, words, color, size)
        self.d.text = text
        self.plain = json_files(self.root)

    def tearDown(self):
        vault.HIGH = self.high
        sys.modules.pop("spad.scr_vault", None)
        if hasattr(sys.modules["spad"], "scr_vault"):
            delattr(sys.modules["spad"], "scr_vault")
        super().tearDown()

    def pad(self):
        a = tl.Pad(self.vm)
        self.typed, self.asked = None, []

        def ask(title, initial, cb, n=0, prev=None):
            self.asked.append((title, prev))
            typed = self.typed.pop(0) if isinstance(self.typed, list) else self.typed
            if typed is not None:
                cb(typed)
        a.ask = ask
        return a

    def wait(self, m=None):
        a = self.a
        for _ in range(3000):
            if not a.vt or a.vt["m"] not in ("wait", "work"):
                break
            self.idle(30)
        if m:
            self.assertEqual(a.vt and a.vt["m"], m)

    def turn_on(self, phrase=PHRASE):
        a = self.a
        a.setup_change("vault")
        self.assertEqual((a.mode, a.vt["m"]), ("vault", "intro"))
        self.typed = [phrase, phrase]
        self.key(tt.ENTER)
        self.wait("done")

    def open_with(self, phrase=PHRASE):
        self.typed = phrase
        self.key(tt.ENTER)
        self.wait()

    def test_turning_it_on_from_settings(self):
        a = self.a
        self.assertIn("Encrypt the card\nOff >", a.setup_rows())
        a.setup_change("vault")
        shown = self.screen()
        self.assertIn("AES-256", shown)
        self.assertIn("only a backup brings", shown)
        # too short, and two that differ: nothing happens
        self.typed = ["short"]
        self.key(tt.ENTER)
        self.assertIn("8 characters", self.screen())
        self.typed = [PHRASE, PHRASE + "x"]
        self.key(tt.ENTER)
        self.assertIn("not the same", self.screen())
        self.assertEqual([prev for title, prev in self.asked], [False, False, False])  # all hidden
        self.assertEqual((a.vt["m"], a.store.box, json_files(self.root)), ("intro", None, self.plain))
        self.typed = [PHRASE, PHRASE]
        self.key(tt.ENTER)
        self.assertEqual(a.vt["m"], "wait")
        self.wait("done")
        shown = self.screen()
        self.assertIn("%d files were encrypted" % (len(self.plain) - 1), shown)
        self.assertIn("asks for the passphrase", shown)
        self.key(tt.ENTER)
        self.assertEqual((a.mode, a.vt, a.msg), ("blades", None, "The card is encrypted"))
        self.assertIn("Encrypt the card\nOn >", a.setup_rows())
        now = json_files(self.root)
        self.assertEqual(set(now), set(self.plain))
        for p, data in now.items():
            self.assertEqual(data[:4], b"SPV1", p)
            for word in (b"Wayfaring", b"stranger", b"idea", b"ABCDEFGH", b"vault", PHRASE.encode()):
                self.assertNotIn(word, data, p)
        self.assertNotIn("vault", a.cfg)
        # songs open as before, and what is saved now is sealed too
        a.open_song(self.sid)
        sec = a.secs[a.song["order"][0]]
        sec["lines"].append({"t": "written behind the passphrase", "c": []})
        a.store.save_section(self.sid, sec)
        self.assertEqual(json_files(self.root).keys(), now.keys())
        self.assertFalse([p for p, d in json_files(self.root).items() if b"behind" in d])
        self.assertFalse(a.store.bad)

    def test_the_passphrase_when_songpad_opens(self):
        self.turn_on()
        self.key(tt.ENTER)
        a = self.a = self.pad()
        self.assertEqual((a.mode, a.vt["m"], a.vt["gate"], a.anim), ("vault", "gate", True, None))
        shown = self.screen()
        self.assertIn("The card is encrypted", shown)
        self.assertNotIn("Wayfaring", shown)
        self.assertEqual(a.cfg["theme"], 0)  # (nothing of the settings is known yet)
        for b in (tt.LEFT, tt.RIGHT, tt.DOWN, B.BUTTON_K, B.BUTTON_N, B.BUTTON_O, B.BUTTON_C,
                  B.BUTTON_SPACE, B.BUTTON_ESCAPE, B.BUTTON_HOME):
            self.key(b)
            self.idle()
            self.assertEqual((a.mode, a.pop, a.song, a.vt["m"]), ("vault", None, None, "gate"))
        self.key(tt.BACK)
        self.assertEqual((self.vm.exits, a.mode), (1, "vault"))
        for wrong in ("", "four words of mine ", "Four words of mine", "four words of min"):
            self.open_with(wrong)
            self.assertEqual((a.mode, a.vt["m"], a.store.box), ("vault", "gate", None))
            self.assertIn("not the passphrase", self.screen())
        self.typed = None  # (Back out of the prompt)
        self.key(tt.ENTER)
        self.assertEqual(a.vt["m"], "gate")
        self.assertTrue(all(prev is False for title, prev in self.asked))
        self.open_with()
        self.assertEqual((a.mode, a.vt, a.stack, a.lk), ("blades", None, [], False))
        self.assertEqual((a.cfg["theme"], a.cfg["key"]), (2, "ABCDEFGHIJKLMNOPQRSTUVWXY"))
        self.idle(100, 30)
        self.assertIn("Wayfaring", self.screen())
        a.open_song(self.sid)
        self.assertEqual([x["t"] for x in a.secs[a.song["order"][0]]["lines"]], self.LINES)
        self.assertEqual(a.store.list_ideas()[0]["text"], "an idea that must stay mine")
        self.assertTrue(a.store.revisions(self.sid))

    def test_a_slip_at_the_gate_never_leads_into_the_app(self):
        self.turn_on()
        self.key(tt.ENTER)
        a = self.a = self.pad()
        a.lost(MemoryError())  # a screen that could not be drawn
        self.assertEqual((self.vm.exits, a.mode), (1, "vault"))
        # and whatever runs without the keys writes nothing over the sealed files
        before = json_files(self.root)
        self.assertIsNone(a.store.new_song("Plain over sealed"))
        a.cfg["theme"] = 1
        self.assertFalse(a.store.save_settings(a.cfg))
        self.assertEqual(json_files(self.root), before)

    def test_then_the_six_digit_code(self):
        key, bc = self.lock_on()
        self.turn_on()
        self.key(tt.ENTER)
        tt.World.ms += 60000
        a = self.a = self.pad()
        self.assertEqual((a.mode, a.vt["gate"]), ("vault", True))
        self.open_with()
        self.assertEqual((a.mode, a.vt, a.lk["gate"], a.lk["m"]), ("lock", None, True, "code"))
        self.assertNotIn("Wayfaring", self.screen())
        a.lost(MemoryError())
        self.assertEqual(self.vm.exits, 1)
        self.digits(tl.phone(key, tl.true_now()))
        self.assertEqual((a.mode, a.lk), ("blades", None))
        self.idle(100, 30)
        self.assertIn("Wayfaring", self.screen())
        self.assertEqual(json_files(self.root)["/picoware/songpad/settings.json"][:4], b"SPV1")

    def test_turning_it_off_takes_the_passphrase(self):
        self.turn_on()
        self.key(tt.ENTER)
        a = self.a
        a.setup_change("vault")
        self.assertEqual(a.vt["m"], "on")
        self.assertIn("WAV files", self.screen())
        self.typed = "not it at all"
        self.key(B.BUTTON_O)
        self.wait("on")
        self.assertIn("not the passphrase", self.screen())
        self.assertTrue(all(d[:4] == b"SPV1" for d in json_files(self.root).values()))
        self.typed = PHRASE
        self.key(B.BUTTON_O)
        self.wait("done")
        self.assertIn("%d files are plain again" % (len(self.plain) - 1), self.screen())
        self.key(tt.ENTER)
        self.assertEqual((a.mode, a.msg, a.store.box, a.store.need, a.store.plain),
                         ("blades", "The encryption is off", None, False, False))
        self.assertIn("Encrypt the card\nOff >", a.setup_rows())
        self.assertEqual(json_files(self.root), self.plain)  # byte for byte what it was
        a = self.a = self.pad()
        self.assertEqual((a.mode, a.vt), ("blades", None))

    def test_a_check_of_all_files(self):
        self.turn_on()
        self.key(tt.ENTER)
        a = self.a
        victim = sorted(p for p in self.plain if "/sections/" in p)[0]
        with open(self.root + victim, "r+b") as f:
            f.seek(300)
            f.write(b"@@@@")
        a.setup_change("vault")
        self.key(B.BUTTON_C)
        self.wait("done")
        shown = self.screen()
        self.assertIn("%d files open" % (len(self.plain) - 2), shown)
        self.assertIn("1 files could not be read", shown)
        self.key(tt.ENTER)
        self.assertEqual((a.mode, a.msg), ("blades", ""))

    def slowly(self, more=8):
        """The Encrypt screen is open: from now on one step a tick, up to the first
        files of the change-over."""
        a = self.a
        a.scr().SLICE = 0
        self.key(self.go_key)
        for _ in range(3000):
            if a.vt["m"] != "wait":
                break
            self.idle(30)
        self.assertEqual(a.vt["m"], "work")
        self.idle(30, more)
        self.assertEqual(a.vt["m"], "work")

    def test_the_power_goes_while_it_is_turned_on(self):
        a = self.a
        a.setup_change("vault")
        self.typed, self.go_key = [PHRASE, PHRASE], tt.ENTER
        self.slowly()
        self.assertIn("Leave the PicoCalc switched on", self.screen())
        self.key(tt.BACK)  # (no key stops it)
        self.assertEqual((a.mode, a.vt["m"]), ("vault", "work"))
        kinds = {d[:4] == b"SPV1" for d in json_files(self.root).values()}
        self.assertEqual(kinds, {True, False})  # some sealed, some not yet
        mark = json.loads(json_files(self.root)["/picoware/songpad/settings.json"])["vault"]
        self.assertEqual(mark["st"], "on")
        # the power goes. SongPad opens again:
        a = self.a = self.pad()
        self.assertEqual((a.mode, a.vt["m"], a.vt["st"]), ("vault", "gate", ">on"))
        self.assertIn("was being changed over", self.screen())
        self.open_with("somebody else")
        self.assertEqual(a.vt["m"], "gate")
        self.typed, self.go_key = PHRASE, tt.ENTER
        self.slowly(2)
        self.wait("done")
        self.assertTrue(all(d[:4] == b"SPV1" for d in json_files(self.root).values()))
        self.key(tt.ENTER)
        self.assertEqual((a.mode, a.vt, a.cfg["theme"]), ("blades", None, 2))
        self.assertNotIn("vault", a.cfg)
        a.open_song(self.sid)
        self.assertEqual([x["t"] for x in a.secs[a.song["order"][0]]["lines"]], self.LINES)

    def test_the_power_goes_while_it_is_turned_off(self):
        self.turn_on()
        self.key(tt.ENTER)
        a = self.a
        a.setup_change("vault")
        self.typed, self.go_key = PHRASE, B.BUTTON_O
        self.slowly()
        kinds = {d[:4] == b"SPV1" for d in json_files(self.root).values()}
        self.assertEqual(kinds, {True, False})
        a = self.a = self.pad()
        self.assertEqual((a.mode, a.vt["m"], a.vt["st"]), ("vault", "gate", ">off"))
        self.open_with()
        self.wait("done")
        self.assertIn("plain again", self.screen())
        self.key(tt.ENTER)
        self.assertEqual((a.mode, a.vt, a.store.box, a.store.need), ("blades", None, None, False))
        self.assertEqual(json_files(self.root), self.plain)
        a = self.a = self.pad()
        self.assertEqual(a.mode, "blades")

    def test_a_card_that_stops_writing_half_way(self):
        a = self.a
        a.setup_change("vault")
        self.typed, self.go_key = [PHRASE, PHRASE], tt.ENTER
        self.slowly()
        write = self.card.write
        self.card.write = lambda *x, **k: False
        self.idle(30, 40)
        self.assertEqual(a.vt["m"], "stuck")
        self.assertIn("Nothing is lost", self.screen())
        self.card.write = write
        self.key(tt.ENTER)
        self.assertEqual(a.mode, "blades")
        a.msg = ""
        a.store.bad = False
        # SongPad still works on the half-changed card, and Settings offers to go on
        a.open_song(self.sid)
        self.assertEqual([x["t"] for x in a.secs[a.song["order"][0]]["lines"]], self.LINES)
        a.close_song()
        a.setup_change("vault")
        self.assertEqual(a.vt["m"], "rest")
        self.key(tt.ENTER)
        self.wait("done")
        self.key(tt.ENTER)
        self.assertTrue(all(d[:4] == b"SPV1" for d in json_files(self.root).values()))
        self.assertNotIn("vault", a.cfg)

    def test_lost_settings_do_not_open_the_card(self):
        self.turn_on()
        self.key(tt.ENTER)
        with open(self.root + "/picoware/songpad/settings.json", "wb") as f:
            f.write(b"SPV1 torn")
        a = self.a = self.pad()
        self.assertEqual((a.mode, a.vt["m"]), ("vault", "gate"))  # (the song list tells the key)
        self.open_with()
        self.assertEqual((a.mode, a.msg), ("blades", "Settings unreadable: defaults used"))
        self.idle(100, 30)
        self.assertIn("Wayfaring", self.screen())

    def test_a_damaged_start_of_the_settings_does_not_lock_the_card(self):
        """Every file begins with the same 68 bytes that lead to the card's key. When
        those of the settings are damaged, the song list's are taken."""
        self.turn_on()
        self.key(tt.ENTER)
        p = self.root + "/picoware/songpad/settings.json"
        good = json_files(self.root)["/picoware/songpad/index.json"]
        for at, new in ((4 + 30, None), (4 + 2, None), (4 + 24, None)):  # wrapped key, salt, rounds
            with open(p, "rb") as f:
                raw = bytearray(f.read())
            raw[at] = ord("B") if raw[at] != ord("B") else ord("C")
            with open(p, "wb") as f:
                f.write(raw)
            a = self.a = self.pad()
            self.assertEqual((a.mode, a.vt["m"], len(a.vt["more"])), ("vault", "gate", 1))
            self.open_with("not the passphrase")
            self.assertEqual((a.vt["m"], a.store.box, len(a.vt["more"])), ("gate", None, 1))
            self.open_with()
            self.assertEqual((a.mode, a.msg), ("blades", "Settings unreadable: defaults used"), at)
            self.assertEqual(a.store.box.head, vault.head_of(good))
            self.idle(100, 30)
            self.assertIn("Wayfaring", self.screen())
        # with the song list damaged as well, a song's own file still tells the key
        with open(self.root + "/picoware/songpad/index.json", "r+b") as f:
            f.seek(40)
            f.write(b"@@")
        a = self.a = self.pad()
        self.open_with()
        self.assertEqual(a.mode, "blades")
        self.idle(100, 30)
        self.assertIn("Wayfaring", self.screen())  # (the list was made again from the folders)

    def test_a_backup_made_on_an_encrypted_card_says_nothing_of_it(self):
        from spad import pack
        a = self.a
        a.setup_change("vault")
        self.typed, self.go_key = [PHRASE, PHRASE], tt.ENTER
        self.slowly()  # (half way: the settings carry the mark)
        self.assertIn("vault", a.cfg)
        out = bytearray()
        w = pack.Writer(lambda b: out.extend(b) or True)
        for _ in pack.give(a.store, [e["id"] for e in a.store.index()], w, "backup"):
            pass
        import zlib
        lines = zlib.decompressobj().decompress(bytes(out[21:]))
        self.assertIn(b"Wayfaring", lines)
        self.assertIn(b'"settings"', lines)
        self.assertNotIn(b"vault", lines)

    def test_a_plain_pack_or_backup_from_an_encrypted_card_says_so(self):
        from spad import seal
        a = self.a
        os.makedirs(self.root + "/picoware/songpad/exports", exist_ok=True)
        a.cfg["key"] = seal.new_key()
        a.store.save_settings(a.cfg)
        self.turn_on()
        self.key(tt.ENTER)

        def written():
            for _ in range(400):
                if a.mode != "pack" or a.pk["m"] != "work":
                    break
                self.idle(30)
            if a.pk and a.pk.get("f"):
                a.pk["f"].close()
        a.packs()
        self.idle()
        a.sel = 1
        self.key(tt.ENTER)  # Back up everything
        self.assertEqual([t for t, _ in a.pop["i"]], ["Encrypted with the song key", "Not encrypted"])
        a.pop["s"] = 1
        self.key(tt.ENTER)
        written()
        self.assertTrue(a.pop["t"].startswith("Backup: "), a.pop)
        self.assertEqual(a.msg, "This backup is not encrypted")
        a.pop["s"] = 1
        self.key(tt.ENTER)
        with open(self.root + "/picoware/songpad/exports/backup.spk", "rb") as f:
            self.assertEqual(f.read(5), b"SPK1\x00")  # (a plain pack, as was said)
        # with the song key, nothing of the kind is said
        a.sel = 1
        self.key(tt.ENTER)
        a.pop["s"] = 0
        self.key(tt.ENTER)
        written()
        self.assertEqual(a.msg, "")
        a.pop["s"] = 1
        self.key(tt.ENTER)
        # a song pack without a key
        self.key(tt.BACK)
        del a.cfg["key"]
        a.open_song(self.sid)
        a.info_enter("export")
        rows = [t for t, _ in a.pop["i"]]
        a.pop["s"] = [k for k, t in enumerate(rows) if t.startswith("Song pack")][0]
        self.key(tt.ENTER)
        a.pop["s"] = 1  # Write it unencrypted
        self.key(tt.ENTER)
        written()
        self.assertEqual(a.msg, "Not encrypted: Wayfaring_Stranger.spk")
        self.assertLess(len(a.msg), 38)

    def test_the_passphrase_is_not_shown_while_it_is_typed(self):
        a = self.a
        a.vm.keyboard = kb = tp.TextScreen(a.vm)
        kb.response, kb.text_cursor_position = "my secret words", 15
        kb._auto_complete_suggestions = lambda: ["wordsworth"]
        a.ask_title, a.ask_max, a.ask_prev = "Passphrase", 64, False
        self.said[:] = []
        tp.REAL_PROMPT(a)
        shown = " ".join(self.said)
        self.assertIn("*" * 14 + "s", shown)
        self.assertNotIn("secret", shown)
        self.assertNotIn("wordsworth", shown)
        self.assertNotIn("syllable", shown)
        a.ask_prev = None
        self.said[:] = []
        tp.REAL_PROMPT(a)
        self.assertIn("my secret words", " ".join(self.said))


if __name__ == "__main__":
    unittest.main()
