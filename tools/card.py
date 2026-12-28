#!/usr/bin/env python3
"""Work on SongPad's data on a mounted SD card, from the computer.

    python3 tools/card.py heal /Volumes/PICOCALC       rebuild folders the PicoCalc made
    python3 tools/card.py examples /Volumes/PICOCALC   add the example songs
    python3 tools/card.py list /Volumes/PICOCALC       show the songs on the card

Why "heal": a folder that the PicoCalc itself creates is only half set up by its
firmware and can break once it holds more than 7 files. Folders created by a computer
are fine. `heal` copies /picoware/songpad to this computer (the copy is kept in
backups/), checks it, and writes it back so that every folder on the card is one the
computer made. Nothing is changed unless every check passes.
"""
import base64
import filecmp
import json
import os
import re
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "apps"))
DATA = "picoware/songpad"
# A name a person or SongPad could have given a file: plain letters, digits and the
# punctuation a FAT card allows. Anything else is taken for the damage an overfull
# folder leaves behind.
SAFE = re.compile(r"^[A-Za-z0-9 !#$%&'()+,.;=@\[\]^_`{}~-]+$")
Y2K = 946684800  # the PicoCalc has no clock: what it creates is dated long before this


class Disk:
    """The card as the app's storage object (same calls as Picoware's Storage)."""
    def __init__(self, root):
        self.r = root

    def p(self, path):
        return self.r + path

    def exists(self, path):
        return os.path.exists(self.p(path))

    def mkdir(self, path):
        os.mkdir(self.p(path))
        return True

    def size(self, path):
        return os.path.getsize(self.p(path))

    def read(self, path, mode="r", index=0, count=0):
        with open(self.p(path), "r" if mode == "r" else "rb") as f:
            f.seek(index)
            return f.read(count) if count else f.read()

    def write(self, path, data, mode="w"):
        with open(self.p(path), mode) as f:
            f.write(data)
        return True

    def listdir(self, path):
        return os.listdir(self.p(path)) if self.exists(path) else []

    def remove(self, path):
        os.remove(self.p(path))
        return True

    def rmdir(self, path):
        os.rmdir(self.p(path))
        return True


def walk(root):
    """(folders, files) under root, as paths relative to it, junk files left out."""
    dirs, files = [], []
    for base, ds, fs in os.walk(root):
        rel = os.path.relpath(base, root)
        for d in ds:
            dirs.append(os.path.normpath(os.path.join(rel, d)))
        for f in fs:
            if not f.startswith("._") and f != ".DS_Store":
                files.append(os.path.normpath(os.path.join(rel, f)))
    return sorted(dirs), sorted(files)


def problems(root):
    """Anything that says the tree is already damaged (then it must not be touched)."""
    out = []
    dirs, files = walk(root)
    for rel in dirs + files:
        if not SAFE.match(os.path.basename(rel)):
            out.append("odd name: %r" % rel)
    for rel in dirs:
        if len(os.listdir(os.path.join(root, rel))) > 300:
            out.append("too many entries: %s" % rel)
    for rel in files:
        try:
            with open(os.path.join(root, rel), "rb") as f:
                raw = f.read()
            if rel.endswith(".json"):
                if raw[:4] == b"SPV1":  # encrypted (tools/vault.py): whole base64 is all that shows
                    if len(base64.b64decode(raw[4:], validate=True)) < 100:
                        raise ValueError("cut short")
                else:
                    json.loads(raw.decode())
        except Exception as e:
            out.append("unreadable %s (%s)" % (rel, type(e).__name__))
    return out


def same(a, b):
    """True when both trees hold the same folders and the same bytes in every file."""
    da, fa = walk(a)
    db, fb = walk(b)
    if da != db or fa != fb:
        return False
    return all(filecmp.cmp(os.path.join(a, f), os.path.join(b, f), shallow=False) for f in fa)


def copy(src, dst):
    """Copy folders and file contents only (no metadata, so no '._' files on the card)."""
    os.makedirs(dst)
    dirs, files = walk(src)
    for d in dirs:
        os.makedirs(os.path.join(dst, d), exist_ok=True)
    for f in files:
        shutil.copyfile(os.path.join(src, f), os.path.join(dst, f))


def device_made(root):
    dirs, _ = walk(root)
    return [d for d in ["."] + dirs if os.stat(os.path.join(root, d)).st_mtime < Y2K]


def heal(card, backups=None):
    data = os.path.join(card, DATA)
    if not os.path.isdir(data) and os.path.isdir(data + ".old"):
        os.rename(data + ".old", data)  # an earlier run stopped between its two renames
        print("heal: put back the song data an interrupted run had set aside")
    if not os.path.isdir(data):
        for sub in ("songs", "ideas", "exports"):
            os.makedirs(os.path.join(data, sub))
        print("heal: made fresh data folders on the card")
        return 0
    made = device_made(data)
    if not made:
        print("heal: nothing to do, every data folder was made by a computer")
        return 0
    bad = problems(data)
    if bad:
        print("heal: NOT touching the card, its data looks damaged already:")
        for b in bad[:10]:
            print("   ", b)
        return 2
    stamp = time.strftime("%Y%m%d-%H%M%S")
    backup = os.path.join(backups or os.path.join(HERE, "..", "backups"), "card-" + stamp, "songpad")
    copy(data, backup)
    if not same(data, backup):
        print("heal: backup did not match the card, nothing changed")
        return 2
    new, old = data + ".new", data + ".old"
    if os.path.exists(new) or os.path.exists(old):
        print("heal: leftovers from an earlier run (%s.new / .old), nothing changed" % DATA)
        return 2
    copy(backup, new)
    if not same(backup, new):
        shutil.rmtree(new)
        print("heal: the fresh copy on the card did not match, nothing changed")
        return 2
    os.rename(data, old)
    os.rename(new, data)
    shutil.rmtree(old)
    dirs, files = walk(data)
    print("heal: rebuilt %d folders (%d made by the PicoCalc), %d files; backup in %s"
          % (len(dirs) + 1, len(made), len(files), os.path.normpath(os.path.dirname(backup))))
    return 0


def encrypted(st):
    """Songs written from here would be plain files among encrypted ones, and the song
    list would be written over: SongPad itself has the passphrase, this has not."""
    st.need = bool(st.shut()) or isinstance(st.settings().get("vault"), dict)
    return st.need


def examples(card):
    from spad import examples as ex
    from spad.store import Store
    st = Store(Disk(card))
    if encrypted(st):
        print("examples: the card is encrypted. Add them in SongPad: Settings > Add example songs")
        return 2
    n = ex.add(st)
    print("examples: added %d song%s" % (n, "" if n == 1 else "s") if n
          else "examples: already on the card")
    return 0


def songs(card):
    from spad.store import Store
    st = Store(Disk(card))
    if encrypted(st):
        n = len([x for x in st._ls(st.root + "/songs") if "." not in x])
        print("songs on the card: %d, encrypted (tools/vault.py list shows them, with the passphrase)" % n)
        return 0
    idx = st.songs()
    print("songs on the card (%d): %s" % (len(idx), ", ".join(e["t"] for e in idx) or "none"))
    missing = [e["t"] for e in idx if not st.load_song(e["id"])]
    if missing:
        print("!! listed but not readable:", ", ".join(missing))
        return 2
    return 0


def main(argv):
    if len(argv) != 2 or argv[0] not in ("heal", "examples", "list"):
        print(__doc__)
        return 1
    card = argv[1].rstrip("/")
    if not os.path.isdir(os.path.join(card, "picoware")):
        print("no picoware folder on", card)
        return 1
    return {"heal": heal, "examples": examples, "list": songs}[argv[0]](card)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
