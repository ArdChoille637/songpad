# The screens of the encryption (vault.py seals and opens the files, convert.py changes
# a card over). At the start, when the card is encrypted: "The card is encrypted", and
# nothing opens until the passphrase is right. From Settings > Encrypt the card:
# turning it on (a passphrase, typed twice, then every file is sealed), a check of all
# files, or turning it off (with the passphrase, every file is made plain again).
#
# The passphrase is kept nowhere. While a card is changed over, the settings carry a
# mark: {"vault": {"st": "on" or "off", "h": the 68 bytes of the card's key, base64}}.
# If the power goes, SongPad finds the mark when it next opens, asks for the
# passphrase and goes on where it stopped. With the mark gone, the change is complete.
from binascii import a2b_base64, b2a_base64
from picoware.system.buttons import BUTTON_BACK, BUTTON_C, BUTTON_O
from spad import vault
from spad import blades as bl
from spad.ui import V, FG, YELLOW, SELECT

WITH = ("convert",)  # (vault.py and crypt.py stay: the store works with their keys)
SLICE = 60     # ms of work between two looks at the keys
SECONDS = 2    # how long the passphrase is worked on when SongPad opens
SHORT = 8      # characters a passphrase needs


def enter(a):
    st = a.store
    a.vt = q = {"gate": st.need and not st.box, "why": "", "pct": -1, "shown": 0, "job": None,
                "s": None}
    q["head"], q["st"], q["more"] = state(a)
    if q["gate"]:
        if not q["head"]:
            raise ValueError("vault")  # (nothing tells the card's key: stay shut)
        q["m"] = "gate"
    elif not st.box:
        q["m"] = "intro"
    else:  # (a change that stopped half way is finished before anything else)
        q["head"], q["more"] = st.box.head, []
        q["m"] = "rest" if q["st"][:1] == ">" else "on"


def state(a):
    """(the 68 bytes every sealed file of this card begins with, where the card
    stands: "on", ">on" being turned on, ">off" being turned off, and the same bytes
    as other files have them, should the first be damaged). (None, "", []) when the
    card is not encrypted."""
    found, way = [], "on"
    v = a.cfg.get("vault")
    if isinstance(v, dict) and v.get("st") in ("on", "off"):
        try:
            head = a2b_base64(v["h"])
            if len(head) == vault.HEAD:
                found.append(head)
                way = ">" + v["st"]
        except Exception:
            pass
    st, seen = a.store, 0
    for name in ("/settings.json", "/index.json", ""):
        try:
            if not name:  # one of the two is damaged or gone: a song's file tells it too
                if seen > 1:
                    break
                name = "/songs/%s/song.json" % sorted(st._ls(st.root + "/songs"))[0]
            head = st.st.exists(st.root + name) and vault.head_of(
                st.st.read(st.root + name, "rb", 0, vault.AT))
            if head:
                seen += 1
                if head not in found:
                    found.append(head)
        except Exception:
            pass
    if not found:
        return None, "", found
    return found[0], way, found[1:]


def mark(a, way):
    a.cfg["vault"] = {"st": way, "h": str(b2a_base64(a.vt["head"], newline=False), "ascii")}
    if a.store.save_settings(a.cfg):
        return True
    a.cfg.pop("vault", None)
    return False


def leave(a, msg=""):
    """Out of these screens: on into SongPad when it was shut, else back to Settings."""
    gate = a.vt["gate"]
    a.vt = None
    if gate:
        a.mode, a.stack = "blades", []
        a.lk = bool(a.cfg.get("lock"))
        if a.lk:  # the six-digit code is the second step
            if not a.go("lock", False):
                a.vm.back()
                return
        else:
            a.start_anim("intro")
        if a.store.lost_cfg:
            msg = "Settings unreadable: defaults used"
    else:
        a.back()
    if msg:
        a.flash(msg)


def pace(a):
    """Rounds that take this device about SECONDS."""
    s, t0, k = vault.Stretch("pace", bytes(16), 1 << 30), a.now(), 0
    while a.since(t0) < 200 and k * 5 * SECONDS < vault.HIGH:
        s.step(50)
        k += 50
    return max(vault.LOW, min(vault.HIGH, k * 5 * SECONDS))


def slow(a, phrase, then, salt=None, n=0):
    """Start working on a typed passphrase; after() goes on when it is done."""
    q = a.vt
    head = q["head"]
    q["s"] = vault.Stretch(phrase, salt or head[:16], n or vault.rounds(head))
    q["m"], q["then"], q["pct"], q["shown"], q["why"] = "wait", then, -1, 0, ""


def typed(a, text):
    q = a.vt
    m = q["m"]
    if m == "gate" or m == "on":  # to open SongPad, or to turn the encryption off
        q["ph"] = text
        slow(a, text, "open" if m == "gate" else "off")
    elif "p1" not in q:
        if len(text) < SHORT:
            q["why"] = "A passphrase needs %d characters or more." % SHORT
            return
        q["p1"] = text
        a.ask("The same passphrase again", "", lambda t: typed(a, t), 64, False)
    elif text != q.pop("p1"):
        q["why"] = "The two were not the same. Nothing was changed."
    else:
        try:
            ok = vault.check()
        except Exception as e:
            print("[SongPad] vault check", type(e).__name__, e)
            ok = False
        if not ok:
            q["why"] = "This Picoware cannot encrypt. Nothing was changed."
            return
        q["salt"] = vault.rand(16)
        slow(a, text, "make", q["salt"], pace(a))


def after(a):
    """The passphrase has been worked on."""
    q, st = a.vt, a.store
    s, q["s"] = q["s"], None
    then = q["then"]
    if then == "make":
        q["head"], box = vault.make(s.key(), q["salt"], s.n)
        if not mark(a, "on"):
            q["m"], q["why"] = "intro", "Could not save: is the card full? Nothing was changed."
            return
        st.box, st.need = box, True
        work(a, True)
        return
    key, was = s.key(), q["head"]
    box = vault.unwrap(key, was)
    while not box and q["more"]:  # (or is the file that told the card's key damaged?)
        q["head"] = q["more"].pop(0)
        if q["head"][:20] != was[:20]:  # another salt: the slow work once more
            slow(a, q["ph"], then)
            q["pct"] = 0
            return
        box = vault.unwrap(key, q["head"])
    q["ph"] = None
    if not box:
        if then == "open":
            q["head"], q["st"], q["more"] = state(a)
        q["m"], q["why"] = ("gate" if then == "open" else "on"), "That is not the passphrase."
        return
    if then == "off":
        st.plain = True
        if not mark(a, "off"):
            st.plain = False
            q["m"], q["why"] = "on", "Could not save: is the card full? Nothing was changed."
            return
        work(a, False)
        return
    st.box, st.lost_cfg = box, False
    a.cfg = st.settings()
    way = state(a)[1]  # (the mark is read again, now with the keys)
    if way == ">on":
        work(a, True)
    elif way == ">off":
        st.plain = True
        work(a, False)
    else:
        leave(a)


def work(a, seal, look=False):
    from spad.convert import Convert
    q = a.vt
    q["job"] = Convert(a.store, seal, look)
    q["total"] = max(1, len(a.store._ls(a.store.root + "/songs")))
    q["m"], q["pct"], q["shown"], q["why"] = "work", -1, 0, ""


def finished(a):
    q, st = a.vt, a.store
    job, q["job"] = q["job"], None
    was = a.cfg.pop("vault", None)
    for again in (True, False):  # the last file: sealed, or plain and without the mark
        st._last = {}
        ok = st.save_settings(a.cfg)
        try:
            st.unsealed(st.root + "/settings.json")
        except MemoryError:
            raise
        except Exception:
            ok = False
        if ok:
            break
    if not ok:
        if was:
            a.cfg["vault"] = was
        stuck(a)
        return
    if not job.seal:
        st.box, st.plain, st.need = None, False, False
    q["m"], q["res"] = "done", (job.seal, job.look, job.files, job.bad)


def stuck(a):
    q = a.vt
    q["job"] = None
    q["m"] = "stuck"


def tick(a):
    q = a.vt
    if not q or q["pct"] < 0:  # (first the empty bar is put on the screen)
        return
    m = q["m"]
    if m == "wait":
        s, t0 = q["s"], a.now()
        while not s.step(50):
            if a.since(t0) >= SLICE:
                q["pct"] = 100 * (s.n - s.left) // s.n
                break
        else:
            after(a)
            a.dirty = True
            return
    elif m == "work":
        job, t0 = q["job"], a.now()
        try:
            while not job.step():
                if a.since(t0) >= SLICE:
                    q["pct"] = min(99, 100 * job.songs // q["total"])
                    break
            else:
                finished(a)
                a.dirty = True
                return
        except MemoryError:
            raise
        except Exception as e:
            print("[SongPad] vault:", type(e).__name__, e)
            stuck(a)
            a.dirty = True
            return
    else:
        return
    if q["pct"] >= q["shown"] + 4:
        a.dirty = True


def text(a, y, words, col=FG):
    for part in bl.wrap(words, a.cols - 4):
        a.t(V(12, y), part, col)
        y += a.lh
    return y + 8


def bar(a, title, words):
    q = a.vt
    q["pct"] = q["shown"] = max(0, q["pct"])
    a.begin(title, "")
    y, wd = a.H // 2 - 14, a.W - 40
    a.d.fill_rectangle(V(20, y), V(wd, 16), bl.shade(a.accent(), 40))
    a.d.fill_rectangle(V(20, y), V(max(2, wd * q["pct"] // 100), 16), a.accent())
    text(a, y + 30, words, bl.MUTED)


def draw(a):
    q = a.vt
    m = q["m"]
    y = a.body_top + 6
    if m == "wait":
        bar(a, "One moment", "Working on the passphrase. It is slow on purpose: so is "
                             "every guess of somebody who has the card.")
    elif m == "work":
        job = q["job"]
        bar(a, "Checking the files" if job.look else "Encrypting the card" if job.seal
            else "Taking the encryption off",
            "%d files. Leave the PicoCalc switched on: if the power goes, SongPad goes on "
            "from here when it next opens." % job.files)
    elif m == "gate":
        a.begin("The card is encrypted", "Enter type the passphrase  Back")
        y = text(a, y, "The songs on this card open with your passphrase.")
        if q["st"] != "on":
            y = text(a, y, "The card was being changed over when SongPad last closed. "
                           "That goes on once the passphrase is in.", bl.MUTED)
        if q["why"]:
            y = text(a, y, q["why"], YELLOW)
            text(a, y, "Capitals and spaces count.", bl.MUTED)
    elif m == "intro":
        a.begin("Encrypt the card", "Enter choose a passphrase  Back")
        y = text(a, y, "Every song, idea, set, old version and the settings are kept on "
                       "the card encrypted (AES-256). SongPad asks for your passphrase each "
                       "time it opens. It is kept nowhere.")
        y = text(a, y, "Without it nobody reads them: not a computer, not Picoware's file "
                       "manager. Forget it, and only a backup brings the songs back, so "
                       "make one first (Packs + backup).")
        if q["why"]:
            text(a, y, q["why"], YELLOW)
        else:
            text(a, y, "Four words or more make a good one. Not encrypted: what you "
                       "export, and WAV files.", bl.MUTED)
    elif m == "on":
        a.begin("The card is encrypted", "O turn it off  C check the files  Back")
        y = text(a, y, "Every song, idea, set, old version and the settings are kept "
                       "encrypted. SongPad asks for the passphrase when it opens.")
        y = text(a, y, "Not encrypted: text you export, song packs and backups made "
                       "without a song key, WAV files and their waveforms.", bl.MUTED)
        if q["why"]:
            text(a, y, q["why"], YELLOW)
        else:
            text(a, y, "For another passphrase: turn it off, then on again.", bl.MUTED)
    elif m == "rest":
        a.begin("Not finished", "Enter go on  Back")
        y = text(a, y, "The card was being changed over, and that did not finish. Nothing "
                       "is lost: SongPad reads both kinds of file.")
        text(a, y, "Enter goes on with it.", bl.MUTED)
    elif m == "stuck":
        a.begin("The card stopped writing", "Enter")
        y = text(a, y, "Not every file could be changed. Nothing is lost: SongPad reads "
                       "both kinds, and goes on with the rest when it next opens.", YELLOW)
        text(a, y, "Is the card full, or loose?", bl.MUTED)
    else:  # done
        seal, look, files, bad = q["res"]
        if look:
            a.begin("The files were checked", "Enter")
            y = text(a, y, "%d files open with this card's key." % files)
        elif seal:
            a.begin("The card is encrypted", "Enter")
            y = text(a, y, "%d files were encrypted. From now on SongPad asks for the "
                           "passphrase when it opens." % files)
            y = text(a, y, "Keep it where you keep passwords. If it is forgotten, nobody "
                           "can open the card, and only a backup brings the songs back.")
        else:
            a.begin("The encryption is off", "Enter")
            y = text(a, y, "%d files are plain again. SongPad opens without a passphrase." % files)
        if bad:
            text(a, y, "%d files could not be read and were left as they are. An old "
                       "version of the song may still have what was in them." % bad, YELLOW)
    a.end()


def key(a, b):
    q = a.vt
    m = q["m"]
    if m == "gate":
        if b in SELECT:
            a.ask("Passphrase", "", lambda t: typed(a, t), 64, False)
        elif b == BUTTON_BACK:
            a.vm.back()  # (out of SongPad: the card stays shut)
    elif m == "intro":
        if b in SELECT:
            q.pop("p1", None)
            q["why"] = ""
            a.ask("A new passphrase", "", lambda t: typed(a, t), 64, False)
        elif b == BUTTON_BACK:
            leave(a)
    elif m == "on":
        if b == BUTTON_O:
            a.ask("Passphrase, to turn it off", "", lambda t: typed(a, t), 64, False)
        elif b == BUTTON_C:
            work(a, True, True)
        elif b == BUTTON_BACK or b in SELECT:
            leave(a)
    elif m == "rest":
        if b in SELECT:
            a.store.plain = q["st"] == ">off"
            work(a, q["st"] == ">on")
        elif b == BUTTON_BACK:
            leave(a)
    elif m == "wait":
        if b == BUTTON_BACK:  # (nothing has been changed yet)
            q["s"], q["pct"] = None, -1
            q["m"] = "gate" if q["then"] == "open" else "on" if q["then"] == "off" else "intro"
    elif m == "stuck":
        if b in SELECT or b == BUTTON_BACK:
            if q["gate"]:
                a.vm.back()
            else:
                leave(a, "Not finished: it goes on next time")
    elif m == "done":
        if b in SELECT or b == BUTTON_BACK:
            seal, look = q["res"][0], q["res"][1]
            leave(a, "" if q["gate"] or look else "The card is encrypted" if seal else "The encryption is off")
