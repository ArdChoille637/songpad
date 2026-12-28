# The lock: SongPad opens only with the six-digit code that an authenticator app
# shows (Apple Passwords, Authy, Google Authenticator: TOTP, RFC 6238, a new code every
# 30 seconds, SHA-1). The app and SongPad hold the same secret, and each makes the
# code from it and from the time. So the device's clock has to be right, to a minute.
#
# What settings.json keeps under "lock":
#   k  the secret, 32 base32 characters (what the app is given once)
#   t  the 30-second step of the last code that was taken: no code opens twice
#   n  wrong tries in a row
#   s, b  a salt, and SHA-256 of salt + backup code: the one code that opens without
#         a clock or a phone, once
#
# The lock keeps someone who picks the device up out of SongPad. It does not hide the
# songs: they are plain files on the card, and so is this secret, for a computer or
# for Picoware's own file manager. And whoever saw a code that was not used can set
# the clock back to its minute, until SongPad was next opened. Pure logic.
import hashlib
from spad import seal
from spad.armor import b32e, b32d

EARLY = 1767225600  # 2026-01-01 00:00 UTC: a clock that reads less was never set
TRIES = 5           # wrong codes before there is a wait


def _hash(salt, code):
    return "".join("%02x" % b for b in hashlib.sha256((salt + code).encode()).digest()[:16])


def new():
    """A new lock: (what settings.json will keep, the backup code to show once)."""
    code, salt = b32e(seal.rand(7))[:10], b32e(seal.rand(5))
    return {"k": b32e(seal.rand(20)), "t": 0, "n": 0, "s": salt, "b": _hash(salt, code)}, code


def link(lk):
    """What an authenticator app reads from a QR code to take the secret."""
    return "otpauth://totp/SongPad:PicoCalc?secret=%s&issuer=SongPad" % lk["k"]


def groups(text, n):
    return " ".join(text[i:i + n] for i in range(0, len(text), n))


def match(lk, code, clock, zone=0, wide=False):
    """The 30-second step whose code this is, or 0. clock = what the device's clock
    reads, in seconds, and zone = how far it is set ahead of UTC. A clock (or a phone)
    may be a minute off: two steps either way count.
    wide: the clock was typed in by hand, and nobody knows which time zone it was
    typed for, so every zone there is counts (UTC-12 to UTC+14, in quarter hours)."""
    if len(code) != 6:
        return 0
    try:
        key, last = b32d(lk["k"]), int(lk.get("t", 0))
    except Exception:
        return 0  # (a lock that is damaged in its file opens with no code)
    base = int(clock) // 30 if wide else (int(clock) - zone) // 30
    for z in (range(-56, 49) if wide else (0,)):
        for d in (0, -1, 1, -2, 2):
            st = base + z * 30 + d
            if st > last and seal.totp(key, st) == code:
                return st
    return 0


def backup_ok(lk, text):
    """Is this the backup code? (Typed with dashes, small letters, 0 1 8 for O I B.)"""
    k = "".join(c for c in str(text).upper() if c not in " -\t\r\n")
    k = k.replace("0", "O").replace("1", "I").replace("8", "B")
    return len(k) == 10 and _hash(str(lk.get("s", "")), k) == lk.get("b")


def wait(n):
    """Seconds to wait after n wrong tries in a row: none for the first four, then
    30 after the 5th, 60 after the 10th ... up to 16 minutes."""
    return 30 << min(n // TRIES - 1, 5) if n and n % TRIES == 0 else 0


def when(text):
    """A date and time someone typed (2026-12-28 14:05, or just its 12 digits) as
    (year, month, day, hour, minute), or None."""
    d = "".join(c for c in str(text) if c in "0123456789")
    if len(d) != 12:
        return None
    t = (int(d[:4]), int(d[4:6]), int(d[6:8]), int(d[8:10]), int(d[10:]))
    ok = 2026 <= t[0] <= 2099 and 1 <= t[1] <= 12 and 1 <= t[2] <= 31 and t[3] < 24 and t[4] < 60
    return t if ok else None
