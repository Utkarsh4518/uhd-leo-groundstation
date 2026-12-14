#!/usr/bin/env bash
# Week 8, E5: pass-level prediction (link budget + measured decoder curves) vs
# decodes through the emulated channel, every 15 s across the 10 Dec passes.
#   raw   : no Doppler correction (decoder sees the full pass Doppler)
#   tle   : corrected with a TLE ~4 days off (decoder sees the residual, E3)
# GOMX-1 runs with +6 dB margin (budget alone is below its threshold) so the
# SNR side is in its transition region too.
set -uo pipefail
cd "$HOME/groundstation"; source scripts/env.sh
export OUT_DIR=results/week8
D="bash scripts/week7_pass_demo.sh"
TAG=raw $D ao73 AO-73 results/week6/ao73.csv 1200 15 | tail -n 1
TAG=tle $D ao73 AO-73 results/week8/tle_ao73_residual.csv 1200 15 | tail -n 1
MARGIN_DB=6 TAG=raw_m6 $D gomx_1 GOMX-1 results/week6/gomx1.csv 4800 15 | tail -n 1
MARGIN_DB=6 TAG=tle_m6 $D gomx_1 GOMX-1 results/week8/tle_gomx1_residual.csv 4800 15 | tail -n 1
P="python3 tools/pass_predict.py"
E=results/week8
$P --label "AO-73 raw" --decode $E/pass_ao73_raw/decode.csv --e1 $E/e1_ebn0_ao73.csv --e2 $E/e2_offset_ao73.csv
$P --label "AO-73 TLE-corrected" --decode $E/pass_ao73_tle/decode.csv --e1 $E/e1_ebn0_ao73.csv --e2 $E/e2_offset_ao73.csv
$P --label "GOMX-1 raw +6 dB" --margin-db 6 --decode $E/pass_gomx_1_raw_m6/decode.csv --e1 $E/e1_ebn0_gomx1.csv \
   --e2 $E/e2_offset_gomx1.csv $E/e2_offset_gomx1_fine.csv
$P --label "GOMX-1 TLE-corrected +6 dB" --margin-db 6 --decode $E/pass_gomx_1_tle_m6/decode.csv --e1 $E/e1_ebn0_gomx1.csv \
   --e2 $E/e2_offset_gomx1.csv $E/e2_offset_gomx1_fine.csv
echo PASS_COMPARE_DONE
