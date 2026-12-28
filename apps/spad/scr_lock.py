# The lock's screens (lock.py has the rules). At the start, when the lock is on:
# "SongPad is locked", and nothing else opens until a code is right. From Settings >
# Lock: turning it on (the key for the authenticator app as a QR code and as text, a
# first code to prove that it arrived, then the backup code), or off (with a code).
#
# The codes depend on the clock. Picoware sets it over WiFi and loses it when the
# device is switched off, so away from WiFi it can be typed here: T. W asks over WiFi.
from picoware.system.buttons import (
    BUTTON_BACK, BUTTON_BACKSPACE, BUTTON_DELETE, BUTTON_B, BUTTON_K, BUTTON_T, BUTTON_W,
)
from spad import lock
from spad import blades as bl
from spad.ui import V, FG, BG, YELLOW, SELECT, DIGITS, F_BIG, F_HINT

WITH = ("lock", "seal", "armor", "qr")


def enter(a):
    have = a.cfg.get("lock")
    a.lk = q = {"gate": a.lk is True, "d": "", "why": "", "t0": None, "wait": 0, "wide": False,
                "net": None, "code": None}
    if isinstance(have, dict) and have.get("k"):
        if type(have.get("n")) is not int:  # (the file is on the card, and can be damaged)
            have["n"] = 0
        q["lock"], q["m"] = have, "code"  # to open SongPad, or (from Settings) to turn it off
        hold(a, lock.wait(have.get("n", 0)))  # (a wait starts again when SongPad does)
    elif q["gate"]:
        raise ValueError("lock")  # (what is in the settings is no lock: stay shut)
    else:
        q["m"] = "intro"


def new(q):
    return "bc" in q


def hold(a, seconds):
    if seconds:
        a.lk["t0"], a.lk["wait"] = a.now(), seconds


def left(a):
    """Seconds still to wait after too many wrong codes."""
    q = a.lk
    if q["t0"] is None:
        return 0
    n = q["wait"] - a.since(q["t0"]) // 1000
    if n <= 0:
        q["t0"] = None
    return max(0, n)


def zone(a):
    try:
        return int(getattr(a.vm, "gmt_offset", 0)) * 3600
    except Exception:
        return 0


def clock_line(a):
    t = a.wall()
    if t < lock.EARLY:
        return "The clock is not set: T types the time, W asks for it over WiFi.", YELLOW
    from time import gmtime
    g = gmtime(t)
    return "The clock reads %04d-%02d-%02d %02d:%02d." % (g[0], g[1], g[2], g[3], g[4]), bl.MUTED


def leave(a, msg=""):
    """Out of these screens: into SongPad if it was locked, else back to Settings."""
    gate = a.lk["gate"]
    a.lk = None
    if gate:
        a.mode, a.stack = "blades", []
        a.drop("lock")
        a.start_anim("intro")
    else:
        a.back()
    if msg:
        a.flash(msg)


def save(a):
    if not a.store.save_settings(a.cfg):
        a.flash("Could not save: is the card full?")
        return False
    return True


def wrong(a, what="Wrong code."):
    q = a.lk
    lk = q["lock"]
    q["d"] = ""
    if new(q):  # (nothing is locked yet: a slip while setting up costs nothing)
        q["why"] = what + " Is the clock right?"
        return
    lk["n"] = lk.get("n", 0) + 1
    a.store.save_settings(a.cfg)
    hold(a, lock.wait(lk["n"]))
    q["why"] = what if q["t0"] is not None else what + " Is the clock right?"


def check(a):
    """Six digits are in."""
    q = a.lk
    lk = q["lock"]
    st = lock.match(lk, q["d"], a.wall(), zone(a), q["wide"])
    if not st:
        wrong(a)
        return
    lk["t"], lk["n"] = st, 0
    q["d"] = q["why"] = ""
    if new(q):
        a.cfg["lock"] = lk
        if save(a):
            q["m"] = "backup"
        else:
            a.cfg.pop("lock", None)
    elif q["gate"]:
        a.store.save_settings(a.cfg)  # (the step, so that this code opens nothing again)
        leave(a)
    else:
        a.cfg.pop("lock", None)
        if save(a):
            leave(a, "The lock is off")
        else:
            a.cfg["lock"] = lk


def typed_backup(a, text):
    q = a.lk
    if left(a):
        return
    if not lock.backup_ok(q["lock"], text):
        wrong(a, "That is not the backup code.")
        return
    a.cfg.pop("lock", None)  # it opens once: the lock is off, and a new one has a new code
    a.store.save_settings(a.cfg)
    leave(a, "The lock is off (see Settings)")


def typed_time(a, text):
    q, t = a.lk, lock.when(text)
    if not t:
        q["why"] = "That was not a date and time like 2026-12-28 14:05."
        return
    try:
        try:
            a.vm.time.set(t[0], t[1], t[2], t[3], t[4], 30)
        except AttributeError:  # (a Picoware without that: the chip's clock itself)
            from machine import RTC
            RTC().datetime((t[0], t[1], t[2], 0, t[3], t[4], 30, 0))
    except Exception as e:
        print("[SongPad] clock:", type(e).__name__, e)
        q["why"] = "The clock cannot be set from here."
        return
    q["wide"], q["why"] = True, "The clock is set. Now the code."


def wifi(a):
    """Ask Picoware to get the time (it does that over WiFi, in the background)."""
    q, vm = a.lk, a.vm
    try:
        if not vm.wifi.is_connected():
            raise OSError
        vm.time.fetch(getattr(vm, "gmt_offset", 0))
        q["net"], q["why"] = a.now(), "Asking for the time ..."
    except Exception:
        q["why"] = "No WiFi: connect it in Picoware's settings, or press T."


def tick(a):
    q = a.lk
    if not isinstance(q, dict):
        return
    if q["t0"] is not None:
        n = left(a)
        if n != q.get("shown"):
            q["shown"], a.dirty = n, True
    if q["net"] is not None:
        if a.wall() >= lock.EARLY and getattr(a.vm.time, "is_set", True):
            q["net"], q["why"], a.dirty = None, "The clock is set. Now the code.", True
        elif a.since(q["net"]) > 12000:
            q["net"], q["why"], a.dirty = None, "No answer. Press T to type the time.", True


def text(a, y, words, col=FG):
    for part in bl.wrap(words, a.cols - 4):
        a.t(V(12, y), part, col)
        y += a.lh
    return y + 8


def ink(a, y, words):
    """A line on the white page of the QR code."""
    hcw = a.W // a.hcols
    a.t(V((a.W - len(words) * hcw) // 2, y), words, BG, F_HINT)


def draw(a):
    q = a.lk
    m = q["m"]
    if m == "show":  # the key as a QR code, dark on light, with room around it
        d = a.d
        from spad import qr
        if q["code"] is None:
            q["code"] = qr.make(lock.link(q["lock"]), 5, True)
        n, px = q["code"][0], 5
        d.fill_rectangle(V(0, 0), V(a.W, a.H), FG)
        qr.paint(d.fill_rectangle, V, q["code"], px, (a.W - n * px) // 2, 44, BG)
        ink(a, 8, "Scan this with your authenticator app")
        ink(a, a.H - 34, "Apple Passwords, Authy, Google Authenticator ...")
        ink(a, a.H - 12, "Enter next   K the key as text   Back")
        d.swap()
        a.dirty = False
        return
    y = a.body_top + 6
    if m == "intro":
        a.begin("Lock", "Enter set it up  Back")
        y = text(a, y, "With the lock on, SongPad opens only with the six-digit code that an "
                       "authenticator app shows: Apple Passwords, Authy, Google Authenticator.")
        y = text(a, y, "It needs the clock, which Picoware sets over WiFi. Away from WiFi "
                       "you type the time first.")
        text(a, y, "It keeps someone who picks this device up out of SongPad. The songs "
                   "stay plain files that a computer, or Picoware's file manager, reads: "
                   "Settings > Encrypt the card closes that.", bl.MUTED)
    elif m == "key":
        a.begin("The key for the app", "Enter next  K the QR code  Back")
        y = text(a, y, "Or type this key into the app (in Apple Passwords: Set Up Code, "
                       "then Enter Setup Key).")
        k = lock.groups(q["lock"]["k"], 4)
        for part in (k[:19], k[20:]):
            a.t(V((a.W - 19 * a.bcw) // 2, y), part, YELLOW, F_BIG)
            y += a.blh
        text(a, y + 8, "Time based, 6 digits, 30 seconds: what apps expect.", bl.MUTED)
    elif m == "backup":
        a.begin("The lock is on", "Enter done")
        y = text(a, y, "Write this backup code down and keep it away from the device:")
        k = q["bc"]
        a.t(V((a.W - 11 * a.bcw) // 2, y), k[:5] + "-" + k[5:], YELLOW, F_BIG)
        y += a.blh + 8
        y = text(a, y, "It opens SongPad once, without the app and without the clock, and "
                       "turns the lock off. It is not shown again.")
        text(a, y, "From now on SongPad asks for a code when it starts.", bl.MUTED)
    else:
        if q["gate"]:
            a.begin("SongPad is locked", "0-9 code  T time  W WiFi  B backup code  Back")
            words = "Type the code your authenticator app shows for SongPad."
        elif new(q):
            a.begin("Lock: the first code", "0-9 code  T time  W WiFi  Back")
            words = "Now type the code the app shows, to prove that the key arrived."
        else:
            a.begin("Turn the lock off", "0-9 code  T time  W WiFi  B backup code  Back")
            words = "Type a code from the app to turn the lock off. Back leaves it on."
        y = text(a, y, words)
        bw = a.bcw + 14
        x = (a.W - 6 * bw + 6) // 2
        for i in range(6):
            a.d.fill_rectangle(V(x + i * bw, y), V(bw - 6, a.blh + 8), bl.BAR)
            if i < len(q["d"]):
                a.t(V(x + i * bw + 4, y + 5), q["d"][i], FG, F_BIG)
        y += a.blh + 22
        n = left(a)
        if n:
            y = text(a, y, "Too many wrong codes. Wait %d s." % n, YELLOW)
        elif q["why"]:
            y = text(a, y, q["why"], YELLOW)
        words, col = clock_line(a)
        text(a, y, words, col)
    a.end()


def key(a, b):
    q = a.lk
    m = q["m"]
    if m == "code":
        if b in DIGITS:
            if left(a):
                return
            q["d"] += str(DIGITS[b])
            if len(q["d"]) == 6:
                check(a)
        elif b in (BUTTON_BACKSPACE, BUTTON_DELETE):
            q["d"] = q["d"][:-1]
        elif b == BUTTON_T:
            a.ask("Time, as 2026-12-28 14:05", "", lambda t: typed_time(a, t), 16)
        elif b == BUTTON_W:
            wifi(a)
        elif b == BUTTON_B and not new(q):
            a.ask("Backup code", "", lambda t: typed_backup(a, t), 11)
        elif b == BUTTON_BACK:
            if q["gate"]:
                a.vm.back()  # (out of SongPad: it stays locked)
            elif new(q):
                q["m"], q["d"], q["why"] = "show", "", ""
            else:
                leave(a)
    elif m == "intro":
        if b in SELECT:
            q["lock"], q["bc"] = lock.new()
            q["m"] = "show"
        elif b == BUTTON_BACK:
            leave(a)
    elif m in ("show", "key"):
        if b == BUTTON_K:
            q["m"] = "key" if m == "show" else "show"
        elif b in SELECT:
            q["m"], q["code"] = "code", None
        elif b == BUTTON_BACK:
            q["code"] = None
            leave(a)  # (nothing was kept: the lock is still off)
    elif m == "backup":
        if b in SELECT or b == BUTTON_BACK:
            leave(a, "The lock is on")
