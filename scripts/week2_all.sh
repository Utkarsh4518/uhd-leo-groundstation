#!/usr/bin/env bash
# Live decode for every satellite: restart the simulator with each recording,
# run the live chain, and compare every decoded frame with the frames
# gr_satellites decodes from the original WAV.
# Run with NO other simulator instance running.
set -uo pipefail
source "$(dirname "$0")/sats.sh"
SECS="${1:-20}"
LOG="$HOME/groundstation/logs/week2"

printf "%-8s %-8s %8s %10s %12s\n" key sat decoded identical overflows
for entry in "${SATS[@]}"; do
  IFS="|" read -r key sat _ <<<"$entry"
  bash "$HOME/groundstation/scripts/run_sim.sh" "$IQ_DIR/$key.ini" >"$LOG/${key}_sim.txt" 2>&1 &
  sim=$!
  for _ in $(seq 30); do grep -q "RPC server ready" "$LOG/${key}_sim.txt" && break; sleep 1; done
  res=$(bash "$HOME/groundstation/scripts/week2_chain.sh" "$key" "$SECS" 2>&1)
  kill -INT "$sim"; sleep 2; pkill -f "[u]srp_hwd.py" 2>/dev/null; sleep 1

  # a live frame counts as identical if it equals any frame from the WAV decode
  n=$(grep -c "pdu length" "$LOG/${key}_chain.txt")
  ok=0
  for i in $(seq 1 "$n"); do
    live=$(awk -v k="$i" '/pdu length/{n++} n==k && /^[0-9a-f]{4}: /{print}' "$LOG/${key}_chain.txt")
    for j in $(seq 1 "$(grep -c 'pdu length' "$LOG/${key}_wav.txt")"); do
      ref_j=$(awk -v k="$j" '/pdu length/{n++} n==k && /^[0-9a-f]{4}: /{print}' "$LOG/${key}_wav.txt")
      [ "$live" = "$ref_j" ] && { ok=$((ok + 1)); break; }
    done
  done
  ovf=$(echo "$res" | grep -o "overflows [0-9]*" | awk '{print $2}')
  printf "%-8s %-8s %8s %10s %12s\n" "$key" "$sat" "$n" "$ok/$n" "${ovf:-?}"
done
