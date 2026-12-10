#!/usr/bin/env bash
# Week 6 charts from results/week6/{ao73,gomx1}.csv
set -euo pipefail
cd "$HOME/groundstation/results/week6"
mkdir -p plots
P="$HOME/groundstation/tools/plot_pass.py"
A="ao73.csv:AO-73, 145.935 MHz"
G="gomx1.csv:GOMX-1, 437.250 MHz"
SUB="Highest pass over TUHH Hamburg, 10 Dec 2026; SGP4 + own frame conversion, cross-checked with Skyfield"
python3 "$P" plots/doppler.svg doppler_hz 1e-3 kHz "Doppler shift over a pass: 3x the carrier, 3x the shift" "$SUB" "Doppler shift (kHz)" "$A" "$G"
python3 "$P" plots/doppler_rate.svg doppler_rate_hz_s 1 "Hz/s" "Doppler rate peaks at closest approach" "$SUB" "Doppler rate (Hz/s)" "$A" "$G"
python3 "$P" plots/delay.svg delay_ms 1 ms "One-way propagation delay over a pass" "$SUB" "Delay (ms)" "$A" "$G"
python3 "$P" plots/ebn0.svg ebn0_db 1 dB "Link budget over a pass (assumed station and satellite parameters)" "$SUB" "Eb/N0 (dB)" "$A" "$G"
ls -l plots
