#!/usr/bin/env python3
"""Builds SongPad's instrument sounds into apps/spad/snd/ (WAV: 22050 Hz, 16-bit, mono).

  s<frets>.wav  one strummed chord for every shape the app can draw (x = muted string)
  n<midi>.wav   one short plucked note per pitch, for guitar and bass tab playback
  d<row>.wav    one hit per drum row, for drum tab playback

The strings are modelled, not recorded: a burst of noise goes round a delay line that
is one string-period long, and a soft filter in the loop wears the brightness away the
way a real string does (Karplus-Strong). Standard library only, and the output is the
same on every run.

    python3 tools/make_sounds.py            build everything (about 20 s)
    python3 tools/make_sounds.py --report   print the levels without writing files
"""
import math
import os
import random
import struct
import sys
import wave

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "apps"))
from spad import shapes, tabs, theory  # noqa: E402  (the same tables the app uses)

RATE = 22050
OUT = os.path.join(HERE, "..", "apps", "spad", "snd")
STRUM_SECS = 2.0
NOTE_SECS = 0.6   # the app counts on this (scr_tab.NOTE_MS); no drum is longer
STRUM_GAP = 0.016   # seconds between one string and the next in a strum
NOTE_LO, NOTE_HI = 40, 88  # low E string open ... high e string, fret 24
PICK_AT = 0.18      # where the pick sits, as a fraction of the string
PICK_HZ = 3500.0    # a pick is not perfectly sharp: harmonics above this fade


def hz(midi):
    return 440.0 * 2.0 ** ((midi - 69) / 12.0)


def pluck(midi, secs):
    """One plucked string as a list of floats (peak about 1)."""
    f = hz(midi)
    n = int(RATE * secs)
    period = RATE / f
    # The loop is: delay line + damping filter (1 sample) + tuning filter (frac).
    whole = int(period - 1.1)
    frac = period - 1.0 - whole            # 0.1 .. 1.1 samples
    c = (1.0 - frac) / (1.0 + frac)
    # Damping. `a` wears off the high harmonics, by the same amount per second on
    # every string; `rho` sets how long the note itself rings (low strings longer).
    a = min(0.30, 22.0 / f)
    ring = 4.5 * (82.4 / f) ** 0.3         # seconds to fall 60 dB
    rho = math.exp(-6.91 / (f * ring))
    # What the pick leaves on the string: every harmonic, weaker the higher it is, with
    # the ones that have a still point under the pick missing. (Plain noise, the usual
    # shortcut, gives a short string a different tone on every note.)
    rng = random.Random(7000 + midi)
    e = [0.0] * whole
    for k in range(1, whole // 2 + 1):
        amp = math.sin(k * math.pi * PICK_AT) / k / math.sqrt(1.0 + (k * f / PICK_HZ) ** 2)
        ph = rng.uniform(0.0, 2.0 * math.pi)
        w = 2.0 * math.pi * k / whole
        for i in range(whole):
            e[i] += amp * math.sin(w * i + ph)
    top = max(abs(x) for x in e) or 1.0
    buf = [x / top for x in e]
    out = [0.0] * n
    x1 = x2 = ax = ay = 0.0
    b = 1.0 - 2.0 * a
    i = 0
    for k in range(n):
        d = buf[i]
        out[k] = d
        v = rho * (a * d + b * x1 + a * x2)
        x2 = x1
        x1 = d
        y = c * v + ax - c * ay
        ax = v
        ay = y
        buf[i] = y
        i += 1
        if i == whole:
            i = 0
    return out


def highpass(x, cutoff):
    g = 1.0 / (1.0 + 2.0 * math.pi * cutoff / RATE)
    out = [0.0] * len(x)
    py = px = 0.0
    for i, v in enumerate(x):
        py = g * (py + v - px)
        px = v
        out[i] = py
    return out


def lowpass(x, cutoff):
    k = 1.0 - math.exp(-2.0 * math.pi * cutoff / RATE)
    out = [0.0] * len(x)
    y = 0.0
    for i, v in enumerate(x):
        y += k * (v - y)
        out[i] = y
    return out


def peak(x):
    return max(max(x), -min(x)) or 1.0


def loud(x):
    """How loud a sound seems on a small speaker: the level of its first quarter
    second with the deep bass (which such a speaker cannot play) left out."""
    w = highpass(x[:RATE // 4], 300.0)
    return math.sqrt(sum(v * v for v in w) / len(w)) or 1e-9


def fade_out(x, secs):
    n = min(len(x), int(RATE * secs))
    for i in range(n):
        x[len(x) - n + i] *= 0.5 + 0.5 * math.cos(math.pi * i / n)
    return x


def soften(x, drive):
    """Round off the tallest peaks so the rest can be louder (peak in = peak out = 1)."""
    k = math.tanh(drive)
    return [math.tanh(drive * v) / k for v in x]


def strings():
    """Every pitch as a full-length pluck, levelled so no string drowns another."""
    notes = {}
    for m in range(NOTE_LO, NOTE_HI + 1):
        x = highpass(pluck(m, STRUM_SECS), 70.0)
        p = peak(x)
        notes[m] = [v / p for v in x]
    louds = sorted(loud(x) for x in notes.values())
    target = louds[len(louds) // 2]
    for m, x in notes.items():
        g = max(0.6, min(1.6, target / loud(x)))
        notes[m] = [v * g for v in x]
    return notes


def strum(notes, frets):
    """A chord shape (6 frets, low E first, -1 = not played) strummed low to high."""
    n = int(RATE * STRUM_SECS)
    mix = [0.0] * n
    played = 0
    for s, f in enumerate(frets):
        if f < 0:
            continue
        at = int(played * STRUM_GAP * RATE)
        src = notes[shapes.OPEN_MIDI[s] + f]
        mix[at:] = [a + b for a, b in zip(mix[at:], src)]
        played += 1
    p = peak(mix)
    mix = soften([v / p for v in mix], 1.4)
    return fade_out([v * 0.92 for v in mix], 0.3)


def short_note(src):
    """A tab note: the same string, damped soon after the pluck so fast runs stay clean."""
    n = int(RATE * NOTE_SECS)
    x = [src[i] * math.exp(-i / (0.3 * RATE)) for i in range(n)]
    return fade_out([v * 0.45 for v in x], 0.08)


# ---- drums -----------------------------------------------------------------
def noise(n, seed):
    rng = random.Random(seed)
    return [rng.uniform(-1.0, 1.0) for _ in range(n)]


def sweep(secs, f0, f1, tau, bend=0.04):
    """A drum skin: a tone that drops from f0 to f1 Hz and dies away."""
    n = int(RATE * secs)
    out = [0.0] * n
    ph = 0.0
    for i in range(n):
        t = i / RATE
        ph += 2.0 * math.pi * (f1 + (f0 - f1) * math.exp(-t / bend)) / RATE
        out[i] = math.sin(ph) * math.exp(-t / tau)
    return out


def hiss(secs, tau, cutoff, seed):
    n = int(RATE * secs)
    x = highpass(highpass(noise(n, seed), cutoff), cutoff)
    return [x[i] * math.exp(-i / (tau * RATE)) for i in range(n)]


def metal(secs, tau, partials, seed):
    """Cymbal shimmer: tones that are not multiples of each other, plus hiss."""
    n = int(RATE * secs)
    h = hiss(secs, tau, 5000.0, seed)
    out = [0.0] * n
    for i in range(n):
        t = i / RATE
        s = 0.0
        for p in partials:
            s += 1.0 if math.sin(2.0 * math.pi * p * t) > 0 else -1.0
        out[i] = (s / len(partials) * 0.5 * math.exp(-t / tau)) + h[i] * 0.8
    return highpass(out, 2500.0)


def blend(*parts):
    n = max(len(p) for p in parts)
    out = [0.0] * n
    for p in parts:
        for i, v in enumerate(p):
            out[i] += v
    return out


def scaled(x, g):
    return [v * g for v in x]


def drums():
    kit = {}
    # bass drum: the low thump, driven hard so a small speaker still gets its edge
    bd = blend(sweep(0.26, 190.0, 58.0, 0.085), scaled(hiss(0.012, 0.003, 800.0, 1), 0.5))
    kit["bd"] = soften(scaled(bd, 1.0 / peak(bd)), 2.5)
    sd = blend(scaled(sweep(0.20, 260.0, 185.0, 0.05, 0.02), 0.7),
               scaled(sweep(0.20, 420.0, 330.0, 0.04, 0.02), 0.35),
               hiss(0.22, 0.065, 1200.0, 2))
    kit["sd"] = soften(scaled(sd, 1.0 / peak(sd)), 1.6)
    kit["hh"] = hiss(0.07, 0.016, 6000.0, 3)
    kit["hf"] = scaled(hiss(0.05, 0.009, 5000.0, 4), 0.7)
    kit["cc"] = metal(0.6, 0.20, (3310.0, 4170.0, 5430.0, 6790.0, 8210.0), 5)
    kit["rd"] = metal(0.5, 0.14, (2890.0, 4350.0, 5870.0, 7340.0), 6)
    for name, f0, f1, tau, secs in (("t1", 250.0, 175.0, 0.10, 0.30),
                                    ("t2", 190.0, 132.0, 0.12, 0.34),
                                    ("ft", 140.0, 96.0, 0.15, 0.40)):
        t = blend(sweep(secs, f0, f1, tau, 0.05), scaled(hiss(0.02, 0.006, 1500.0, 7), 0.3))
        kit[name] = soften(scaled(t, 1.0 / peak(t)), 2.0)
    level = {"bd": 0.85, "sd": 0.75, "hh": 0.45, "hf": 0.35, "cc": 0.6, "rd": 0.5}
    for name, x in kit.items():
        p = peak(x)
        kit[name] = fade_out([v / p * level.get(name, 0.75) for v in x], 0.01)
    return kit


# ---- files -----------------------------------------------------------------
def all_shapes():
    """Every chord shape the app can show, each once."""
    seen = []
    for r in range(12):
        for q in shapes.TONES:
            for flats in (False, True):
                for v in shapes.voicings(theory.note_name(r, flats) + q):
                    if v not in seen:
                        seen.append(v)
    return seen


def write(path, x):
    data = struct.pack("<%dh" % len(x), *[max(-32767, min(32767, int(round(v * 32767.0)))) for v in x])
    w = wave.open(path, "wb")
    w.setnchannels(1)
    w.setsampwidth(2)
    w.setframerate(RATE)
    w.writeframes(data)
    w.close()


def main(argv):
    report = "--report" in argv
    notes = strings()
    if report:
        for m in (40, 45, 52, 59, 64, 76, 88):
            print("note %d  %.1f Hz  peak %.2f  loud %.3f" % (m, hz(m), peak(notes[m]), loud(notes[m])))
        for fr in ((3, 2, 0, 0, 0, 3), (-1, 3, 2, 0, 1, 0), (1, 3, 3, 2, 1, 1)):
            x = strum(notes, fr)
            print("strum %s  peak %.2f  loud %.3f" % (shapes.stem(fr), peak(x), loud(x)))
        return 0
    os.makedirs(OUT, exist_ok=True)
    for f in os.listdir(OUT):
        if f.endswith(".wav"):
            os.remove(os.path.join(OUT, f))
    count = 0
    for fr in all_shapes():
        write(os.path.join(OUT, shapes.stem(fr) + ".wav"), strum(notes, fr))
        count += 1
    for m in range(NOTE_LO, NOTE_HI + 1):
        write(os.path.join(OUT, "n%d.wav" % m), short_note(notes[m]))
        count += 1
    for name, x in drums().items():
        write(os.path.join(OUT, "d%s.wav" % name), x)
        count += 1
    size = sum(os.path.getsize(os.path.join(OUT, f)) for f in os.listdir(OUT))
    print("%d sounds, %.1f MB, in %s" % (count, size / 1e6, os.path.normpath(OUT)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
