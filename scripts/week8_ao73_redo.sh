#!/usr/bin/env bash
# Week 8: regenerate the AO-73 IQ with the measured audio carrier (600 Hz, was
# assumed 1500 Hz -> carrier sat at -899 Hz), check it, and redo the AO-73 sweeps.
# Also refine the GOMX-1 offset sweep (500 Hz steps, 12 trials) to test the dips.
set -euo pipefail
cd "$HOME/groundstation"; source scripts/env.sh; source scripts/sats.sh
mv -f data/iq/ao73.cf32 data/iq/ao73_carrier-899hz.cf32
python3 tools/audio_to_iq.py data/recordings/ao73.wav data/iq/ao73.cf32 --mode ssb --f-carrier 600 --upsample 10 >/dev/null
python3 tools/carrier_check.py data/iq/ao73.cf32
n=$(gr_satellites AO-73 --rawfile data/iq/ao73.cf32 --iq --samp_rate 480e3 --hexdump 2>&1 | grep -c "pdu length")
echo "corrected IQ decodes $n frame(s) from file"
S="python3 tools/decode_sweep.py"; R=results/week8
mkdir -p $R/ao73_carrier-899hz && mv -f $R/e1_ebn0_ao73.csv $R/e2_offset_ao73.csv $R/e4_rfi_*_ao73.csv $R/ao73_carrier-899hz/
$S --key ao73 --sat AO-73 --rb 1200 --trials 8 --vary "--snr-ref-db {snr}" \
   --values=$(seq -s, 0 1 16) --out $R/e1_ebn0_ao73.csv
$S --key ao73 --sat AO-73 --rb 1200 --trials 6 --ebn0-ref 30 --fixed "--snr-ref-db {snr_ref}" \
   --vary "--const-doppler {v}" --values=$(seq -s, -3000 250 3000) --out $R/e2_offset_ao73.csv
INR=$(seq -s, -10 2.5 20)
$S --key ao73 --sat AO-73 --rb 1200 --trials 6 --ebn0-ref 13.6 --fixed "--snr-ref-db {snr_ref}" \
   --vary "--rfi cw:300:{inr}" --values=$INR --out $R/e4_rfi_inband_ao73.csv
$S --key ao73 --sat AO-73 --rb 1200 --trials 6 --ebn0-ref 13.6 --fixed "--snr-ref-db {snr_ref}" \
   --vary "--rfi cw:50000:{inr}" --values=$INR --out $R/e4_rfi_outband_ao73.csv
$S --key gomx_1 --sat GOMX-1 --rb 4800 --trials 12 --ebn0-ref 36 --fixed "--snr-ref-db {snr_ref}" \
   --vary "--const-doppler {v}" --values=$(seq -s, -6000 500 6000) --out $R/e2_offset_gomx1_fine.csv
echo REDO_DONE
