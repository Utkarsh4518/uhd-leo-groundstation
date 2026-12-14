#!/usr/bin/env bash
# Week 7 demo: a real recording through the emulated LEO channel at points
# across a pass, decoded with gr_satellites. For each time t in the pass the
# clip gets that moment's delay, Doppler (sweeping during the clip), path-loss
# gain and fixed noise (SNR follows the link budget), then is decoded from file.
# Usage: week7_pass_demo.sh <key> <satellite> <profile.csv> <bit_rate> [step_s] [extra chanemu args]
set -uo pipefail
source "$(dirname "$0")/env.sh"
KEY="$1"; SAT="$2"; PROF="$3"; RB="$4"; STEP="${5:-30}"; shift 5 || shift $#
EXTRA=("$@")
FS=480000
IQ="$GS_ROOT/data/iq/$KEY.cf32"
OUT="${OUT_DIR:-$GS_ROOT/results/week7}/pass_${KEY}${TAG:+_$TAG}"; mkdir -p "$OUT"
TMP=$(mktemp -d)
read -r T0 T1 EBN0_TCA < <(python3 -c "
import csv; r=list(csv.DictReader(open('$PROF')))
tca=min(r, key=lambda x: float(x['range_km']))
print(r[0]['t_from_tca_s'], r[-1]['t_from_tca_s'], tca['ebn0_db'])")
# SNR over the full 480 kHz band at TCA = Eb/N0 + 10log10(Rb/fs)
# MARGIN_DB (env): extra link margin on top of the budget, e.g. a bigger antenna
SNR_TCA=$(python3 -c "import math; print(round($EBN0_TCA + ${MARGIN_DB:-0} + 10*math.log10($RB/$FS), 2))")
echo "pass $T0..$T1 s, Eb/N0 at TCA $EBN0_TCA dB -> SNR over $FS Hz: $SNR_TCA dB"
echo "t_s,doppler_hz,doppler_rate_hz_s,ebn0_db,frames" >"$OUT/decode.csv"
t=$(python3 -c "import math; print(int(math.ceil($T0)))")
end=$(python3 -c "print(int(float($T1)) - 6)")
while [ "$t" -le "$end" ]; do
  chanemu --in "$IQ" --out "$TMP/x.cf32" --fs $FS --profile "$PROF" --t0 "$t" \
      --snr-ref-db "$SNR_TCA" "${EXTRA[@]}" 2>/dev/null
  n=$(timeout 300 gr_satellites "$SAT" --rawfile "$TMP/x.cf32" --iq --samp_rate $FS --hexdump 2>&1 | grep -c "pdu length")
  row=$(python3 -c "
import csv; r=list(csv.DictReader(open('$PROF')))
x=min(r, key=lambda x: abs(float(x['t_from_tca_s'])-($t+2.8)))
print(f\"{$t},{float(x['doppler_hz']):.1f},{float(x['doppler_rate_hz_s']):.2f},{float(x['ebn0_db']):.2f},$n\")")
  echo "$row" | tee -a "$OUT/decode.csv"
  t=$((t + STEP))
done
rm -rf "$TMP"
echo "frames decoded at $(awk -F, 'NR>1 && $5>0' "$OUT/decode.csv" | wc -l) of $(($(wc -l <"$OUT/decode.csv") - 1)) points"
