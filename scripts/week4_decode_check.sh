#!/usr/bin/env bash
# Decode real satellite telemetry through the C++ data plane and compare every
# frame with the frames decoded from the original WAV (same check as week 2).
# Usage: week4_decode_check.sh [seconds]
set -uo pipefail
source "$(dirname "$0")/sats.sh"
export GS_SIM_DATA_PLANE=cpp
SECS="${1:-20}"
LOG="$HOME/groundstation/logs/week2"
printf "%-8s %-8s %8s %10s %s\n" key sat decoded identical "data plane"
for entry in "${SATS[@]}"; do
  IFS="|" read -r key sat _ gap <<<"$entry"
  res=$(bash "$HOME/groundstation/scripts/week2_one.sh" "$key" "$SECS" "$gap" 2>&1)
  n=$(grep -c "pdu length" "$LOG/${key}_chain.txt")
  ok=0
  for i in $(seq 1 "$n"); do
    live=$(awk -v k="$i" '/pdu length/{n++} n==k && /^[0-9a-f]{4}: /{print}' "$LOG/${key}_chain.txt")
    for j in $(seq 1 "$(grep -c 'pdu length' "$LOG/${key}_wav.txt")"); do
      ref=$(awk -v k="$j" '/pdu length/{n++} n==k && /^[0-9a-f]{4}: /{print}' "$LOG/${key}_wav.txt")
      [ "$live" = "$ref" ] && { ok=$((ok + 1)); break; }
    done
  done
  plane=$(sed 's/\x1b\[[0-9;]*m//g' "$LOG/${key}_sim.txt" | grep -q "Data plane: launching chdr_gen" && echo "C++ chdr_gen" || echo "Python")
  printf "%-8s %-8s %8s %10s %s\n" "$key" "$sat" "$n" "$ok/$n" "$plane"
done
