#!/usr/bin/env bash
# Start the simulator with one recording, run the live chain, stop the simulator.
# Usage: week2_one.sh <key> [seconds] [gap_s]
set -uo pipefail
source "$(dirname "$0")/sats.sh"
key="$1"; secs="${2:-20}"; gap="${3:-}"
LOG="$HOME/groundstation/logs/week2"
ini="$IQ_DIR/$key.ini"
if [ -n "$gap" ]; then
  sed "s/^gap_s = .*/gap_s = $gap/" "$ini" >"/tmp/${key}_gap.ini"; ini="/tmp/${key}_gap.ini"
fi
bash "$HOME/groundstation/scripts/run_sim.sh" "$ini" >"$LOG/${key}_sim.txt" 2>&1 &
sim=$!
for _ in $(seq 30); do grep -q "RPC server ready" "$LOG/${key}_sim.txt" 2>/dev/null && break; sleep 1; done
bash "$HOME/groundstation/scripts/week2_chain.sh" "$key" "$secs"
kill -INT "$sim"; sleep 2; pkill -f "[u]srp_hwd.py" 2>/dev/null; sleep 1
