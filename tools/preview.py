#!/usr/bin/env python3
"""Render what the PicoCalc will play to one WAV file, to listen to on the computer.

    python3 tools/preview.py [out.wav]      (default: preview.wav next to this repo's README)

It uses the very files the app plays (apps/spad/snd/, build them with make_sounds.py)
and the app's own tab logic: four strummed chords, then the example song Amazing Grace
(its melody tab with a strum at each chord change of the chart), then the example drum
beat. Sounds are added together and clipped the way the PicoCalc mixes them.
"""
import os
import struct
import sys
import wave

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "apps"))
from spad import examples, shapes, tabs  # noqa: E402

RATE = 22050
SND = os.path.join(HERE, "..", "apps", "spad", "snd")


def load(stem):
    w = wave.open(os.path.join(SND, stem + ".wav"))
    n = w.getnframes()
    data = struct.unpack("<%dh" % n, w.readframes(n))
    w.close()
    return data


class Mix:
    def __init__(self):
        self.x = []

    def add(self, stem, secs):
        src = load(stem)
        at = int(secs * RATE)
        if len(self.x) < at + len(src):
            self.x.extend([0] * (at + len(src) - len(self.x)))
        for i, v in enumerate(src):
            self.x[at + i] += v

    def save(self, path):
        data = struct.pack("<%dh" % len(self.x), *[max(-32768, min(32767, v)) for v in self.x])
        w = wave.open(path, "wb")
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(data)
        w.close()


def play_tab(mix, t, start, step_secs, bars=None):
    """Mix a tab the way the app's tab player does. Returns the time it ends."""
    for bar in range(len(t["bars"]) if bars is None else bars):
        for st in range(t["steps"]):
            at = start + (bar * t["steps"] + st) * step_secs
            phases = tabs.step_notes(t, bar, st)
            for k, names in enumerate(phases):
                for nm in names:
                    mix.add(nm, at + k * step_secs / 2)
    return start + (len(t["bars"]) if bars is None else bars) * t["steps"] * step_secs


def main(argv):
    out = argv[0] if argv else os.path.join(HERE, "..", "preview.wav")
    mix = Mix()
    t = 0.3
    for chord in ("G", "C", "D", "Em"):
        mix.add(shapes.stem(shapes.shape(chord)), t)
        t += 1.3
    t += 1.2
    song = [s for s in examples.SONGS if s[0] == "Amazing Grace"][0]
    tab = examples.make_tab(*song[7][0])
    step = 3 * 60.0 / song[3] / tab["steps"]          # 3 beats to a bar
    bar = tab["steps"] * step
    chords = ("G", "G", "C", "G", "G", "G", "D", "D", "G", "G", "C", "G", "Em", "D", "G", "G")
    last = None
    for i, ch in enumerate(chords):                   # bar 0 of the tab is the pickup
        if ch != last or i % 2 == 0:
            mix.add(shapes.stem(shapes.shape(ch)), t + (i + 1) * bar)
        last = ch
    t = play_tab(mix, tab, t, step) + 2.0
    song = [s for s in examples.SONGS if s[0] == "Drunken Sailor"][0]
    beat = examples.make_tab(*song[7][0])
    step = 2 * 60.0 / song[3] / beat["steps"]         # 2 beats to a bar
    for rep in range(2):
        t = play_tab(mix, beat, t, step)
    mix.save(out)
    print("%.0f seconds of sound in %s" % (len(mix.x) / RATE, os.path.normpath(out)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
