# Song packs and backups (`.spk`), format 1

A song pack is one file with one or more songs in it: the words, the chords, the tabs
and the song's settings. SongPad writes one from Song > Export and reads one from
Settings > Packs + backup. A backup is a pack of everything on the card, which SongPad
can also show as QR codes for a phone (see the end of this page). The format is open,
so that a co-writer's program, a DAW plugin or a script can read and write the same
files. `tools/songpack.py` does it in Python with nothing but the standard library and
AES.

Everything in it is a standard: zlib (RFC 1950 and 1951), JSON Lines, SHA-256, HMAC
(RFC 2104), HKDF (RFC 5869) and AES-256 in counter mode (FIPS 197, SP 800-38A).

## The file

| Bytes | What |
| --- | --- |
| 4 | `SPK1` |
| 1 | flags: `0` = not encrypted, `1` = encrypted. A reader refuses any other value |
| 16 | salt: random in an encrypted pack, zeros otherwise |
| the rest but 32 | the body |
| 32 | the tag |

**Body.** A zlib stream of UTF-8 text, one JSON object per line (see below). In an
encrypted pack the zlib stream is encrypted with AES-256 in counter mode. The counter
block is a 16-byte number, highest byte first, that starts at 0 and goes up by one for
every 16 bytes.

**Tag.** In a pack that is not encrypted: SHA-256 of every byte before the tag. In an
encrypted one: HMAC-SHA-256 of every byte before the tag (the encrypted bytes, not the
text). A reader checks the tag first, and reads nothing from a body whose tag is wrong.
A tag that does not fit means the file was cut or changed or, for an encrypted pack,
that the key is another one.

**Keys.** A pack is encrypted with a *song key*, which people share once and keep in
their password manager. From it and the pack's salt come 64 bytes:

    HKDF-SHA-256(key material = the song key's 25 characters as ASCII, capitals, no dashes,
                 salt = the pack's 16 salt bytes,
                 info = "SongPad pack v1",
                 length = 64)

The first 32 bytes are the AES key, the last 32 the HMAC key. A new salt for every pack
means that no two packs are encrypted with the same key and counter.

## The song key

25 characters from `ABCDEFGHIJKLMNOPQRSTUVWXYZ234567` (base32, RFC 4648), shown in
fives: `ABCDE-FGHIJ-KLMNO-PQRST-UVWXY`. The first 24 are 15 random bytes (120 bits).
The last one catches a typing mistake: take the first byte of the SHA-256 of the first
24 characters (as ASCII), keep its lowest 5 bits, and look that up in the alphabet.

When a key is typed, dashes and spaces are dropped, small letters become capitals, and
`0`, `1` and `8` are read as `O`, `I` and `B`, which the alphabet does not have.

Whoever has the key can read every pack made with it and can make packs that look like
yours. A pack is as secret as its key is kept, no more.

## The lines

The first line is the header. Then, for each song, one `song` line followed by its
`section` and `tab` lines. A reader skips lines it does not know and keys it does not
know, so later versions can add to the format without breaking older readers.

    {"songpad": 1, "kind": "songs", "made": "2.1", "songs": 1}
    {"song": {"id": "s3fa2c1", "title": "Amazing Grace", "key": "G", "mode": "major",
              "tempo": 80, "time": "3/4", "capo": 0, "tags": [],
              "order": ["c07414", "c01df8", "c07414"], "tabs": ["t0abaf"]}}
    {"section": {"id": "c07414", "type": "verse", "label": "Verse 1", "lines": [
        {"t": "Amazing grace, how sweet the sound", "c": [[1, "G"], [19, "C"], [29, "G"]]}]}}
    {"tab": {"id": "t0abaf", "inst": "guitar", "name": "Melody", "steps": 6, "bars": [
        {"n": [[4, 3, "0"]]}, {"n": [[0, 2, "0"], [4, 1, "0"], [5, 2, "0"]]}]}}

(Shown on several lines here. In the file each object is on one line.)

- **Header.** `songpad` is the format's number, 1. A reader refuses a pack whose number
  it does not know. `kind` is `songs`, or `backup` (below). `made` names the program
  that wrote it, and `songs` says how many songs follow; both are only information.
- **song.** `id` is the song's name on the writer's card; it only says which song a
  backup's sets mean (packs from before 2.2 have none). `key` is one of C, G, D, A, E, B, F#, F, Bb, Eb, Ab, Db. `mode` is `major`
  or `minor`, `tempo` 30 to 260, `time` one of 2/4, 3/4, 4/4, 6/8, `capo` 0 to 12,
  `tags` up to 12 short texts. `order` lists section ids in playing order, and an id may
  come more than once (a chorus). `tabs` lists tab ids. A `wav` object, when there is
  one, holds the path of the song's track on the writer's card and its grid settings; a
  reader may ignore it.
- **section.** `type` is verse, chorus, bridge, pre-chorus, intro or outro, `label` the
  name it is shown under. Each line has its text `t` and its chords `c`: pairs of the
  column the chord stands over (0 = the first letter) and its name.
- **tab.** `inst` is guitar, bass or drums, `name` what it is called, `steps` how many
  steps a bar has (1 to 32). For guitar and bass each bar has notes `n`: step, string
  (0 = the highest) and what is played there, in tab writing: `"3"`, `"5h7"`, `"12b"`,
  `"x"` (digits and `h p / \ b r ~ x`, frets up to 36). For drums there are `rows`
  (CC, HH, Rd, SD, T1, T2, FT, BD, Hf) and each bar has one text per row with one
  character per step: `-` for nothing, otherwise one of `x o X O g f d @ #`.
- **grid.** After a song with a track: the beats and bars SongPad heard in it, for
  programs that want them. SongPad itself ignores this line when it reads a pack.

The ids only say which section is which inside one pack. SongPad gives everything new
ids when it reads a pack, and always adds the songs as new ones: it never replaces a
song that is already on the card.

## A backup

Settings > Packs + backup > *Back up everything* writes `exports/backup.spk`. It is the
same file with `"kind": "backup"` in its header and every song in it, followed by what
else is on the card:

    {"songpad": 1, "kind": "backup", "made": "2.2", "songs": 12}
    {"song": {"id": "s3fa2c1", "pin": 1, "title": "Amazing Grace", ...}}
    ... its sections and tabs, then the other songs ...
    {"set": {"name": "Friday", "songs": ["s3fa2c1", "s09b7de", "s3fa2c1"]}}
    {"idea": {"ym": "2026-12", "ts": 1798400000, "text": "rhyme: river / deliver"}}
    {"settings": {"anim": "smooth", "theme": 0, "uisound": 0, "click": 1, "inst": 1}}

- **song.** `pin` is 1 for a song that is pinned to the top of the list.
- **set.** A set list: its name and the `id`s of its songs in playing order.
- **idea.** A note from the Ideas screen: the month it was written in (`ym`), its time
  in seconds (`ts`) and its text.
- **settings.** SongPad's settings. The song key is never among them: it may be the
  key that opens this backup, and it belongs in a password manager.

SongPad reads `set`, `idea` and `settings` lines only from a pack whose kind is
`backup`. Reading a backup adds to what is on the card and replaces nothing: the songs
come in as new songs, the sets as new sets that point at them, the ideas go to their
months. Only the settings take the backup's values. Reading the same backup twice gives
everything twice. A song's track (the WAV file) is not in a backup, only where it was.

## A backup as text: the QR codes

To put a backup on a phone without a cable, SongPad shows the file as a row of QR
codes. Each code holds plain text, which any phone camera can copy: one *part* of the
file.

    SPB1 iiii nn NN data cccc        (without the spaces)

| Characters | What |
| --- | --- |
| 4 | `SPB1` |
| 4 | which backup: the file's last 3 bytes in base32, the first 4 characters of that |
| 2 | which part, from 1, as two base32 digits: 32 × the first + the second (`AB` = 1, `BA` = 32) |
| 2 | of how many parts, written the same way (at most 1023) |
| the rest but 4 | this part's bytes in base32 (RFC 4648, capitals, no `=`) |
| 4 | check: SHA-256 of every character between `SPB1` and here, its first 3 bytes in base32, the first 4 characters of that |

Every part but the last holds the same number of bytes, a multiple of 5 (5 bytes are
exactly 8 characters), and the parts in order are the file. `1` is not a base32
character, so `SPB1` never occurs inside a part.

Capitals and digits are what a QR code stores most densely as text (its alphanumeric
mode, 5.5 bits a character). SongPad draws three sizes, all with the lowest error
correction (L) and mask pattern 0:

| Squares | QR version | Characters | Bytes of the file | On the 320-pixel screen |
| --- | --- | --- | --- | --- |
| large | 12 (65 × 65) | 535 | 320 | 4 pixels a square |
| middle | 19 (93 × 93) | 1153 | 710 | 3 pixels a square |
| small | 32 (145 × 145) | 2840 | 1765 | 2 pixels a square |

**Putting it together again.** Until there is a phone app this is done by hand: copy
the text of every code into one note, get it onto the card as a `.txt` file (in
`picoware/songpad/exports`, or anywhere else), and open it under Settings > Packs +
backup. Text that went through a phone comes back changed, so a reader has to forgive
a lot:

- the parts may come in any order, and a part may be there twice;
- small letters count as capitals;
- spaces and line breaks inside a part are skipped, also inside `SPB1`;
- a part ends where its check fits: at a space, a line break or any character that is
  not base32, at the next `SPB1`, or at the end of the text. Other words between the
  parts are skipped;
- a text file with two bytes a letter (UTF-16) is read by skipping the zero bytes;
- parts of another backup (other `iiii`, or another count) are ignored as long as
  exactly one backup in the note is whole.

What comes out is checked like any pack, by its tag, so a part that was put together
wrongly cannot bring in half a backup.

## Limits

SongPad on the PicoCalc reads a pack of at most 4 MB, packed or unpacked, with lines of
at most 64 KB. A song has at most 36 sections and 36 tabs, a section 200 lines, a line
200 characters and 40 chords, a tab 100 bars. What is over is left out, what makes no
sense is replaced by a default, and a song is only added once all of it has been read.

A writer should make the zlib stream look back no further than 8 KB (window bits 13).
SongPad has to keep that much in memory to unpack it, and the PicoCalc has little.

## Trying it

    python3 tools/songpack.py show  Amazing_Grace.spk     # the songs as text
    python3 tools/songpack.py lines Amazing_Grace.spk     # the lines above
    python3 tools/songpack.py make  lines.jsonl New.spk   # a pack from such lines
    python3 tools/songpack.py key                         # a new song key
    python3 tools/songpack.py join  note.txt backup.spk   # a backup from the text of its codes
    python3 tools/songpack.py parts backup.spk            # that text, one part on a line

`show` and `lines` read a note with the text of the codes as well.

`tests/test_pack.py` builds packs with Python's own `zlib`, `hashlib` and `hmac` and
has SongPad read them, and the other way round. `tests/test_seal.py` runs the
cryptography against the examples printed in the standards. `tests/test_back.py` does
the same for backups and their text parts, and `tests/test_qr.py` holds the QR codes
against ones a reference library made.
