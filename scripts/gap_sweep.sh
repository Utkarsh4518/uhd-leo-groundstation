#!/usr/bin/env bash
# Offline: decode N back-to-back copies of a recording with various noise gaps.
# Usage: gap_sweep.sh <key> <satellite> gap1 gap2 ...
key="$1"; sat="$2"; shift 2
for g in "$@"; do
  python3 "$HOME/groundstation/tools/repeat_iq.py" "$HOME/groundstation/data/iq/$key.cf32" /tmp/rep.cf32 --n 3 --gap-s "$g"
  echo "gap $g s: $(gr_satellites "$sat" --rawfile /tmp/rep.cf32 --iq --samp_rate 480e3 --hexdump 2>&1 | grep -c 'pdu length') of 3"
done
