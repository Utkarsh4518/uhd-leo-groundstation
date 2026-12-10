#!/usr/bin/env bash
# Week 6: highest pass over TUHH Hamburg in the next 24 h for the two recorded
# satellites still in orbit, then the Skyfield cross-check.
# Usage: week6_passes.sh [start ISO UTC, default now]
set -euo pipefail
cd "$HOME/groundstation"
START="${1:-$(date -u +%Y-%m-%dT%H:%M:%SZ)}"
mkdir -p results/week6
python3 tools/leo_pass.py config/tle/39444.tle --name AO-73 --freq 145.935e6 \
  --start "$START" --hours 24 --out results/week6/ao73
python3 tools/leo_pass.py config/tle/39430.tle --name GOMX-1 --freq 437.250e6 \
  --start "$START" --hours 24 --link bit_rate_bps=4800 --out results/week6/gomx1
echo "--- cross-check (Skyfield)"
python3 tools/leo_pass_check.py results/week6/ao73
python3 tools/leo_pass_check.py results/week6/gomx1
