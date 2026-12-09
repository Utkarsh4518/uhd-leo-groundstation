#!/usr/bin/env bash
# Download short known-good satellite recordings (48 kHz real audio WAVs) from
# the gr-satellites author's test collection:
#   https://github.com/daniestevez/satellite-recordings
set -euo pipefail
DEST="$HOME/groundstation/data/recordings"
mkdir -p "$DEST"
cd "$DEST"
for f in "$@"; do
  [ -f "$f" ] || curl -sSfL -o "$f" "https://raw.githubusercontent.com/daniestevez/satellite-recordings/master/$f"
done
ls -l
file ./*.wav
