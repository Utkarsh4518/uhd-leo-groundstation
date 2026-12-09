#!/usr/bin/env bash
# Render the week-4 charts from the sweep CSVs.
set -euo pipefail
cd "$HOME/groundstation/results/week4"
mkdir -p plots
P="$HOME/groundstation/tools/plot_svg.py"
python3 "$P" uhdcpu  rate_cpp.csv plots/uhd_cpu.svg
python3 "$P" ceiling rate_cpp.csv plots/ceiling.svg
ls -l plots
