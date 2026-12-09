#!/usr/bin/env bash
# Sweep the FM re-modulation deviation (sign = polarity) for one recording and
# count frames gr_satellites decodes from the resulting IQ file.
# Usage: sweep_fm.sh <key> <satellite> dev1 dev2 ...
set -uo pipefail
key="$1"; sat="$2"; shift 2
wav="$HOME/groundstation/data/recordings/$key.wav"
tmp="$(mktemp -d)"
for dev in "$@"; do
  python3 "$HOME/groundstation/tools/audio_to_iq.py" "$wav" "$tmp/x.cf32" --mode fm --deviation "$dev" --upsample 10 >/dev/null
  n=$(timeout 300 gr_satellites "$sat" --rawfile "$tmp/x.cf32" --iq --samp_rate 480e3 --hexdump 2>&1 | grep -c "pdu length")
  echo "deviation $dev Hz -> $n frames"
done
rm -rf "$tmp"
