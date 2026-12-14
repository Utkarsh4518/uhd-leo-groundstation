#!/usr/bin/env bash
# Week 8, E3: residual Doppler when correcting with a TLE ~4 days off.
set -euo pipefail
cd "$HOME/groundstation"; mkdir -p results/week8
python3 tools/tle_age.py results/week6/ao73.csv config/tle/39444.tle config/tle/2026-12-14/39444.tle \
  --freq 145.935e6 --out results/week8/tle_ao73
python3 tools/tle_age.py results/week6/gomx1.csv config/tle/39430.tle config/tle/2026-12-14/39430.tle \
  --freq 437.250e6 --out results/week8/tle_gomx1
