#!/usr/bin/env bash
# How fast does gr_satellites decode our 480 kSps IQ compared with real time?
# speed > 1x means it could keep up with a live stream (on average).
source "$(dirname "$0")/sats.sh"
for entry in "${SATS[@]}"; do
  IFS="|" read -r key sat _ <<<"$entry"
  f="$IQ_DIR/$key.cf32"
  secs=$(python3 -c "import os; print(os.path.getsize('$f') / 8 / $IQ_RATE)")
  t0=$(date +%s.%N)
  gr_satellites "$sat" --rawfile "$f" --iq --samp_rate "$IQ_RATE" --hexdump >/dev/null 2>&1
  t1=$(date +%s.%N)
  python3 -c "w=$t1-$t0; s=$secs; print(f'{\"$key\":8s} signal {s:5.2f} s, decode {w:5.2f} s wall -> {s/w:5.2f}x real time')"
done
