#!/usr/bin/env python3
"""Build a simulator key script: one key per frame, optional start wait.
DSL on stdin/argv file: tokens separated by whitespace; 'text:Some words' types text;
'name*3' repeats a key; 'wait:200' waits that many frames; 'code:0' types the code
that opens the lock of sim.sh lock now ('code:1': the next one); everything else is a
key name (enter, down, n, 1 ...). The simulator has no name for Space: use O or Enter.
'SAVE' ends a text prompt the way the PicoCalc does it: Enter (its on-screen keyboard
is hidden because it has real keys)."""
import sys
SAVE = ["enter"]
LOCK = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"  # the key of the lock that sim.sh lock puts on the card


def code(later=0):
    """The six digits an authenticator app shows for LOCK now (later: in so many half minutes)."""
    import base64, hashlib, hmac, struct, time
    h = hmac.new(base64.b32decode(LOCK), struct.pack(">Q", int(time.time()) // 30 + later),
                 hashlib.sha1).digest()
    o = h[19] & 15
    return "%06d" % ((struct.unpack(">I", h[o:o + 4])[0] & 0x7FFFFFFF) % 1000000)


def build(src, start_wait=60):
    out = ["wait %d" % start_wait]
    for tok in src.split("\n"):
        tok = tok.strip()
        if not tok or tok.startswith("#"):
            continue
        for part in tok.split("  "):
            part = part.strip()
            if part.startswith("wait:"):  # 'wait:200' lets time pass (playback, animation)
                out.append("wait " + part[5:])
                continue
            if part == "SAVE":
                keys = SAVE
            elif part.startswith("text:"):
                keys = list(part[5:])  # no spaces: the sim has no key name for space
            elif part.startswith("code:"):  # 'code:0' types the lock's code of this half minute
                keys = list(code(int(part[5:])))
            elif "*" in part:
                k, n = part.rsplit("*", 1)
                keys = [k] * int(n)
            else:
                keys = part.split()
            for k in keys:
                out.append("keys " + k)
                out.append("wait 4")  # the text screen drops keys faster than ~1 per 5 frames
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    sys.stdout.write(build(open(sys.argv[1]).read()))
