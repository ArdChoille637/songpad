# SongPad

Offline songwriting notebook for Picoware (PicoCalc): lyrics, chord charts, guitar/bass/drum tab,
metronome, idea log. Plain JSON on the SD card, ChordPro and TXT export. Autosave every ~3 s of
edits, plus a revision history (up to 20 snapshots per song, restore is undoable).

## Getting around (blades)

Menus work like the Xbox 360 "blades" dashboard: a row of colored blades, one open at a time.

| Key | Does |
| --- | --- |
| Left / Right | flip to the next blade |
| Up / Down | pick a row in the open blade |
| Enter | open it (`+ New ...` rows make something new) |
| Space or O | options for the picked row (rename, move, delete...) |
| Back | close the song, or exit SongPad |

Home blades: **Songs · Ideas · Tools · About**. Opening a song swaps in its own blades:
**Lyrics · Chart · Tabs · Song · History**. Back closes the song and returns to Songs.
The editors (lyric lines, tab, full chart, metronome, chord helper) keep their own keys,
shown in the bar at the bottom.

## Extras

- **Chord shapes** (Tools, or "Chord shapes in this key" on a song's Song blade): guitar
  fingering diagrams for the seven chords of any key, with 7ths. Left/Right flips chords.
- **Metronome**: audible click (higher on beat 1), beat dots, 2/4 3/4 4/4 6/8 (`B`), mute (`M`),
  tap tempo (`T`). Opened from a song, it saves tempo and time signature back to it.
- **Song options** (Space or O): Open, Rename, Duplicate, Delete.
- **Idea options**: View, Start a song from it, Delete.
- Blade flips slide; lists show counts, empty-list tips and a scroll bar.

## Files

- `apps/SongPad.py` - Picoware entry point (copy to `/sd/picoware/apps/`)
- `apps/spad/` - helper modules (copy to `/sd/picoware/apps/spad/`)
- `apps/spad/blades.py`, `shapes.py` - menu layout math and chord shapes (pure, host-tested)
- `tests/` - `python3 -I -m unittest discover -s tests`
- Simulator: `bash picoware/tools/run-micropython-desktop.sh --apps-source <repo>/apps --app SongPad`
