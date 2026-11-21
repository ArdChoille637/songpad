#!/bin/sh
# Copy SongPad onto the PicoCalc SD card (volume PICOCALC) and eject it.
set -e
SD=/Volumes/PICOCALC
[ -d "$SD/picoware/apps" ] || { echo "SD card $SD not mounted (or no picoware/apps on it)"; exit 1; }
cd "$(dirname "$0")/.."
rsync -rt --exclude='__pycache__' --exclude='.DS_Store' apps/SongPad.py apps/spad "$SD/picoware/apps/"
find "$SD/picoware/apps/spad" -name '._*' -delete
diff -rq -x __pycache__ apps/spad "$SD/picoware/apps/spad" && cmp apps/SongPad.py "$SD/picoware/apps/SongPad.py"
sync && diskutil eject "$SD" && echo "SongPad installed - card ejected"
