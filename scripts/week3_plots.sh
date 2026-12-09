#!/usr/bin/env bash
# Render the week-3 charts from the sweep CSVs.
set -euo pipefail
cd "$HOME/groundstation/results/week3"
mkdir -p plots
P="$HOME/groundstation/tools/plot_svg.py"
python3 "$P" rate   rate_sendpath.csv plots/rate.svg
python3 "$P" cpu    rate_sendpath.csv plots/cpu.svg
python3 "$P" stages rate_sendpath.csv plots/stages.svg 30.72e6
python3 "$P" frames frame_size.csv    plots/frames.svg
ls -l plots
