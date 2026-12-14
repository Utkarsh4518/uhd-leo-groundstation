#!/usr/bin/env bash
# Week 8, E2 + E4.
#  E2: decode vs constant frequency offset at ample SNR -> exact Doppler tolerance
#  E4: decode vs CW interference (in-band INR, link-budget convention) at the
#      measured 90% Eb/N0 threshold + 6 dB, interferer in-band and out-of-band.
# Note: value lists that start with "-" must be passed as --values=... (argparse).
set -euo pipefail
cd "$HOME/groundstation"; source scripts/env.sh
S="python3 tools/decode_sweep.py"
R=results/week8
$S --key ao73 --sat AO-73 --rb 1200 --trials 6 --ebn0-ref 30 --fixed "--snr-ref-db {snr_ref}" \
   --vary "--const-doppler {v}" --values=$(seq -s, -3000 250 3000) --out $R/e2_offset_ao73.csv
$S --key gomx_1 --sat GOMX-1 --rb 4800 --trials 6 --ebn0-ref 36 --fixed "--snr-ref-db {snr_ref}" \
   --vary "--const-doppler {v}" --values=$(seq -s, -12000 1000 12000) --out $R/e2_offset_gomx1.csv
# E4: run at Eb/N0 13.6 dB (AO-73) and 32.4 dB (GOMX-1), 6 dB above the thresholds
# measured at the time. The AO-73 threshold became 5.6 dB after the carrier fix.
INR=$(seq -s, -10 2.5 20)
$S --key ao73 --sat AO-73 --rb 1200 --trials 6 --ebn0-ref 13.6 --fixed "--snr-ref-db {snr_ref}" \
   --vary "--rfi cw:300:{inr}" --values=$INR --out $R/e4_rfi_inband_ao73.csv
$S --key ao73 --sat AO-73 --rb 1200 --trials 6 --ebn0-ref 13.6 --fixed "--snr-ref-db {snr_ref}" \
   --vary "--rfi cw:50000:{inr}" --values=$INR --out $R/e4_rfi_outband_ao73.csv
$S --key gomx_1 --sat GOMX-1 --rb 4800 --trials 6 --ebn0-ref 32.4 --fixed "--snr-ref-db {snr_ref}" \
   --vary "--rfi cw:3000:{inr}" --values=$INR --out $R/e4_rfi_inband_gomx1.csv
$S --key gomx_1 --sat GOMX-1 --rb 4800 --trials 6 --ebn0-ref 32.4 --fixed "--snr-ref-db {snr_ref}" \
   --vary "--rfi cw:60000:{inr}" --values=$INR --out $R/e4_rfi_outband_gomx1.csv
