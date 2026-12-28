# The encrypted card, format 1

With Settings > *Encrypt the card* on, SongPad keeps its own files on the card
encrypted: the song list, the sets, the settings, the ideas, and of every song its
`song.json`, `muse.json`, sections, tabs and old versions. A passphrase that is typed
when SongPad opens, and is stored nowhere, leads to the key.

The format is open, so that a card can always be opened without SongPad, by any program,
with nothing but the passphrase. `tools/vault.py` does it in Python with the standard
library and AES.

Everything in it is a standard: PBKDF2 (RFC 8018), SHA-256, HMAC (RFC 2104), HKDF
(RFC 5869), AES-256 in counter mode (FIPS 197, SP 800-38A) and base64 (RFC 4648).

## A sealed file

A sealed file keeps its name and its place. It is ASCII text: the four characters
`SPV1`, then standard base64 (with `=` padding, no line breaks) of these bytes:

| Bytes | What |
| --- | --- |
| 16 | salt |
| 4 | rounds, a number, highest byte first |
| 32 | the card's key, wrapped |
| 16 | the check of the wrapped key |
| 16 | start: where this file's counting begins, new for every write |
| the rest but 16 | the file's text (UTF-8 JSON), encrypted |
| 16 | the check of this file |

The first 68 bytes, *the head*, are the same in every file of a card. So each file can
be opened by itself with the passphrase, and no file can lock the others out by being
lost or damaged. Because the head is 68 bytes and the start 16, the first 116
characters of a sealed file are `SPV1` and the base64 of exactly those 84 bytes.

It is text, not bytes, because Picoware replaces a file in one call only when it is
handed text.

## From the passphrase to the card's key

    kek = PBKDF2-HMAC-SHA-256(password = the passphrase as UTF-8, exactly as typed,
                              salt = the 16 salt bytes,
                              rounds = the number in the head,
                              length = 32)

    wrap keys = HKDF-SHA-256(key material = kek,
                             salt = the 16 salt bytes,
                             info = "SongPad vault v1 wrap",
                             length = 64)

The first 32 bytes of the wrap keys encrypt, the other 32 check.

**The check of the wrapped key** is the first 16 bytes of HMAC-SHA-256, with the
checking key, of `SPV1` followed by the first 52 bytes of the head (salt, rounds and
wrapped key). If it does not fit, the passphrase is not the one: there is nothing else
to compare a passphrase with.

**The card's key** is the 32 wrapped bytes decrypted with AES-256 in counter mode. The
counter block is a 16-byte number, highest byte first, that starts at 0 and goes up by
one for every 16 bytes.

The card's key is random (32 bytes from the device's random source) and made when the
encryption is turned on. It never changes while it is on. The passphrase only wraps it.

## From the card's key to a file

    file keys = HKDF-SHA-256(key material = the card's key,
                             salt = the 16 salt bytes,
                             info = "SongPad vault v1 file",
                             length = 64)

Again the first 32 bytes encrypt and the other 32 check.

**The check of a file** is the first 16 bytes of HMAC-SHA-256, with the checking key, of
every byte before it in the table: head, start and encrypted text (the bytes, not their
base64, and without `SPV1`). A reader works this out first and
reads nothing from a file whose check does not fit: the file was cut or changed, or
belongs to another card.

**The text** is decrypted with AES-256 in counter mode. The counter block is the 16
start bytes taken as a number, highest byte first, going up by one for every 16 bytes
(and back to 0 after the highest number). The start is random and new each time a file
is written, so the same counter is never used twice with a card's key.

## What is and is not sealed

Under `/picoware/songpad`:

| Sealed | Not sealed |
| --- | --- |
| `index.json`, `sets.json`, `settings.json` | `exports/`: text, ChordPro, song packs, `backup.spk` |
| `ideas/ideas-*.json` | `songs/*/track.bin`: what SongPad heard in a WAV (tempo, bars, a waveform) |
| `songs/*/song.json`, `muse.json` | |
| `songs/*/sections/*/*.json`, `tabs/*/*.json` | |
| `songs/*/history/index.json`, `history/*/*.json` | |

Folder names, file names, sizes and dates are not hidden: they show how many songs
there are, how many sections each has and when they were written, not what they say.
WAV files in `/music`, and the copies SongPad makes of them to play, are not encrypted.
A song pack or a backup is encrypted only when it is made with a song key
([song-pack.md](song-pack.md)); the settings, sealed with the rest, keep that key.

## Changing a card over

Turning the encryption on or off rewrites every file, one at a time, and the power can
go in between. Until it is done, `settings.json` is plain JSON and carries a mark:

    "vault": {"st": "on", "h": "<the 68 bytes of the head, base64>"}

`"st"` is `"on"` while files are being sealed and `"off"` while they are being made
plain again. A program that finds the mark has both kinds of file in front of it: a
file that begins with `SPV1` is sealed, any other is plain. SongPad asks for the
passphrase, reads both, and goes on with the change. `settings.json` is the last file
to be sealed (without the mark), or the last to lose the mark.

A card is encrypted when `settings.json` begins with `SPV1` or, should that file be
lost, when `index.json` does.

## How strong it is

- Whoever has the card but not the passphrase has to guess the passphrase, and each
  guess costs the rounds of PBKDF2. The PicoCalc sets the rounds when the encryption
  is turned on, to about two seconds of its own work (at least 6,000), because it has
  to do them each time SongPad opens. A graphics card does that work several hundred
  thousand times a second. So the passphrase carries the weight: four random words or
  more are out of reach, a single word or a date is not.
- SongPad reads cards of 1,000 to 1,600,000 rounds. `tools/vault.py seal --rounds`
  makes a card with more than the PicoCalc would choose, for a longer wait at the start.
- The checks tell that a file was written with the card's key and is whole. They do not
  tell that it is the newest version, or that it is in its own place: someone who can
  write to the card can put an older sealed file back, or delete files.
- Someone who can change the card can also change SongPad itself, which is on the same
  card, and have it note the passphrase. So this protects a card that is lost, stolen
  or looked at, not a card that was in other hands and is then used again.
- While SongPad is open, the keys are in the device's memory. A card taken out of a
  device that is switched off is what this protects.
- A sealed file of more than 2,304 characters is written in more than one piece.
  If the power goes between two pieces, that file is cut short and its check fails;
  SongPad then treats it as any damaged file (a song's older versions still open).
- A forgotten passphrase cannot be worked around, by anybody. Only a backup made before
  (and its song key, if it had one) brings the songs back.

## Checking a program against this page

`tests/test_vault.py` (`test_a_file_is_what_the_written_format_says`) opens a file that
SongPad sealed, step by step as above, with Python's `hashlib` and `hmac` and a plain
AES. To check the first step alone: PBKDF2-HMAC-SHA-256 of the password `password` with
the 4-byte salt `salt` and 2 rounds (no real card has those; it is the usual test
value) begins `ae 4d 0c 95 af 6b 46 d3`.
