#!/usr/bin/env bash
# Week 5 streaming profiles at 61.44 Msps: sender batch 1 vs 8, stock UHD vs a
# longer control-poll sleep, 2 interleaved rounds. Each run: perf stat
# (CPU, context switches, recvfrom/poll/futex per packet) + perf record.
# Usage: week5_profiles.sh <poll_sleep_us for the "tuned" case>
set -uo pipefail
TUNED_US="${1:-500}"
cd "$HOME/groundstation"
for round in 1 2; do
  for batch in 1 8; do
    for mode in stock tuned; do
      if [ "$mode" = stock ]; then unset UHD_CTRL_POLL_SLEEP_US
      else export UHD_CTRL_POLL_SLEEP_US="$TUNED_US"; fi
      tag="b${batch}_${mode}_r${round}"
      printf "%-18s " "$tag"
      bash scripts/profile_rx.sh "$batch" fc32 61.44e6 "$tag" 2>/dev/null | tail -n 1
      bash scripts/flame.sh "results/week5/$tag" \
        "UHD RX at 61.44 Msps, batch $batch, $mode control poll (round $round)" 30 >/dev/null
    done
  done
done
echo WEEK5_PROFILES_DONE
