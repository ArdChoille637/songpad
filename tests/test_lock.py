"""The lock: six-digit codes of an authenticator app (lock.py), the question at the
start and Settings > Lock (scr_lock.py). The codes a phone would show are made here
with Python's own hmac and hashlib, from the key SongPad hands the app."""
import base64, calendar, hashlib, hmac, json, os, struct, sys, unittest
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "apps"), HERE]
import test_prompt  # noqa: F401  (sets up stand-ins for the picoware modules)
import test_track as tt
import test_pack as tp
from spad import lock, pack, qr, seal, ui
from spad.store import Store

B = tt.B
NOW = calendar.timegm((2026, 12, 28, 5, 55, 20))  # what time it really is, UTC


def phone(key, at):
    """The code an authenticator app shows at this time (RFC 6238, as every app does it)."""
    h = hmac.new(base64.b32decode(key), struct.pack(">Q", int(at) // 30), hashlib.sha1).digest()
    o = h[19] & 15
    return "%06d" % ((struct.unpack(">I", h[o:o + 4])[0] & 0x7FFFFFFF) % 1000000)


class Rules(unittest.TestCase):
    def setUp(self):
        self.lk, self.bc = lock.new()

    def test_a_new_lock(self):
        lk, other = self.lk, lock.new()[0]
        self.assertEqual(len(base64.b32decode(lk["k"])), 20)  # 160 bits, as RFC 4226 asks
        self.assertNotEqual(lk["k"], other["k"])
        self.assertEqual((lk["t"], lk["n"], len(self.bc)), (0, 0, 10))
        self.assertEqual(lock.link(lk), "otpauth://totp/SongPad:PicoCalc?secret=%s&issuer=SongPad" % lk["k"])
        self.assertNotIn(self.bc, json.dumps(lk))  # (only a check sum of it is kept)
        qr.make(lock.link(lk), 5, True)

    def test_the_code_of_now_and_of_a_minute_either_way(self):
        lk = self.lk
        for off, ok in ((0, 1), (29, 1), (-31, 1), (60, 1), (-60, 1), (-89, 0), (95, 0), (3600, 0),
                        (-86400, 0)):
            self.assertEqual(bool(lock.match(lk, phone(lk["k"], NOW + off), NOW)), bool(ok), off)
        self.assertEqual(lock.match(lk, phone(lk["k"], NOW), NOW), NOW // 30)
        for bad in ("", "12345", "1234567", "abcdef"):
            self.assertEqual(lock.match(lk, bad, NOW), 0)

    def test_no_code_opens_twice(self):
        lk = self.lk
        code = phone(lk["k"], NOW)
        lk["t"] = lock.match(lk, code, NOW)
        self.assertEqual(lock.match(lk, code, NOW), 0)
        self.assertEqual(lock.match(lk, code, NOW + 30), 0)
        self.assertEqual(lock.match(lk, phone(lk["k"], NOW - 30), NOW), 0)  # nor an older one
        self.assertTrue(lock.match(lk, phone(lk["k"], NOW + 30), NOW + 30))

    def test_a_clock_that_is_set_to_local_time(self):
        lk = self.lk
        code = phone(lk["k"], NOW)
        for hours in (-5, 0, 1, 14, -12):
            reads = NOW + hours * 3600  # Picoware keeps local time: UTC + its GMT offset
            self.assertTrue(lock.match(lk, code, reads, hours * 3600), hours)
            if hours:
                self.assertFalse(lock.match(lk, code, reads, 0), hours)

    def test_a_clock_typed_by_hand_in_any_time_zone(self):
        lk = self.lk
        code = phone(lk["k"], NOW)
        for quarters in (-48, -38, -20, 0, 4, 22, 23, 51, 56):  # -9:30, +5:30, +5:45, +12:45 ...
            reads = NOW + quarters * 900 + 25  # typed to the minute: half a minute off
            self.assertEqual(lock.match(lk, code, reads, 0, True), NOW // 30, quarters)
        for off in (57 * 900, -49 * 900, 420, -3 * 900 + 300):  # no zone, or minutes off
            self.assertEqual(lock.match(lk, code, NOW + off, 0, True), 0, off)

    def test_the_backup_code(self):
        lk, bc = self.lk, self.bc
        for typed in (bc, bc.lower(), bc[:5] + "-" + bc[5:], " %s %s\n" % (bc[:5], bc[5:]),
                      bc.replace("O", "0").replace("I", "1").replace("B", "8")):
            self.assertTrue(lock.backup_ok(lk, typed), typed)
        other = lock.new()[1]
        for typed in (other, bc[:9], bc + "A", "", None, 5):
            self.assertFalse(lock.backup_ok(lk, typed), typed)
        self.assertFalse(lock.backup_ok({"k": lk["k"]}, bc))

    def test_the_wait_after_wrong_codes(self):
        self.assertEqual([lock.wait(n) for n in range(12)], [0, 0, 0, 0, 0, 30, 0, 0, 0, 0, 60, 0])
        self.assertEqual([lock.wait(n) for n in (15, 20, 25, 30, 35, 5000)], [120, 240, 480, 960, 960, 960])

    def test_a_date_and_time_someone_typed(self):
        self.assertEqual(lock.when("2026-12-28 14:05"), (2026, 12, 28, 14, 5))
        self.assertEqual(lock.when("202612281405"), (2026, 12, 28, 14, 5))
        self.assertEqual(lock.when("28.12.2026 14:05"), None)  # (day first reads as year 2812)
        for bad in ("", "14:05", "2026-13-01 10:00", "2026-12-32 10:00", "2026-12-28 24:00",
                    "2026-12-28 10:60", "2021-01-01 00:00", "2026-12-28 14:05:30", None):
            self.assertIsNone(lock.when(bad), bad)


class Clock:
    """Picoware's clock (vm.time) and the wall it hangs on."""
    reads0 = 0   # what the device's clock read when the test world began

    def __init__(self):
        self.is_set, self.asked = False, None

    def set(self, y, mo, d, h, mi, s):
        Clock.reads0 = calendar.timegm((y, mo, d, h, mi, s)) - tt.World.ms / 1000
        self.is_set = True

    def fetch(self, offset=0):
        self.asked = offset  # (the answer comes later, from the test)
        return True


class WiFi:
    on = False

    def is_connected(self):
        return self.on


class Pad(tt.Pad):
    def wall(self):
        return int(Clock.reads0 + tt.World.ms / 1000)


def true_now():
    return NOW + (tt.World.ms - 1000) / 1000


class InTheApp(tt.Base):
    def setUp(self):
        super().setUp()
        vm = self.vm
        vm.time, vm.wifi, vm.gmt_offset, vm.exits = Clock(), WiFi(), 0, 0
        vm.back = lambda: setattr(vm, "exits", vm.exits + 1)
        Clock.reads0 = NOW - 1  # (the world begins at 1000 ms) a clock that is right, in UTC
        self.a.flush(True)
        self.a = self.pad()
        self.said = []
        draw_text = self.d.text

        def text(pos, words, color, size=1):
            self.said.append(words)
            draw_text(pos, words, color, size)
        self.d.text = text

    def pad(self):
        a = Pad(self.vm)
        self.typed = None
        a.ask = lambda title, initial, cb, n=0: cb(self.typed)
        return a

    def digits(self, code):
        for c in code:
            self.key([b for b, v in ui.DIGITS.items() if v == int(c)][0])

    def on_card(self):
        return Store(self.card).settings().get("lock")

    def screen(self):
        self.said[:] = []
        self.a.dirty = True
        self.a.draw()
        return " ".join(self.said)

    def turn_on(self):
        """Settings > Lock, all the way. Returns (the key the app was given, the backup code)."""
        a = self.a
        a.setup_change("lock")
        self.assertEqual((a.mode, a.lk["m"]), ("lock", "intro"))
        self.key(tt.ENTER)
        key = a.lk["lock"]["k"]
        self.key(tt.ENTER)
        self.digits(phone(key, true_now()))
        self.assertEqual(a.lk["m"], "backup")
        bc = a.lk["bc"]
        self.key(tt.ENTER)
        return key, bc

    def test_turning_it_on_from_settings(self):
        a = self.a
        self.assertIn("Lock\nOff >", a.setup_rows())
        a.setup_change("lock")
        self.assertIn("picks this device up", self.screen())
        self.key(tt.ENTER)
        key = a.lk["lock"]["k"]
        # the key as a QR code an app can scan: dark on light, with room around it
        self.screen()
        code = qr.make("otpauth://totp/SongPad:PicoCalc?secret=%s&issuer=SongPad" % key, 5, True)
        n, stride, m = code
        x0, y0, px, light = (tt.SIDE - n * 5) // 2, 44, 5, self.d.px[0]
        for y in range(-4, n + 4):
            for x in range(-4, n + 4):
                want = 0 <= x < n and 0 <= y < n and (m[y * stride + (x >> 3)] >> (x & 7)) & 1
                for dx, dy in ((0, 0), (px - 1, px - 1)):
                    got = self.d.px[(y0 + y * px + dy) * tt.SIDE + x0 + x * px + dx] != light
                    self.assertEqual(got, bool(want), (x, y))
        # ... and as text, for typing it into the app
        self.key(B.BUTTON_K)
        shown = self.screen()
        self.assertIn(key[:4] + " " + key[4:8], shown)
        self.assertEqual("".join(c for c in shown if c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567 ").count(
            key[16:20] + " " + key[20:24]), 1)
        self.key(B.BUTTON_K)
        self.assertEqual(a.lk["m"], "show")
        self.key(tt.ENTER)
        # nothing is locked until a code proves that the key arrived
        self.assertIsNone(self.on_card())
        wrong = "%06d" % ((int(phone(key, true_now())) + 1) % 1000000)
        for _ in range(7):
            self.digits(wrong)
        self.assertEqual((a.lk["m"], a.lk["t0"], self.on_card()), ("code", None, None))
        self.assertIn("Wrong code", self.screen())
        self.digits(phone(key, true_now())[:3])
        self.key(B.BUTTON_BACKSPACE)
        self.assertEqual(a.lk["d"], phone(key, true_now())[:2])
        self.digits(phone(key, true_now())[2:])
        self.assertEqual(a.lk["m"], "backup")
        kept = self.on_card()
        self.assertEqual((kept["k"], kept["n"], kept["t"]), (key, 0, int(true_now()) // 30))
        bc = a.lk["bc"]
        self.assertIn(bc[:5] + "-" + bc[5:], self.screen())
        self.assertNotIn(bc, json.dumps(kept))
        self.key(tt.ENTER)
        self.assertEqual((a.mode, a.lk, a.msg), ("blades", None, "The lock is on"))
        self.assertIn("Lock\nOn >", a.setup_rows())

    def test_backing_out_of_the_set_up_leaves_the_lock_off(self):
        a = self.a
        for keys in ((tt.BACK,), (tt.ENTER, tt.BACK), (tt.ENTER, B.BUTTON_K, tt.BACK),
                     (tt.ENTER, tt.ENTER, tt.BACK, tt.BACK)):
            a.setup_change("lock")
            for b in keys:
                self.key(b)
            self.assertEqual((a.mode, a.lk, self.on_card(), a.cfg.get("lock")), ("blades", None, None, None))

    def test_locked_at_the_start_until_the_code_is_right(self):
        key, _ = self.turn_on()
        tt.World.ms += 60000
        a = self.a = self.pad()
        self.assertEqual((a.mode, a.lk["gate"], a.anim), ("lock", True, None))
        shown = self.screen()
        self.assertIn("SongPad is locked", shown)
        self.assertNotIn("Wayfaring", shown)
        self.assertNotIn(key[:4], shown)
        # no key leads anywhere else
        for b in (tt.ENTER, tt.LEFT, tt.RIGHT, tt.DOWN, B.BUTTON_K, B.BUTTON_N, B.BUTTON_S, B.BUTTON_O,
                  B.BUTTON_SPACE, B.BUTTON_ESCAPE, B.BUTTON_HOME):
            self.key(b)
            self.idle()
            self.assertEqual((a.mode, a.pop, a.song), ("lock", None, None))
        self.assertNotIn("Wayfaring", self.screen())
        # Back leaves SongPad, still locked
        self.key(tt.BACK)
        self.assertEqual((self.vm.exits, a.mode), (1, "lock"))
        # the code of the set-up does not open it again
        self.digits(phone(key, true_now() - 60))
        self.assertEqual((a.mode, a.lk["lock"]["n"], self.on_card()["n"]), ("lock", 1, 1))
        self.digits(phone(key, true_now()))
        self.assertEqual((a.mode, a.lk, a.stack), ("blades", None, []))
        self.assertNotIn("spad.scr_lock", sys.modules)
        self.assertEqual((self.on_card()["n"], self.on_card()["t"]), (0, int(true_now()) // 30))
        self.idle(100, 30)
        self.assertIn("Wayfaring", self.screen())
        # at the next start the same code is of no use
        b = self.pad()
        self.a = b
        self.digits(phone(key, true_now()))
        self.assertEqual(b.mode, "lock")
        tt.World.ms += 30000
        self.digits(phone(key, true_now()))
        self.assertEqual(b.mode, "blades")

    def test_five_wrong_codes_mean_a_wait_that_a_restart_does_not_end(self):
        key, _ = self.turn_on()
        tt.World.ms += 60000
        a = self.a = self.pad()
        for i in range(5):
            self.assertIsNone(a.lk["t0"])
            self.digits("%06d" % ((int(phone(key, true_now())) + 7 + i) % 1000000))
        self.assertEqual((a.lk["lock"]["n"], self.on_card()["n"]), (5, 5))
        self.assertIn("Wait 30 s", self.screen())
        self.digits(phone(key, true_now()))  # (not even the right one, while waiting)
        self.assertEqual((a.mode, a.lk["d"]), ("lock", ""))
        self.typed = "whatever"
        self.key(B.BUTTON_B)
        self.assertEqual((a.mode, self.on_card()["n"]), ("lock", 5))
        self.idle(1000, 20)
        self.assertIn("Wait 10 s", self.screen())
        a = self.a = self.pad()  # switched off and on again
        self.assertIn("Wait 30 s", self.screen())
        self.idle(1000, 31)
        self.assertNotIn("Wait", self.screen())
        self.digits(phone(key, true_now()))
        self.assertEqual((a.mode, self.on_card()["n"]), ("blades", 0))

    def test_ten_wrong_codes_mean_a_longer_wait(self):
        key, _ = self.turn_on()
        a = self.a = self.pad()
        for i in range(10):
            self.digits("%06d" % ((int(phone(key, true_now())) + 7 + i) % 1000000))
            if i == 4:
                self.idle(1000, 31)
        self.assertEqual((a.lk["wait"], self.on_card()["n"]), (60, 10))

    def test_a_clock_that_was_never_set_and_the_time_typed_by_hand(self):
        key, _ = self.turn_on()
        tt.World.ms += 90000
        Clock.reads0 = calendar.timegm((2021, 1, 1, 0, 0, 5))  # just switched on, no WiFi
        a = self.a = self.pad()
        self.assertIn("The clock is not set", self.screen())
        self.digits(phone(key, true_now()))
        self.assertEqual((a.mode, a.lk["lock"]["n"]), ("lock", 1))
        # what is typed has to be a date and a time
        self.typed = "half past two"
        self.key(B.BUTTON_T)
        self.assertIn("not a date and time", self.screen())
        self.assertFalse(a.lk["wide"])
        # the time on a phone in New York, typed into a device that thinks it is in Greenwich
        import time
        local = time.gmtime(true_now() - 5 * 3600)
        self.typed = "%04d-%02d-%02d %02d:%02d" % local[:5]
        self.key(B.BUTTON_T)
        self.assertTrue(self.vm.time.is_set)
        shown = self.screen()
        self.assertIn("The clock is set", shown)
        self.assertIn("The clock reads " + self.typed, shown)
        self.digits(phone(key, true_now()))
        self.assertEqual((a.mode, self.on_card()["t"]), ("blades", int(true_now()) // 30))

    def test_a_clock_set_over_wifi_in_local_time(self):
        key, _ = self.turn_on()
        tt.World.ms += 90000
        Clock.reads0 = calendar.timegm((2021, 1, 1, 0, 0, 5))
        self.vm.gmt_offset = -5
        a = self.a = self.pad()
        self.key(B.BUTTON_W)  # no WiFi
        self.assertIn("No WiFi", self.screen())
        self.assertIsNone(self.vm.time.asked)
        WiFi.on = True
        try:
            self.key(B.BUTTON_W)
            self.assertEqual(self.vm.time.asked, -5)
            self.assertIn("Asking for the time", self.screen())
            self.idle(1000, 3)
            # Picoware's answer: the clock in local time, as it keeps it
            Clock.reads0 = true_now() - 5 * 3600 - tt.World.ms / 1000
            self.vm.time.is_set = True
            self.idle(100)
            self.assertIn("The clock is set", self.screen())
            self.assertFalse(a.lk["wide"])
            self.digits(phone(key, true_now()))
            self.assertEqual(a.mode, "blades")
            # and when no answer comes
            Clock.reads0 = calendar.timegm((2021, 1, 1, 0, 0, 5))
            self.vm.time.is_set = False
            a = self.a = self.pad()
            self.key(B.BUTTON_W)
            self.idle(1000, 14)
            self.assertIn("No answer", self.screen())
        finally:
            WiFi.on = False

    def test_the_backup_code_opens_once_and_turns_the_lock_off(self):
        key, bc = self.turn_on()
        Clock.reads0 = calendar.timegm((2021, 1, 1, 0, 0, 5))  # no clock, no phone
        a = self.a = self.pad()
        self.typed = "AAAAA-AAAAA"
        self.key(B.BUTTON_B)
        self.assertEqual((a.mode, self.on_card()["n"]), ("lock", 1))
        self.assertIn("not the backup code", self.screen())
        self.typed = None  # (Back out of the prompt)
        a.ask = lambda title, initial, cb, n=0: None
        self.key(B.BUTTON_B)
        self.assertEqual(a.mode, "lock")
        a.ask = lambda title, initial, cb, n=0: cb(self.typed)
        self.typed = bc[:5].lower() + "-" + bc[5:]
        self.key(B.BUTTON_B)
        self.assertEqual((a.mode, a.lk, a.cfg.get("lock"), self.on_card()), ("blades", None, None, None))
        self.assertIn("lock is off", a.msg)
        self.assertEqual(self.pad().mode, "blades")  # the next start asks nothing

    def test_turning_it_off_takes_a_code(self):
        key, bc = self.turn_on()
        a = self.a
        tt.World.ms += 30000
        a.setup_change("lock")
        self.assertIn("Turn the lock off", self.screen())
        self.key(tt.BACK)
        self.assertEqual((a.mode, bool(self.on_card())), ("blades", True))
        a.setup_change("lock")
        self.digits("%06d" % ((int(phone(key, true_now())) + 1) % 1000000))
        self.assertEqual((a.mode, self.on_card()["n"]), ("lock", 1))
        self.digits(phone(key, true_now()))
        self.assertEqual((a.mode, a.lk, a.cfg.get("lock"), self.on_card(), a.msg),
                         ("blades", None, None, None, "The lock is off"))
        # a new lock is a new key and a new backup code
        key2, bc2 = self.turn_on()
        self.assertNotEqual((key, bc), (key2, bc2))

    def test_it_stays_shut_when_something_is_wrong(self):
        key, _ = self.turn_on()
        a = self.a
        # settings that say "lock" but hold none
        for bad in ({"x": 1}, "yes", 1, {"k": ""}):
            cfg = Store(self.card).settings()
            cfg["lock"] = bad
            Store(self.card).save_settings(cfg)
            with self.assertRaises(Exception):
                self.pad()
        cfg["lock"] = a.cfg["lock"]
        Store(self.card).save_settings(cfg)
        # the lock's screen cannot be loaded
        gone = sys.modules.pop("spad.scr_lock", None)
        sys.modules["spad.scr_lock"] = None
        try:
            with self.assertRaises(Exception):
                self.pad()
        finally:
            del sys.modules["spad.scr_lock"]
            if gone:
                sys.modules["spad.scr_lock"] = gone
        # ... or is lost while it is open: out of SongPad, never into it
        b = self.a = self.pad()
        b.lost(MemoryError())
        self.assertEqual((b.mode, self.vm.exits), ("lock", 1))

    def test_the_app_starts_with_the_question_not_the_songs(self):
        import SongPad
        from spad.app import App
        key, _ = self.turn_on()
        self.said[:] = []
        real = App.now, App.since
        App.now, App.since = tt.Pad.now, tt.Pad.since  # (this world's time, for the real App)
        try:
            self.assertTrue(SongPad.start(self.vm))
            self.assertEqual(SongPad._app.mode, "lock")
            shown = " ".join(self.said)
            self.assertIn("SongPad is locked", shown)
            self.assertNotIn("Wayfaring", shown)
            SongPad.stop(self.vm)
            # and without a lock, the songs as before
            cfg = Store(self.card).settings()
            del cfg["lock"]
            Store(self.card).save_settings(cfg)
            self.said[:] = []
            self.assertTrue(SongPad.start(self.vm))
            self.assertEqual(SongPad._app.mode, "blades")
        finally:
            SongPad.stop(self.vm)
            App.now, App.since = real

    def test_a_backup_does_not_hold_the_lock(self):
        key, bc = self.turn_on()
        out = []
        w = pack.Writer(out.append, None)
        for _ in pack.give(self.a.store, [self.sid], w, "backup", "test"):
            pass
        import zlib
        text = zlib.decompress(b"".join(out)[21:-32]).decode()
        self.assertIn('"settings"', text)
        self.assertNotIn("lock", text)
        self.assertNotIn(key, text)
        # and a backup that says "lock" in its settings turns no lock on or off
        from spad import take
        t = take.Taker(Store(tp.card()))
        t.kind = "backup"
        t.other({"settings": {"lock": {"k": "A" * 32}, "theme": 1}})
        self.assertEqual(t.cfg, {"theme": 1})


if __name__ == "__main__":
    unittest.main()
