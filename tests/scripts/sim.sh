#!/bin/sh
# Run a key script (tests/scripts/NAME.dsl) through the Picoware desktop simulator,
# starting from an empty SongPad folder, and save the last screen as NAME.png.
#   usage: tests/scripts/sim.sh tour [out_dir]
#   PICOWARE=/path/to/picoware   (default: a "picoware" folder next to this repo)
# The simulator's own saved songs are set aside first and put back afterwards.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../.." && pwd)
pw=${PICOWARE:-$repo/../picoware}
name=$1
out=${2:-${TMPDIR:-/tmp}/songpad-sim}
mkdir -p "$out"
data="$pw/simulator/sdcard/picoware/songpad"
keep="$out/songpad-data-before"
if [ -e "$keep" ]; then
    echo "Found $keep from an earlier run. Move it back to $data first."
    exit 1
fi
[ -e "$data" ] && mv "$data" "$keep"
wav="$pw/simulator/sdcard/music/sp-test.wav"
restore() {
    rm -rf "$data"
    if [ "$name" = track ]; then  # the track, and the louder copies SongPad made of it
        rm -f "$wav" "${wav%/*}"/sp[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f].wav
    fi
    if [ -e "$keep" ]; then mv "$keep" "$data"; fi
}
trap restore EXIT
if [ "$name" = track ]; then
    mkdir -p "$pw/simulator/sdcard/music"
    python3 "$here/../test_wave.py" make "$wav"
fi
if [ "${name#lock}" != "$name" ]; then  # a lock that is already on (gen.py knows its key)
    mkdir -p "$data"
    printf '{"lock": {"k": "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567", "t": 0, "n": 0, "s": "", "b": ""}}' \
        > "$data/settings.json"
fi
if [ "$name" = vault2 ]; then  # a card that is encrypted already: the example songs, sealed
    mkdir -p "$data/songs" "$data/ideas" "$data/exports"
    python3 "$repo/tools/card.py" examples "$pw/simulator/sdcard" > /dev/null
    SONGPAD_PASSPHRASE=tapedeckfourtrack python3 "$repo/tools/vault.py" seal "$data" "$data.sealed" > /dev/null
    rm -rf "$data"
    mv "$data.sealed" "$data"
fi
python3 -I "$here/gen.py" "$here/$name.dsl" > "$out/$name.txt"
frames=$(awk '$1=="wait"{f+=$2} $1=="keys"{f+=1} END{print f+40}' "$out/$name.txt")
(cd "$pw" && sh tools/run-micropython-desktop.sh --headless --audio silent --network offline \
    --board picocalc-pico2w --apps-source "$repo/apps" --app SongPad \
    --script "$out/$name.txt" --frames "$frames" --screenshot "$out/$name.bmp") > "$out/$name.log" 2>&1
if grep -n "Traceback\|Error\|\[SongPad\]" "$out/$name.log"; then
    echo "FAILED: see $out/$name.log"
    exit 1
fi
if command -v sips >/dev/null; then
    sips -s format png "$out/$name.bmp" --out "$out/$name.png" >/dev/null
fi
cp -R "$data" "$out/$name-data" 2>/dev/null || true
echo "ok: $name ($frames frames), last screen in $out/$name.png"
