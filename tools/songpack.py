#!/usr/bin/env python3
"""Read and make SongPad song packs and backups (.spk) on a computer.

    python3 tools/songpack.py show  Song.spk             the songs in a pack, as text
    python3 tools/songpack.py lines Song.spk             what is in it, as JSON Lines
    python3 tools/songpack.py make  lines.jsonl New.spk  a pack from such lines
    python3 tools/songpack.py key                        a new song key
    python3 tools/songpack.py join  note.txt backup.spk  a backup from the text of its QR codes
    python3 tools/songpack.py parts backup.spk           that text, one part on a line

`show` and `lines` also read the text of the QR codes itself (a note copied from a
phone), and --size large, middle or small cuts `parts` as SongPad's three sizes of
codes do.

An encrypted pack needs the song key it was made with: --key ABCDE-FGHIJ-..., or the
environment variable SONGPAD_KEY, or type it when asked (the safest: it stays out of
the shell's history). `make` encrypts when it has a key.

docs/song-pack.md describes the format. This file reads and writes it with Python's
own zlib, hashlib, hmac, base64 and json, as any other program can. Only AES comes
from the app (apps/spad/seal.py), because Python has none built in.
"""
import argparse
import base64
import getpass
import hashlib
import hmac
import json
import os
import re
import sys
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "apps"))
from spad import seal  # noqa: E402

MAGIC, HEAD, TAG = b"SPK1", 21, 32
MOST = 4 << 20   # SongPad reads no pack that is larger, packed or unpacked
LINE = 1 << 16   # ...and no line that is longer
B32 = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"
# characters in one QR code of SongPad's three sizes (versions 12, 19 and 32, lowest
# error correction, capitals and digits)
SIZES = {"large": 535, "middle": 1153, "small": 2840}


class Bad(Exception):
    """This is not a pack that can be read. str() says why."""


def pack_keys(key, salt):
    """HKDF with SHA-256 (RFC 5869): 32 bytes to encrypt with, 32 to sign with."""
    prk = hmac.new(salt, key.encode(), hashlib.sha256).digest()
    out, t, i = b"", b"", 1
    while len(out) < 64:
        t = hmac.new(prk, t + b"SongPad pack v1" + bytes((i,)), hashlib.sha256).digest()
        out += t
        i += 1
    return out[:32], out[32:64]


def is_encrypted(data):
    if len(data) < HEAD + TAG or data[:4] != MAGIC:
        raise Bad("This is not a song pack")
    if data[4] > 1:
        raise Bad("This pack is from a newer SongPad")
    return data[4] == 1


def read_pack(data, key=None):
    """The lines of a pack (each a dict, the first one its header). Bad if the file is
    not whole, was changed, or was made with another key."""
    if len(data) > MOST:
        raise Bad("This pack is too large")
    enc = is_encrypted(data)
    head, tag, body = data[:-TAG], data[-TAG:], bytearray(data[HEAD:-TAG])
    if enc:
        if not key:
            raise Bad("This pack needs its song key")
        ek, mk = pack_keys(key, data[5:HEAD])
        if not hmac.compare_digest(hmac.new(mk, head, hashlib.sha256).digest(), tag):
            raise Bad("Wrong song key, or the file is damaged")
        seal.Ctr(ek, plain=True).run(body)
    elif not hmac.compare_digest(hashlib.sha256(head).digest(), tag):
        raise Bad("This pack is damaged")
    try:
        z = zlib.decompressobj()
        text = z.decompress(bytes(body), MOST + 1)
        if len(text) > MOST:
            raise Bad("This pack is too large")
        if not z.eof:
            raise Bad("This pack cannot be read (it stops too soon)")
        lines = []
        for raw in text.split(b"\n"):
            if len(raw) > LINE:
                raise Bad("A line in this pack is too long")
            o = json.loads(raw.decode()) if raw.strip() else None
            if isinstance(o, dict):
                lines.append(o)
    except (zlib.error, ValueError) as e:
        raise Bad("This pack cannot be read (%s)" % type(e).__name__)
    if not lines or lines[0].get("songpad") != 1:
        raise Bad("This pack is from a newer SongPad")
    return lines


def write_pack(lines, key=None, salt=None):
    """The bytes of a pack with these lines (dicts). With a key it is encrypted."""
    if not lines or lines[0].get("songpad") != 1:
        lines = [{"songpad": 1, "kind": "songs", "made": "songpack.py",
                  "songs": len([o for o in lines if "song" in o])}] + list(lines)
    text = b""
    for n, o in enumerate(lines):
        raw = json.dumps(o, ensure_ascii=False, separators=(",", ":")).encode() + b"\n"
        if len(raw) > LINE:
            raise Bad("Line %d is too long for SongPad (%d bytes, at most %d)" % (n + 1, len(raw), LINE))
        text += raw
    if len(text) > MOST:
        raise Bad("That is more than SongPad reads (%d bytes, at most %d)" % (len(text), MOST))
    # looks back 8 KB at most (the 13): the PicoCalc keeps that much in memory to unpack it
    z = zlib.compressobj(9, zlib.DEFLATED, 13)
    body = bytearray(z.compress(text) + z.flush())
    if key:
        salt = salt or os.urandom(16)
        ek, mk = pack_keys(key, salt)
        seal.Ctr(ek, plain=True).run(body)
        head = MAGIC + b"\x01" + salt + bytes(body)
        return head + hmac.new(mk, head, hashlib.sha256).digest()
    head = MAGIC + b"\x00" + bytes(16) + bytes(body)
    return head + hashlib.sha256(head).digest()


# ---- the text of the QR codes -------------------------------------------------------
# A part is  SPB1 iiii nn NN data cccc  without the spaces: which backup, which part
# and of how many (two base32 digits each), bytes in base32, 4 characters of check.
def _b32(data):
    return base64.b32encode(data).decode().rstrip("=")


def _two(n):
    return B32[n >> 5] + B32[n & 31]


def _check(body):
    return _b32(hashlib.sha256(body.encode()).digest()[:3])[:4]


def cut_parts(data, chars=SIZES["middle"]):
    """The file as text parts of at most `chars` characters each."""
    per = (chars - 16) // 8 * 5
    total = max(1, -(-len(data) // per))
    if per < 5 or total > 1023:
        raise Bad("That makes too many parts")
    which = _b32(data[-3:])[:4]
    out = []
    for k in range(1, total + 1):
        body = which + _two(k) + _two(total) + _b32(data[(k - 1) * per:k * per])
        out.append("SPB1" + body + _check(body))
    return out


def _part(body):
    """(which backup, part, of how many, characters of data) if this is a whole part
    without its mark."""
    if len(body) < 14 or _check(body[:-4]) != body[-4:]:
        return None
    k, total = (B32.index(body[i]) * 32 + B32.index(body[i + 1]) for i in (4, 6))
    return (body[:4], k, total, body[8:-4]) if 1 <= k <= total else None


def join_parts(text):
    """The file that the parts in this text hold. They may come in any order, with line
    breaks inside them, in small letters, some twice, with other words between them."""
    if isinstance(text, bytes):
        text = text.decode("utf-16" if text[:2] in (b"\xff\xfe", b"\xfe\xff") else "latin-1")
    found = {}
    for chunk in re.split(r"S\s*P\s*B\s*1", text.replace("\0", "").upper())[1:]:
        body, got = "", None
        for piece in re.findall(r"[A-Z2-7]+|[^A-Z2-7]", chunk):
            if piece[0] in B32:
                body += piece
            else:  # a space, a line break, a full stop: the part may end here, or go on
                got = _part(body)
                if got:
                    break
        # (the S, P and B of the next part's mark are letters too)
        got = got or _part(body) or _part(body[:-3])
        if got:
            found.setdefault((got[0], got[2]), {}).setdefault(got[1], got[3])
    if not found:
        raise Bad("No backup parts in this file")
    whole = [w for w in found if len(found[w]) == w[1]]
    if len(whole) > 1:
        raise Bad("Two backups in this file: keep one")
    if not whole:
        which = max(found, key=lambda w: len(found[w]))
        miss = [str(k) for k in range(1, which[1] + 1) if k not in found[which]]
        raise Bad("Missing: part%s %s of %d" % ("" if len(miss) == 1 else "s", ", ".join(miss), which[1]))
    have, total = found[whole[0]], whole[0][1]
    if total > 1 and (len(set(len(have[k]) for k in range(1, total))) > 1 or len(have[1]) % 8
                      or len(have[total]) > len(have[1])):
        raise Bad("These parts do not fit together")
    try:
        return b"".join(base64.b32decode(have[k] + "=" * (-len(have[k]) % 8))
                        for k in range(1, total + 1))
    except ValueError:
        raise Bad("These parts do not fit together")


def show(lines):
    """The songs as text: chords over the words, the sections in playing order. Of a
    backup also its sets, ideas and settings."""
    out, secs, order, tabs = [], {}, [], []
    titles, sets, ideas, cfg = {}, [], [], []

    def flush():
        for cid in order:
            sec = secs.get(cid)
            if not sec:
                continue
            out.append("")
            out.append("[%s]" % (sec.get("label") or sec.get("type") or "Section"))
            for ln in sec.get("lines") if isinstance(sec.get("lines"), list) else ():
                if not isinstance(ln, dict):
                    continue
                top, cs = "", ln.get("c") if isinstance(ln.get("c"), list) else []
                for col, name in sorted((c[0], str(c[1])) for c in cs if isinstance(c, list)
                                        and len(c) == 2 and type(c[0]) is int):
                    top = (top.ljust(col) if len(top) < col else top + " " if top else top) + name
                if top:
                    out.append(top)
                out.append(str(ln.get("t", "")))
        if tabs:
            out.extend(["", "[Tabs]"] + tabs)
        secs.clear()
        del order[:], tabs[:]

    for o in lines:
        if "song" in o and isinstance(o["song"], dict):
            flush()
            s = o["song"]
            if out:
                out.append("")
            title = str(s.get("title", "Untitled"))
            if isinstance(s.get("id"), str):
                titles[s["id"]] = title
            out += [title, "=" * len(title),
                    "Key %s %s, %s bpm, %s%s" % (s.get("key", "C"), s.get("mode", "major"),
                                                s.get("tempo", 100), s.get("time", "4/4"),
                                                ", capo %s" % s["capo"] if s.get("capo") else "")]
            order.extend(c for c in (s.get("order") if isinstance(s.get("order"), list) else ())
                         if isinstance(c, str))
        elif isinstance(o.get("section"), dict):
            if isinstance(o["section"].get("id"), str):
                secs[o["section"]["id"]] = o["section"]
        elif isinstance(o.get("tab"), dict):
            t = o["tab"]
            bars = t.get("bars") if isinstance(t.get("bars"), list) else []
            tabs.append("%s (%s, %d bars)" % (t.get("name", "Tab"), t.get("inst", "?"), len(bars)))
        elif isinstance(o.get("set"), dict):
            ids = o["set"].get("songs") if isinstance(o["set"].get("songs"), list) else []
            sets.append("%s: %s" % (o["set"].get("name", "Set"), ", ".join(
                titles.get(i, "?") if isinstance(i, str) else "?" for i in ids) or "(empty)"))
        elif isinstance(o.get("idea"), dict):
            ideas.append("%s  %s" % (o["idea"].get("ym", "?"), o["idea"].get("text", "")))
        elif isinstance(o.get("settings"), dict):
            cfg.append(", ".join("%s %s" % (k, v) for k, v in sorted(o["settings"].items())))
    flush()
    for name, rows in (("Sets", sets), ("Ideas", ideas), ("Settings", cfg)):
        if rows:
            out += ["", name, "=" * len(name)] + rows
    return "\n".join(out) + "\n"


def the_key(args, ask):
    text = args.key or os.environ.get("SONGPAD_KEY")
    if not text and ask:
        text = getpass.getpass("Song key: ")
    if not text:
        return None
    key = seal.key_ok(text)
    if not key:
        raise Bad("That is not a whole song key (25 letters and digits, the last one checks the rest)")
    return key


def main(argv=None, out=sys.stdout):
    ap = argparse.ArgumentParser(description="Read and make SongPad song packs and backups (.spk).")
    ap.add_argument("what", choices=("show", "lines", "make", "key", "join", "parts"))
    ap.add_argument("file", nargs="?", help="the pack (for make: the JSON Lines to pack; "
                                            "for join: the text of the QR codes)")
    ap.add_argument("to", nargs="?", help="for make and join: the pack to write")
    ap.add_argument("--key", help="the song key (or SONGPAD_KEY, or type it when asked)")
    ap.add_argument("--size", choices=sorted(SIZES), default="middle",
                    help="for parts: the size of SongPad's QR codes to cut for")
    args = ap.parse_args(argv)
    try:
        if args.what == "key":
            out.write(seal.show_key(seal.new_key()) + "\n")
            return 0
        if not args.file or (args.what in ("make", "join") and not args.to):
            ap.error("which file?")
        if args.what == "make":
            lines = []
            with open(args.file, encoding="utf-8") as f:
                for n, raw in enumerate(f):
                    if raw.strip():
                        try:
                            o = json.loads(raw)
                        except ValueError as e:
                            raise Bad("Line %d is not JSON: %s" % (n + 1, e))
                        if not isinstance(o, dict):
                            raise Bad("Line %d is not a JSON object" % (n + 1))
                        lines.append(o)
            key = the_key(args, False)
            data = write_pack(lines, key)
            with open(args.to, "wb") as f:
                f.write(data)
            out.write("%s: %d bytes, %s\n" % (args.to, len(data),
                                             "encrypted" if key else "not encrypted"))
            return 0
        with open(args.file, "rb") as f:
            data = f.read(4 * MOST)
        if data[:4] != MAGIC and (args.what == "join" or re.search(rb"(?i)S\s*P\s*B\s*1", data.replace(b"\0", b""))):
            data = join_parts(data)  # the text of the QR codes
        if args.what == "join":
            is_encrypted(data)  # (Bad if what came out is no pack)
            with open(args.to, "wb") as f:
                f.write(data)
            out.write("%s: %d bytes\n" % (args.to, len(data)))
            return 0
        if args.what == "parts":
            is_encrypted(data)
            out.write("\n".join(cut_parts(data, SIZES[args.size])) + "\n")
            return 0
        lines = read_pack(data, the_key(args, True) if is_encrypted(data) else None)
        if args.what == "show":
            out.write(show(lines))
        else:
            for o in lines:
                out.write(json.dumps(o, ensure_ascii=False) + "\n")
        return 0
    except (Bad, OSError) as e:
        sys.stderr.write("songpack: %s\n" % e)
        return 1


if __name__ == "__main__":
    sys.exit(main())
