# Changing a card over: every file of SongPad's sealed (the encryption is turned on)
# or made plain again (off). One folder or one file at a step, so that a bar can move
# and nothing but the names of one folder is held in memory.
#
# The power can go at any step. A file is either still as it was or already changed,
# the store reads both while it has the keys, and a mark in the settings says which
# way the change was going: scr_vault.py picks it up again when SongPad next opens.
# The settings file is not touched here: it is the first or the last, and the screen
# writes it.
#
# Each file is read again after it is written. A file that cannot be read before it is
# changed (damaged earlier) is counted and left as it is. Pure logic.
import hashlib


class Convert:
    def __init__(self, store, seal, look=False):
        self.s = store
        self.seal = seal    # True: plain files are sealed. False: sealed files made plain.
        self.look = look    # also open every file that is already as wanted (a check)
        self.dirs = [store.root]
        self.names = []
        self.d = ""
        self.files = 0      # files changed, or looked at
        self.bad = 0        # files that could not be read
        self.songs = 0      # song folders gone through (for the bar)

    def step(self):
        """True when there is nothing left to do."""
        s = self.s
        if self.names:
            self.file(self.d + "/" + self.names.pop())
            return False
        if not self.dirs:
            return True
        self.d = d = self.dirs.pop()
        if d.startswith(s.root + "/songs/") and d.count("/") == s.root.count("/") + 2:
            self.songs += 1
        for name in s._ls(d):
            if name.endswith(".json"):
                if d != s.root or name != "settings.json":
                    self.names.append(name)
            elif "." not in name and (d != s.root or name != "exports"):
                self.dirs.append(d + "/" + name)
        return False

    def file(self, p):
        s = self.s
        try:
            sealed = bytes(s.st.read(p, "rb", 0, 4)) == b"SPV1"
            if sealed == self.seal and not self.look:
                return
            raw, n = s.unsealed(p)  # (a sealed file that does not open raises here)
            if sealed == self.seal:
                self.files += 1
                return
            was = hashlib.sha256(memoryview(raw)[:n]).digest()
            text = str(memoryview(raw)[:n], "utf-8")
            raw = None
        except MemoryError:
            raise
        except Exception:
            self.bad += 1
            return
        for again in (True, False):
            ok = s.write_data(p, text) if self.seal else s.write_text(p, text)
            try:
                raw, n = s.unsealed(p)
                if ok and hashlib.sha256(memoryview(raw)[:n]).digest() == was:
                    self.files += 1
                    s._last.pop(p, None)
                    return
            except MemoryError:
                raise
            except Exception:
                pass
            raw = None
        raise OSError("the card stopped writing")
