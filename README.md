# SongPad

Offline songwriting notebook for Picoware (PicoCalc): lyrics, chord charts, guitar/bass/drum tab
with playback, set lists, metronome, tuning notes, chord shapes, idea log. Chords and tabs sound
like plucked strings and drums, not beeps. A song can have a WAV track: SongPad finds its beats
and bars, and the lyrics scroll with the waveform while it plays. Plain JSON on the SD card, ChordPro and TXT export.
A song can be handed to a co-writer as one file, a song pack, encrypted with a key you share once.
Everything on the card can be backed up to a phone, as QR codes the phone's camera reads.
SongPad can be locked with the six-digit codes of an authenticator app, and the songs on the
card can be encrypted with a passphrase.
Autosave every ~3 s of edits, plus a revision history (up to 20 snapshots per song, restore is
undoable). Five example songs can be added from Settings.

![SongPad screens](docs/preview.png)

## Getting around (blades)

Menus work like the Xbox 360 "blades" dashboard: a row of colored blades, one open at a time.

| Key | Does |
| --- | --- |
| Left / Right | flip to the next blade |
| Up / Down | pick a row in the open blade |
| Enter | open it (`+ New ...` rows make something new; `N` does the same from any row) |
| Space or O | options for the picked row (rename, move, delete...) |
| Back | close the song, or exit SongPad |

Home blades: **Songs · Sets · Ideas · Tools · Settings**. Opening a song swaps in its own blades:
**Lyrics · Chart · Tabs · Song · History**. Back closes the song and returns to Songs.
Every editor shows its own keys in the bar at the bottom: the key in white, what it does in grey.

A blade flip is a short slide that always shows the new blade's content, and any key press cuts
it short, so the menu never waits for it. Settings has Smooth / Quick / Off.

## Songs

- **Song options** (Space or O on a song): Open, Rename, Pin to top, Duplicate, Add to a set, Delete.
- **Lyrics**: one row per section. Inside a section: `1`-`7` drop a chord of the key at the cursor,
  `0` clears it (the row at the top shows which key drops which chord), Enter edits the words, `H` plays the chord at the cursor, `S` switches 7ths.
  `R` suggests rhymes for the line, `T` shows words like the one at the cursor (see below).
  While you type a line, SongPad counts its syllables and shows the line above to match.
  Space or O opens line options: New line below, Duplicate, Move up/down, Clear chords, Delete.
- **Chart**: the whole song on one page. Enter opens it full screen: Left/Right transposes, and
  Enter (or Space) starts **play-along**: a one-bar count-in, then the current lyric line is
  marked in time with the song's tempo. `+`/`-` set how many bars a line lasts (1, 2 or 4),
  `M` mutes the click, Up/Down jump the marker a line if you drift.
- **Tabs**: guitar, bass and drums. **Space plays the tab** from the current bar: plucked notes
  for guitar and bass (the lowest and highest note of each step; hammer-ons, pull-offs and slides
  sound as two notes), drum hits for drum tabs, and the playhead follows along. In drum tabs
  Enter places a hit. "Play" is also in a tab's options.
- **Song** blade: title, key, mode, tempo, capo and time (changed in place with the arrows),
  metronome at the song's tempo, chord shapes in its key, **Song stats** (sections, lines, words,
  chords used), Add to a set, Export (ChordPro and text files, or a song pack), **Themes + mood**.
- **Track + lyrics** (Song blade): pick a WAV file from the card (`/music` is where it looks
  first). SongPad listens to it once, behind a progress bar, and keeps what it heard with the
  song: the tempo, every beat, where the bars start, and the waveform. *Accurate* finds every
  beat; *Quick* does about half the work and finds the bars only. Then:
  - **Space** plays the track from the top. A page of a few bars stands still, with bar
    numbers and beat lines on it, and a play line runs across it; at the last bar line the
    page turns. Below it a light per beat, the time, and the lyrics: the current line with
    its syllables marked in time, the next lines under it. (Only what changes is drawn
    again while it plays, because a whole screen takes the PicoCalc longer than a beat.)
  - **A track that changes tempo or time signature.** Music programs write the tempo
    changes into the WAV they bounce (Logic: markers named "Tempo: 98.0"). Where a file has
    two or more of them, SongPad takes every beat from those marks, exactly, and counts the
    beats in a bar for each part by its accents (3 or 4). `O` > *Bars and time signature
    here* sets the beats in a bar by hand from any bar on, starts a new part or joins two.
    *Listen again: not the file's marks* is there for a file whose marks are wrong.
  - **SongPad plays a copy of the track.** A track as music programs bounce it (44100 or
    48000 a second, stereo) is more than the PicoCalc can read from the card while it
    plays: Picoware takes it in some 560 small reads a second, and the sound breaks up and
    drags. After listening, SongPad writes a copy next to the file (`spXXXXXX.wav`, same
    length) and plays that: one channel, half the rate from 40000 a second up (what half
    the rate cannot hold is filtered out first), and laid out so that Picoware gets its
    sound in one read where the track takes three, some 90 a second. A **quiet track**
    comes out louder too. The PicoCalc plays sound through 1024 levels, and a track that
    peaks at a tenth of full scale uses a hundred of them: quiet, and gritty. The copy has
    the loud moments just under full scale and is rounded to those levels with dither. It
    takes a quarter of the file's card space for such a track, and a while to make (the
    screen says how long it took); **Back** skips it, and `O` makes it later or goes back
    to the file itself. The file is never changed. Deleting the song or picking another
    file removes the copy. A song that got its track before 2.5 gets the new copy the
    next time its track is opened. A file that is light and loud already (one channel, 16
    bits, under 40000 a second, its sound starting on a block of the card) is played as
    it is.
  - Stopped, **Left/Right** step through the bars, `B` makes the lyrics start at the bar shown,
    and `M` moves beat 1 by a beat in the part under the line (a kick on every beat sounds
    the same on 1 and on 3, so that one is yours to say).
  - `T` plays the track and lets you **tap `T` as each line starts**. Tapped lines keep their
    own times; the others get one line per bar (or 2 or 4, in the options).
  - `O`: bars per line, bars and time signature, double or half tempo, move the grid half a
    beat or 10 ms, use the track's tempo for the song, forget the taps, listen again, the
    copy to play, another file.
  - Files: PCM WAV, 8, 16 or 24 bit, mono or stereo (what Picoware can play). MP3 will not
    do: Picoware can play it, but an app cannot get at its sound to look at it. Timing that
    drifts (a band without a click) is followed beat by beat and marked "loose", steady
    timing gets one even grid over the whole track.
  - Where a syllable falls inside its bar is an estimate: syllables are spread over the
    line's bars, and the ones that are probably stressed are pulled onto the beats.
  - Picoware cannot say how far it is in a WAV, so SongPad counts the time from the start.
    If the sound ends later than the picture (a slow card), it says by how much. While it
    listens, copies or plays, Picoware's low power mode stays off: it would slow the clock
    the sound runs on.
- **History**: checkpoints, restore.

## Song packs

A song pack (`.spk`) is one small file with a whole song in it: words, chords, tabs and
settings. It is how a song gets to a co-writer or a bandmate, on a card, by mail or any
other way, and into other programs.

- **Write one**: Song > Export > *Song pack*. It lands in `/picoware/songpad/exports/`.
- **Open one**: Settings > *Packs + backup* > *Open a pack or backup*, and pick the file. The
  song is added as a new song. Nothing already on the card is ever replaced, so opening
  a pack twice gives two copies.
- **The song key.** The first time you write a pack, SongPad offers to make a song key:
  25 letters and digits. With a key, every pack you write is encrypted, and it also
  proves the pack was not changed on the way. Keep the key as a password, in the app
  that keeps your other passwords, and give it to your co-writers once. They type it the
  first time they open one of your packs, and SongPad keeps it from then on (if they
  have none of their own yet). *Packs + backup* > *Song key* shows the key again, takes
  a key you were given, or removes it. Whoever has the key can read the packs: it is the only
  secret. SongPad keeps it on the card (in `settings.json`), so whoever has your card
  has your key. Without a key, packs are not encrypted and anyone can read them.
- **On a computer**: `python3 tools/songpack.py show Song.spk` prints the songs with
  their chords, `lines` and `make` turn a pack into text lines and back. The format is
  open and described in [docs/song-pack.md](docs/song-pack.md), for a co-writer's
  program or a DAW plugin.
- A pack carries the song, not its sound: a WAV track stays on the card it is on.

## Backup to a phone

Settings > *Packs + backup* > *Back up everything* writes one file,
`/picoware/songpad/exports/backup.spk`, with every song, the set lists, the ideas and
the settings in it. With a song key it can be encrypted. Copy that file off the card and
you have a backup.

Without a cable or a card reader, the same file goes to a phone through its camera:

- When the backup is written, choose *Show it as QR codes*. SongPad shows the file as a
  row of codes, one at a time: Enter for the next, Left for the one before.
- Point the phone's camera at each code and copy the text it reads into one note. The
  order does not matter, and a code that was read twice does no harm.
- **S** changes the size of the squares: large (the most codes, the easiest to read),
  middle, or small (the fewest codes; needs a steady hand and a good camera). The five
  example songs are 7, 3 or 2 codes. As a rough guide, a middle code holds one or two
  songs.
- The screen stays bright while a code is shown.

**Restoring is done by hand for now**, until there is a phone app. Put the note's text
in a `.txt` file in `/picoware/songpad/exports/` on the card, then Settings > *Packs +
backup* > *Open a pack or backup* and pick it (or pick `backup.spk` itself). SongPad
finds the parts in the text, in any order and with anything else around them, says
which part is missing if one is, and then adds everything: the songs as new songs, the
sets, the ideas and the settings. Nothing on the card is replaced, so restoring onto a
card that still has the songs gives them twice. An encrypted backup asks for the song
key if the device has none. The key is never in the backup, so keep it somewhere else.

A backup holds the words and the music as written, not sound: WAV tracks stay where
they are. `python3 tools/songpack.py join note.txt backup.spk` puts the text together
on a computer, and [docs/song-pack.md](docs/song-pack.md) describes the parts.

## Sets

A set is a list of songs in playing order, for a gig or a practice. Open a set and press Enter on
a song to play the set from there: each song opens as a full-screen chart, `N` and `P` step to the
next and previous song, and play-along works as usual. Options on a song: Move up, Move down,
Remove. Songs shown from a set are read-only. Deleting a song removes it from every set.

## Tools

- **Chord helper**: the seven chords of any key, common progressions, capo maths.
- **Chord shapes**: fingering diagrams. Left/Right flips chords, `V` flips between voicings
  (open shape, then the movable shapes up the neck), Enter strums it (each voicing has its own
  sound), `+`/`-` set a capo and the screen shows the shape you actually finger, `M` minor,
  `S` 7ths.
- **Tuning notes**: plays the pitch each string should be at, to tune by ear. Standard, Drop D,
  half step down, Open G, DADGAD and bass. Enter sounds a string, `A` all of them in turn,
  `O` changes the octave (small speakers carry the higher octaves better).
- **Metronome**: click with an accent on beat 1, a light per beat, 2/4 3/4 4/4 6/8 (`B`), split beats
  into 8ths, triplets or 16ths (`S`), a practice ramp that adds 2, 5 or 10 bpm every 4 bars (`R`),
  tap tempo (`T`), mute (`M`). Opened from a song, it saves tempo and time back to the song.

- **Rhymes + words**: look up any word. `W` types a word, `R` shows its rhymes, `T` words like
  it and opposites, Enter looks up the picked word in turn.

## Rhymes, similar words and themes

All of it works offline, from word banks on the card.

- **Rhymes for a line** (`R` in the lyrics). SongPad works out which line this one should rhyme
  with: a finished section of the same type shows the pattern (ABAB, AABB, ...), otherwise it is
  the nearest line above that has no rhyme yet. `P` picks another line. The corner shows the
  syllables the line has and should have ("5/8 syll"), from the same line of the other verse or
  from the line it rhymes with. Words that fill the line exactly come first, then words that fit
  the song's themes, then common words. Words that already end a line go to the bottom.
  "near" marks near rhymes (light, ride), "ending" words that share only the last sound (memory,
  free). Enter puts the word at the end of the line, or in place of the last word if the line is
  already full.
- **Similar words** (`T` in the lyrics) for the word at the cursor: synonyms, related words and
  opposites. Enter swaps the word, and the chords stay with their words.
- **Themes + mood** (Song blade): reads the whole song behind a progress bar, then shows up to
  four of 16 themes (love, heartbreak, the road, home, night, ...), the mood, and the rhyme
  scheme and syllables of each kind of section. The mood comes from the chords, the mode and the
  tempo, and it tips the themes too: dark chords lift loss and heartbreak over joy. Themes are
  counted from single words, so treat them as a hint; irony goes over its head. The first `R` in
  a song does this reading by itself. After big changes, open Themes + mood to read it again.

## Lock

Settings > *Lock* makes SongPad ask for a six-digit code when it starts: the code that an
authenticator app shows, such as Apple Passwords, Authy or Google Authenticator. There is
no password to think up and nothing to sign up for.

- **Turn it on**: SongPad shows a QR code. Scan it with the app, or press K and type the
  key that is shown instead. Then type the code the app shows, which proves that the key
  arrived. SongPad then shows a backup code, once: write it down.
- **Open SongPad**: type the code the app shows. Five wrong codes mean a wait of 30
  seconds, five more a minute, and so on up to 16 minutes.
- **The clock.** The codes change every 30 seconds, so the device's clock has to be right
  to about a minute. Picoware sets it over WiFi and forgets it when the device is
  switched off. Away from WiFi, press T on the lock's screen and type the date and time
  your phone shows (as 2026-12-28 14:05; whatever time zone that is in), or press W once
  WiFi is connected.
- **The backup code** opens SongPad once, without the app and without the clock, and
  turns the lock off. Turning it on again gives a new key and a new backup code.
- **Turn it off**: Settings > *Lock*, with a code.

What it is for: someone who picks up your device cannot open SongPad. What it is not,
by itself: a safe. The songs stay plain files on the card, and the lock's key is in
`settings.json` beside them. A computer reads them, and so does Picoware's own file
manager on the device. Taking the `"lock"` entry out of that file removes the lock,
which is also the way back in if the phone and the backup code are both lost. A code
that was shown but not used stays good for someone who sets the clock back to its
minute, until SongPad has been opened again. *Encrypt the card* (below) is what closes
all of that. To protect a song on its way to someone, use a song pack with a song key.

## Encrypt the card

Settings > *Encrypt the card* keeps the songs on the card encrypted (AES-256), under a
passphrase that you type each time SongPad opens. The passphrase is stored nowhere: not
on the card and not in the device. Without it nobody reads the songs, on a computer, in
Picoware's file manager or any other way.

- **Turn it on**: think up a passphrase of at least 8 characters and type it twice. Its
  length is what protects the songs: four random words or more are out of reach, a
  single word or a date is not (the PicoCalc is slow, so guessing is cheap for a fast
  computer; see [docs/vault.md](docs/vault.md)). Keep it in the app that keeps your
  other passwords: Apple Passwords and the like can hold it right beside the six-digit
  code. SongPad then rewrites every file, which takes a while on a full card and shows
  its progress. If the power goes in the middle, SongPad asks for the passphrase the
  next time it opens and carries on where it stopped.
- **Open SongPad**: type the passphrase. The device works on it for about two seconds.
  With the lock on as well, the six-digit code is asked after it, as a second step.
- **What is encrypted**: every song with its sections, tabs, old versions and themes,
  the ideas, the set lists, the song list and the settings (and with the settings the
  lock's key and the song key).
- **What is not**: text and ChordPro files you export, song packs and backups made
  without a song key, WAV files, and what SongPad heard in a WAV (tempo, bars and a
  waveform). File names and sizes also stay visible: they show how many songs there are,
  not what they say.
- **A forgotten passphrase cannot be worked around**, by SongPad or by anyone. Only a
  backup brings the songs back, so make one (*Packs + backup*), with a song key so that
  the backup is encrypted too, and keep that key with the passphrase.
- **Another passphrase**: turn the encryption off, then on again.
- **Turn it off**: Settings > *Encrypt the card*, O, and the passphrase. Every file is
  written plain again. *C* on the same screen reads every file and says if one is
  damaged.
- **On a computer**: `python3 tools/vault.py list CARD` lists the songs of an encrypted
  card, `show FILE` prints one file, and `open CARD COPY` makes a plain copy of the whole
  SongPad folder; `seal COPY NEW` makes an encrypted one from a plain copy. `CARD` is
  the card or its `picoware/songpad` folder. Each asks for the passphrase and never
  changes what it reads. The installer and `tools/card.py heal` work on an encrypted
  card as on any other; only the example songs cannot be added from a computer then
  (add them in SongPad: Settings > *Add example songs*).

The format is open and written down in [docs/vault.md](docs/vault.md), so a card can
always be opened with its passphrase, with or without SongPad.

Nothing of this has been timed on a PicoCalc yet: how long the passphrase takes there,
and how long a full card takes to change over.

## Settings

Animation (Smooth / Quick / Off), Theme (Classic / Ocean / Ember), Menu sounds, Metronome click,
Instrument sounds (On / Off), **Packs + backup**, **Lock** and **Encrypt the card** (see above), **Add example songs**, and **About**, which shows free memory, how
long one screen redraw takes on this device and how long a sound takes to start.

## Instrument sounds

Strums, tab notes and drum hits are small WAV files in `apps/spad/snd/`: one strummed chord per
chord shape (181), one plucked note per pitch (49) and nine drum hits. They are not recordings:
`tools/make_sounds.py` builds them from a string model (a burst of noise circling a delay line
one string-period long, with a filter that wears the brightness away, as on a real string). The
files are generated, so they are not in git; `tools/install-to-sd.sh` builds them when they are
missing (about 5 seconds, 18 MB). The PicoCalc plays up to four at once on its second processor
core, so a note starts and the app carries on. Without the files, or with Instrument sounds
switched off, everything falls back to plain tones. The metronome and tuning notes stay as tones.

## Example songs

Settings > Add example songs puts five traditional tunes in the song list, one in every time
signature the app knows: Amazing Grace (3/4, with its melody as a guitar tab), Auld Lang Syne
(4/4), Drunken Sailor (2/4, with a drum tab), Greensleeves (6/8) and Wayfaring Stranger (4/4).
A title that is already in the list is skipped, so it is safe to run twice. They are ordinary
songs: edit, transpose or delete them like your own.

## Files

- `apps/SongPad.py` - Picoware entry point (copy to `/sd/picoware/apps/`)
- `apps/spad/` - helper modules (copy to `/sd/picoware/apps/spad/`)
  - `app.py` - the core: blades menu, popups, text entry, autosave
  - `scr_*.py` - one file per editor screen, loaded only while that screen is open (the two most
    recent stay in memory), which keeps RAM free for songs
  - `look.py` - shared drawing: key hints, value rows, the text prompt, tiles, big numbers. Flat
    rectangles and text only, because every fill costs time on the PicoCalc
  - `blades.py`, `shapes.py`, `theory.py`, `tabs.py`, `fmt.py`, `store.py` - pure logic, host-tested
  - `clock.py` - the one clock behind the metronome, the play-along and tab playback. A step
    is due on a fixed grid and the sound comes first: the screen is redrawn (over 100 ms
    on the PicoCalc) only when that is done before the next sound, and a redraw a key
    asked for waits for such a gap. Settings > About shows how the last run kept time.
  - `hear.py`, `tempo.py`, `bars.py` - listen to a WAV file: read it once, front to back (the
    card driver has to start from the file's first block to jump anywhere else), in 8 KB
    pieces, between screen updates, so Back always works. The inner loops are compiled to
    machine code on the PicoCalc (`@micropython.viper`; `_viper.py` lets the same files run
    under the tests). 3 bytes are kept per step of the track, and the steps get coarser
    when memory is short, so a long track takes no more memory than a short one. The tempo
    comes from how the track repeats, checked by folding the whole track on the bar; the
    beats from a chain that may follow a player who drifts; with tempo marks in the file,
    the beats come from those. Three files, loaded only while it listens: the PicoCalc
    needs room for a whole file at a time to load it.
  - `wave.py` - reads a WAV's header and marks, and holds the grid of beats, bars and parts
    while a track is open. `flow.py` - puts lines and syllables on that grid.
  - `loud.py` - the copy that is played: one channel, half the rate behind a filter (47
    taps, flat to 0.84 of what the lower rate holds, 60 dB down from 1.16), a header that
    puts the sound on a block of the card; gain from the level only 1 step in 500 goes
    over, a soft bend above 85% of full scale, dither. Viper loops too.
  - `scr_wave.py`, `wave_view.py` - the Track screen: its keys and menus, and its picture.
  - `pack.py` - song packs and backups: writes and reads them a piece at a time.
    `take.py` - checks every value in a pack before a song is made of it, and takes in a
    backup's sets, ideas and settings. `seal.py` - the song key and the six-digit codes.
    `crypt.py` - the cryptography: HMAC, HKDF and AES-256 in counter mode, on the
    firmware's SHA-256 and AES; `aes_py.py` - AES in plain Python, for firmware without
    one and for the tools on a computer. `squeeze.py` - packs text as zlib (the firmware can only unpack) and
    unpacks it, 8 KB at a time. `scr_pack.py` - the screen. All of them are loaded only
    while that screen is open.
  - `qr.py` - makes QR codes, of capitals and digits or of any text, any size the standard has.
    `armor.py` - base32, and a file cut into text parts that are found again in a note,
    whatever order they are in. `scr_qr.py` - the screen that shows a backup as codes.
  - `lock.py` - the lock's rules: the six-digit codes (RFC 6238), a clock that is a
    minute off or was typed by hand in whatever time zone, the backup code, the waits.
    `scr_lock.py` - its screens: the question at the start, turning it on and off.
  - `vault.py` - the encrypted card: the passphrase's long sum in small steps (PBKDF2),
    the card's key, and sealing and opening one file a piece at a time. It tests itself
    on the device before a file is changed. `convert.py` - changes a whole card over,
    one file a step, reading each file back before the next. `scr_vault.py` - the
    screens: the passphrase at the start, turning it on and off, checking the files.
    `store.py` sends every read and write through it while a card is open.
  - `mend.py` - checks every section and tab that comes from the card or from a pack
    before it is used, so that a damaged file costs that file and not the session.
  - `examples.py` - the example songs, loaded only while they are being added
  - `rare.py` - About, adding the examples and the ChordPro export: seldom used, so kept
    out of `app.py`, which the PicoCalc has to hold whole while it loads it
  - `snd/` - instrument sounds (generated by `tools/make_sounds.py`)
  - `words.py` - reader for the word banks. `muse.py` - themes, mood, rhyme scheme and the ranking
    of rhymes (pure logic). `study.py` - the progress bar and the saved result.
  - `bank/` - the word banks (5.7 MB, made by `tools/make_words.py`, which downloads its sources
    and needs numpy). They are in git, so installing needs no network. One look-up reads at most
    3 KB at a time. All sources are open and royalty free: see `bank/SOURCES.txt`, which has to
    stay with the banks. The banks are shared under CC BY-SA 4.0.
- On the card: `/picoware/songpad/` holds `index.json`, `settings.json`, `sets.json` and the
  folders `songs/`, `ideas/` and `exports/`. Each song is one folder in `songs/`:

  ```
  song.json
  muse.json                    themes, mood and rhyme scheme (made again when missing)
  track.bin                    what was heard in the song's WAV: one line of JSON (tempo,
                               beats, bars, parts), then the waveform. The WAV stays where
                               it is, with the copy that is played beside it; song.json has both
                               paths, the taps and the grid settings
  sections/0/c0a1b2.json ...   numbered folders 0 to 5, up to 6 files in each
  tabs/0/t0c3d4.json ...       the same
  history/index.json           the list of checkpoints
  history/0/r0.json ...        20 places, 5 to a folder; a new checkpoint is written over
                               the one that just dropped off the list
  ```

  So a song holds up to 36 sections and 36 tabs (the app says so when it is full). Songs from
  before version 1.4 keep their files directly in `sections/`, `tabs/` and `history/` and are
  read as they are.
- Why the small folders: with Picoware before 2.7.0, a folder the PicoCalc creates itself
  is only set up for 6 files. A 7th uses up the folder's end mark, the card driver then
  reads on into old data, and files can go missing. Folders made by a computer have no
  such limit, and Picoware 2.7.0 (November 2026) fixed it. SongPad still works for the
  older firmware: whatever grows inside a song is spread over folders of at most 6 files,
  and `songs/`, `ideas/` and `exports/`, which hold more, are made by a computer.
- `tools/install-to-sd.sh` copies the app and its sounds to a mounted card and makes those
  three folders (`--examples` also adds the example songs). It never edits or deletes songs.
- `tools/card.py heal` (run by the installer) copies the song data to `backups/`, checks it,
  and writes it back, so that every folder on the card is computer-made, including the ones
  older versions filled past 6 files. It changes nothing unless every check passes.
- `tools/songpack.py` reads and makes song packs and backups on a computer, with Python's
  own libraries, and puts a backup together from the text of its QR codes;
  `docs/song-pack.md` describes the format.
- `tools/vault.py` opens and makes encrypted cards on a computer (see *Encrypt the card*);
  `docs/vault.md` describes the format.
- Colors are picked from the 256 the PicoCalc screen can really show (`blades.snap`), so the
  simulator and the device look the same.

## Tests

- `python3 -I -m unittest discover -s tests` - logic tests, plus static checks of the screen code
  (undefined names, missing attributes, key hints that would not fit the hint bar).
  The sound tests check that every modelled string is in tune and every chord shape has a file.
- `tests/test_device.py` runs the storage code on `tests/devicecard.py`, a stand-in card with
  the two habits of the PicoCalc's card driver that the simulator lacks: its 6-file folders,
  and folder listings that include `.` and `..` (removing those would empty a whole folder).
- `tests/test_prompt.py` runs the text prompts (song title, lyric line) against both ways
  Picoware's text screen has read its key. On the newer one the Enter that opens a prompt is
  still pressed while the prompt opens, so a prompt must not be drawn in that same tick.
- `tests/test_clock.py` runs the metronome, the play-along and tab playback in a stand-in
  world with its own clock, where a redraw, a tone and starting a sample each take time and
  the app is called at uneven moments. Every sound has to start at its time on the grid.
- `tests/scripts/sim.sh tour` - walks every screen in the Picoware desktop simulator from an
  empty card and fails on any error (`PICOWARE=/path/to/picoware` if it is not next to this repo).
- `tests/test_wave.py` makes drum tracks with known beats (steady and drifting, every kind of
  WAV file, silence, noise, tempo and time signature changes with and without marks) and
  checks the tempo, each beat, beat 1, the parts, the memory used for a long track, that
  the machine-code loops stay inside 32 bits, and where lyrics land.
- `tests/test_loud.py` checks the copy that is played on sound made there: one channel
  and half the rate with nothing moved in time, what the filter lets through and keeps
  out, the layout Picoware's reader wants, how loud it comes out, that every sample sits
  on one of the PicoCalc's 1024 levels, silence, peaks, every kind of file, and a card
  that stops reading or writing.
- `tests/test_track.py` runs the Track screen in the app with stand-ins for the card, the
  sound and the display, on a clock of its own: listening and copying, the page of bars,
  that the picture after many small redraws is the one a whole redraw gives, that the
  play line stays with the sound to the end of the track, and the keys and menus.
- `tests/scripts/sim.sh track` - puts such a track on the simulator's card, listens to it,
  plays it with lyrics, taps lines and goes through the options and the copy to play.
- `tests/test_seal.py` runs the cryptography against the examples printed in the standards
  (FIPS 197, SP 800-38A, RFC 4231, 5869, 4648, 6238) and the packing against Python's zlib,
  both ways.
- `tests/test_pack.py` sends songs through a pack to another card and compares everything,
  builds packs with Python's own libraries for SongPad to read and the other way round,
  and checks what must add nothing: a changed or cut file, another key, nonsense inside,
  a card that fails halfway. It also runs the screens in the app and `tools/songpack.py`.
- `tests/scripts/sim.sh pack` - writes an encrypted pack in the simulator and opens it again.
- `tests/test_qr.py` holds the QR codes of every size against check sums of codes that were
  compared, square by square, with the ones the `qrcode` library makes, and does the
  arithmetic of their check bytes again in another way.
- `tests/test_back.py` backs up a card with songs, sets, ideas and settings and restores it
  on another; cuts the file into text parts and puts them together from notes in any
  order, in small letters, with broken lines, other words, parts twice or missing; reads
  the codes off the screen's pixels in the app; and restores from such text there.
- `tests/scripts/sim.sh backup` - backs up the example songs in the simulator and shows the
  codes in all three sizes.
- `tests/test_lock.py` makes the codes a phone would show with Python's own `hmac`, and
  checks the lock's rules (a minute either way, no code twice, a clock in local time or
  typed by hand, the backup code, the waits) and the app: that nothing opens and no song
  is drawn before the code is right, also when something fails.
- `tests/scripts/sim.sh lock` - starts locked in the simulator, opens with the code of the
  moment, turns the lock off and shows the code for setting it up.
- `tests/test_vault.py` holds the encrypted card against Python's own `hashlib` and `hmac`
  step by step as `docs/vault.md` describes it, changes a card over and back with the
  power cut at every step and with a card that drops writes, and has `tools/vault.py` and
  SongPad read each other's cards. `tests/test_gate.py` runs it in the app: nothing is
  read or drawn before the passphrase is right, the six-digit code comes second, a
  change-over that was cut short goes on.
- `tests/test_smoke.py` presses random keys on every screen: on a good card, on a card
  that drops writes, on cards with damaged files, and all of it again encrypted. SongPad
  must not stop, and must say so when something was not saved.
- `tests/test_audit.py` has a test for each thing the audit of the whole app put right:
  sections, tabs, settings, sets, ideas and lists of the wrong kind, a save that fails, an
  error in a screen, files left open, a track that was being heard again, and Picoware's
  light mode.
- `tests/scripts/sim.sh vault` - encrypts the example songs in the simulator, opens one,
  checks the files and turns the encryption off; `vault2` starts on a card that
  `tools/vault.py` sealed, opens it with the passphrase and edits a line.
- `tests/test_words.py` checks the word banks, the look-ups, the themes and the rhyme ranking.
- `tests/scripts/sim.sh words` - rhymes, similar words and themes in the simulator.
- `tests/scripts/sim.sh sound` - adds the example songs, then strums and plays tabs with the
  instrument sounds.
