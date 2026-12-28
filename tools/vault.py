#!/usr/bin/env python3
"""Open a card that SongPad encrypted, on a computer, with nothing but the passphrase.

    python3 tools/vault.py list /Volumes/PICOCALC          the songs on the card
    python3 tools/vault.py show FILE                       one file's text
    python3 tools/vault.py open /Volumes/PICOCALC  COPY    a plain copy of all of it
    python3 tools/vault.py seal COPY  NEW                  an encrypted copy of a plain one

The card (or folder) that is read is never changed: `open` and `seal` write a new
folder, COPY or NEW, laid out as /picoware/songpad is. To put songs back on a card,
replace its /picoware/songpad folder with such a copy.

The first argument may be the card, its picoware/songpad folder, or any folder with
SongPad's files in it. The passphrase is typed when asked (the safest: it stays out
of the shell's history) or taken from the environment variable SONGPAD_PASSPHRASE.

docs/vault.md describes the format. This file does it with Python's own hashlib, hmac,
base64 and json, as any other program can. Only AES comes from the app
(apps/spad/aes_py.py), because Python has none built in.
"""
import argparse
import base64
import getpass
import hashlib
import hmac
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "apps"))
from spad.aes_py import Aes  # noqa: E402

MAGIC = b"SPV1"
HEAD = 68       # salt 16, rounds 4, wrapped key 32, its check 16: the same in every file
ROUNDS = 12000  # for `seal`: about what a PicoCalc gives itself (it works on them each time it opens)
PLAIN = ("exports",)  # folders of /picoware/songpad that SongPad never encrypts


class Bad(Exception):
    """str() says what is wrong."""


def hkdf(key, salt, info):
    """HKDF with SHA-256 (RFC 5869): 32 bytes to encrypt with, 32 to check with."""
    prk = hmac.new(salt, key, hashlib.sha256).digest()
    t1 = hmac.new(prk, info + b"\x01", hashlib.sha256).digest()
    t2 = hmac.new(prk, t1 + info + b"\x02", hashlib.sha256).digest()
    return t1, t2


def ctr(key, start, data):
    """AES-256 in counter mode: the counter is a 16-byte number, highest byte first."""
    aes, out = Aes(key), bytearray(data)
    for at in range(0, len(out), 16):
        ks = aes.encrypt(((start + at // 16) % (1 << 128)).to_bytes(16, "big"))
        for i in range(min(16, len(out) - at)):
            out[at + i] ^= ks[i]
    return bytes(out)


def head_of(data):
    """The 68 bytes a sealed file begins with, or None when it is not sealed."""
    if data[:4] != MAGIC:
        return None
    try:
        head = base64.b64decode(data[4:4 + 92], validate=True)[:HEAD]
    except ValueError:
        return None
    return head if len(head) == HEAD else None


def card_key(phrase, head):
    """The card's key: what the passphrase unwraps from the 68 bytes. None: not the passphrase."""
    salt, rounds = head[:16], int.from_bytes(head[16:20], "big")
    kek = hashlib.pbkdf2_hmac("sha256", phrase.encode(), salt, rounds, 32)
    ek, mk = hkdf(kek, salt, b"SongPad vault v1 wrap")
    if not hmac.compare_digest(hmac.new(mk, MAGIC + head[:52], hashlib.sha256).digest()[:16], head[52:]):
        return None
    return ctr(ek, 0, head[20:52])


def new_head(phrase, rounds=ROUNDS):
    """(the 68 bytes of a new card key wrapped with this passphrase, the key)."""
    salt, key = os.urandom(16), os.urandom(32)
    kek = hashlib.pbkdf2_hmac("sha256", phrase.encode(), salt, rounds, 32)
    ek, mk = hkdf(kek, salt, b"SongPad vault v1 wrap")
    body = salt + rounds.to_bytes(4, "big") + ctr(ek, 0, key)
    return body + hmac.new(mk, MAGIC + body, hashlib.sha256).digest()[:16], key


def open_file(data, head, key):
    """The text (bytes) of one sealed file."""
    try:
        raw = base64.b64decode(data[4:], validate=True)
    except ValueError:
        raise Bad("not whole (its text is not base64)")
    if data[:4] != MAGIC or len(raw) < HEAD + 32:
        raise Bad("not a sealed file")
    if raw[:HEAD] != head:
        raise Bad("sealed with another card's key")
    fk, fm = hkdf(key, head[:16], b"SongPad vault v1 file")
    if not hmac.compare_digest(hmac.new(fm, raw[:-16], hashlib.sha256).digest()[:16], raw[-16:]):
        raise Bad("not as it was written (damaged, or changed)")
    return ctr(fk, int.from_bytes(raw[HEAD:HEAD + 16], "big"), raw[HEAD + 16:-16])


def seal_file(text, head, key):
    """One file's text (bytes), sealed."""
    fk, fm = hkdf(key, head[:16], b"SongPad vault v1 file")
    start = os.urandom(16)
    raw = head + start + ctr(fk, int.from_bytes(start, "big"), text)
    raw += hmac.new(fm, raw, hashlib.sha256).digest()[:16]
    return MAGIC + base64.b64encode(raw)


# ---- a folder of SongPad's files ---------------------------------------------------
def data_folder(path):
    for sub in ("picoware/songpad", "songpad", ""):
        d = os.path.join(path, sub) if sub else path
        if os.path.isdir(os.path.join(d, "songs")) or os.path.exists(os.path.join(d, "index.json")):
            return d
    raise Bad("No SongPad files in %s" % path)


def files_of(d):
    """(path relative to d, is it one SongPad encrypts) for every file, sorted."""
    out = []
    for base, dirs, names in os.walk(d):
        rel = os.path.relpath(base, d)
        rel = "" if rel == "." else rel
        for n in sorted(names):
            if n.startswith("._") or n == ".DS_Store":
                continue
            p = os.path.join(rel, n)
            out.append((p, n.endswith(".json") and p.split(os.sep)[0] not in PLAIN))
    return sorted(out)


def read(d, rel):
    with open(os.path.join(d, rel), "rb") as f:
        return f.read()


def find_head(d):
    """The 68 bytes of this card: from the settings (or their mark while the card was
    being changed over), the song list, or the first sealed file there is."""
    names = ["settings.json", "index.json"] + [p for p, ours in files_of(d) if ours]
    for rel in names:
        try:
            data = read(d, rel)
        except OSError:
            continue
        head = head_of(data)
        if head:
            return head
        if rel == "settings.json":
            try:
                mark = json.loads(data.decode())["vault"]
                head = base64.b64decode(mark["h"])
                if len(head) == HEAD:
                    return head
            except Exception:
                pass
    return None


def passphrase(twice=False):
    text = os.environ.get("SONGPAD_PASSPHRASE")
    if text is None:
        text = getpass.getpass("Passphrase: ")
        if twice and getpass.getpass("The same again: ") != text:
            raise Bad("The two were not the same")
    return text


def unlock(d):
    head = find_head(d)
    if not head:
        raise Bad("Nothing in %s is encrypted" % d)
    key = card_key(passphrase(), head)
    if not key:
        raise Bad("That is not the passphrase")
    return head, key


def plain_text(d, rel, head, key):
    """A file's text, sealed or not (both are on a card that was being changed over)."""
    data = read(d, rel)
    return open_file(data, head, key) if data[:4] == MAGIC else data


def cmd_list(d, out):
    head, key = unlock(d)
    try:
        index = json.loads(plain_text(d, "index.json", head, key).decode())
    except Exception:
        index = [{"id": n} for n in sorted(os.listdir(os.path.join(d, "songs")))]
    n = 0
    for e in index:
        try:
            song = json.loads(plain_text(d, os.path.join("songs", e["id"], "song.json"), head, key).decode())
            out.write("%s  %s\n" % (e["id"], song.get("title", "?")))
            n += 1
        except Exception as x:
            out.write("%s  cannot be read (%s)\n" % (e.get("id"), x))
    out.write("%d songs\n" % n)
    return 0


def cmd_open(d, to, out):
    if os.path.exists(to):
        raise Bad("%s is there already: name a folder that is not" % to)
    head, key = unlock(d)
    done = bad = 0
    for rel, ours in files_of(d):
        data = read(d, rel)
        if ours and data[:4] == MAGIC:
            try:
                data = open_file(data, head, key)
                done += 1
            except Bad as x:
                out.write("!! %s: %s. Copied as it is.\n" % (rel, x))
                bad += 1
        elif ours and rel == "settings.json":
            try:  # (a card that was being changed over: the copy is plain, so no mark)
                cfg = json.loads(data.decode())
                if cfg.pop("vault", None):
                    data = json.dumps(cfg).encode()
            except Exception:
                pass
        os.makedirs(os.path.dirname(os.path.join(to, rel)), exist_ok=True)
        with open(os.path.join(to, rel), "wb") as f:
            f.write(data)
    for sub in ("songs", "ideas", "exports"):
        os.makedirs(os.path.join(to, sub), exist_ok=True)
    out.write("%s: %d files opened%s. Nothing on %s was changed.\n"
              % (to, done, ", %d could not be" % bad if bad else "", d))
    return 2 if bad else 0


def cmd_seal(d, to, rounds, out):
    if os.path.exists(to):
        raise Bad("%s is there already: name a folder that is not" % to)
    if find_head(d):
        raise Bad("%s is encrypted already" % d)
    text = passphrase(twice=True)
    if len(text) < 8:
        raise Bad("A passphrase needs 8 characters or more")
    head, key = new_head(text, rounds)
    done = 0
    for rel, ours in files_of(d):
        data = read(d, rel)
        if ours:
            data.decode()  # (SongPad's files are text: anything else is not one of them)
            data = seal_file(data, head, key)
            done += 1
        os.makedirs(os.path.dirname(os.path.join(to, rel)), exist_ok=True)
        with open(os.path.join(to, rel), "wb") as f:
            f.write(data)
    for sub in ("songs", "ideas", "exports"):
        os.makedirs(os.path.join(to, sub), exist_ok=True)
    if not os.path.exists(os.path.join(to, "settings.json")):  # (what tells SongPad to ask)
        with open(os.path.join(to, "settings.json"), "wb") as f:
            f.write(seal_file(b"{}", head, key))
        done += 1
    out.write("%s: %d files encrypted. SongPad will ask for the passphrase.\n" % (to, done))
    return 0


def cmd_show(path, out):
    with open(path, "rb") as f:
        data = f.read()
    head = head_of(data)
    if not head:
        raise Bad("%s is not encrypted" % path)
    key = card_key(passphrase(), head)
    if not key:
        raise Bad("That is not the passphrase")
    out.write(open_file(data, head, key).decode() + "\n")
    return 0


def main(argv=None, out=sys.stdout):
    ap = argparse.ArgumentParser(description="Open a card that SongPad encrypted, with its passphrase.")
    ap.add_argument("what", choices=("list", "show", "open", "seal"))
    ap.add_argument("where", help="the card or folder (for show: one file)")
    ap.add_argument("to", nargs="?", help="for open and seal: the folder to write")
    ap.add_argument("--rounds", type=int, default=ROUNDS,
                    help="for seal: rounds of work on the passphrase (%d)" % ROUNDS)
    args = ap.parse_args(argv)
    try:
        if args.what == "show":
            return cmd_show(args.where, out)
        if args.what in ("open", "seal") and not args.to:
            ap.error("and the folder to write?")
        d = data_folder(args.where)
        if args.what == "list":
            return cmd_list(d, out)
        if args.what == "open":
            return cmd_open(d, args.to, out)
        if not 1000 <= args.rounds <= 1600000:
            raise Bad("SongPad opens cards of 1000 to 1600000 rounds")
        return cmd_seal(d, args.to, args.rounds, out)
    except Bad as x:
        sys.stderr.write("%s\n" % x)
        return 2
    except (OSError, UnicodeDecodeError) as x:
        sys.stderr.write("%s: %s\n" % (type(x).__name__, x))
        return 2


if __name__ == "__main__":
    sys.exit(main())
