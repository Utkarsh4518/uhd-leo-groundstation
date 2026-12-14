#!/usr/bin/env bash
# Week 8, E1 + E2: each decoder's required Eb/N0 and frequency-offset tolerance.
set -euo pipefail
cd "$HOME/groundstation"; source scripts/env.sh
S="python3 tools/decode_sweep.py"
R=results/week8; mkdir -p $R
# E1: decode vs Eb/N0 (constant channel: no Doppler, delay, gain or RFI)
$S --key ao73 --sat AO-73 --rb 1200 --trials 8 --vary "--snr-ref-db {snr}" \
   --values $(seq -s, 0 1 16) --out $R/e1_ebn0_ao73.csv
$S --key gomx_1 --sat GOMX-1 --rb 4800 --trials 8 --vary "--snr-ref-db {snr}" \
   --values $(seq -s, 6 2 36) --out $R/e1_ebn0_gomx1.csv
# E2: decode vs constant frequency offset, ample SNR (Eb/N0 30 dB)
$S --key ao73 --sat AO-73 --rb 1200 --trials 6 --ebn0-ref 30 --fixed "--snr-ref-db {snr_ref}" \
   --vary "--const-doppler {v}" --values $(seq -s, -3000 250 3000) --out $R/e2_offset_ao73.csv
$S --key gomx_1 --sat GOMX-1 --rb 4800 --trials 6 --ebn0-ref 36 --fixed "--snr-ref-db {snr_ref}" \
   --vary "--const-doppler {v}" --values $(seq -s, -12000 1000 12000) --out $R/e2_offset_gomx1.csv
echo CHARACTERISE_DONE
