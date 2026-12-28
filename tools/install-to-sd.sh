#!/bin/sh
# Copy SongPad onto the PicoCalc SD card (volume PICOCALC) and eject it.
#   --examples   also put the example songs in the card's song list
set -e
SD=/Volumes/PICOCALC
[ -d "$SD/picoware/apps" ] || { echo "SD card $SD not mounted (or no picoware/apps on it)"; exit 1; }
cd "$(dirname "$0")/.."
# The instrument sounds are generated, not kept in git: build them when missing or stale.
S=apps/spad/snd/n52.wav
if [ ! -f $S ] || [ tools/make_sounds.py -nt $S ] || [ apps/spad/shapes.py -nt $S ]; then
    python3 tools/make_sounds.py
fi
# --modify-window: FAT keeps times to 2 s, so without it unchanged files copy again
rsync -rt --modify-window=1 --exclude='__pycache__' --exclude='.DS_Store' apps/SongPad.py apps/spad "$SD/picoware/apps/"
rsync -rt --modify-window=1 --delete --exclude='.DS_Store' apps/spad/snd/ "$SD/picoware/apps/spad/snd/"
find "$SD/picoware/apps/spad" -name '._*' -delete
diff -rq -x __pycache__ -x .DS_Store apps/spad "$SD/picoware/apps/spad" && cmp apps/SongPad.py "$SD/picoware/apps/SongPad.py"
# Songs are never deleted or edited here. Folders the PicoCalc made are rebuilt so they
# cannot break when they fill up (see tools/card.py); a copy is kept in backups/ first.
python3 tools/card.py heal "$SD" || echo "!! song folders were left as they are (see above)"
if [ "$1" = "--examples" ]; then
    python3 tools/card.py examples "$SD" || echo "!! the example songs were not added (see above)"
fi
find "$SD/picoware/songpad" -name '._*' -delete 2>/dev/null || true
python3 tools/card.py list "$SD"
sync && diskutil eject "$SD" && echo "SongPad installed - card ejected"
