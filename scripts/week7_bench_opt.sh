#!/usr/bin/env bash
# Week 7 optimisation A/B: add one optimisation at a time, full channel
# (delay + Doppler + gain + noise + RFI), GOMX-1 pass, 40 M samples, 3 repeats.
set -euo pipefail
source "$(dirname "$0")/env.sh"
OUT="$GS_ROOT/results/week7"; mkdir -p "$OUT"
IN=/tmp/chanemu_bench_in.cf32
[ -f "$IN" ] || python3 -c "
import numpy as np; r=np.random.default_rng(0)
(0.5*(r.standard_normal(1<<22)+1j*r.standard_normal(1<<22))).astype(np.complex64).tofile('$IN')"
P="$GS_ROOT/results/week6/gomx1.csv"
J="$OUT/bench_opt.jsonl"; : >"$J"
run() { # tag fs rfi_offset flags...
  local tag=$1 fs=$2 rfi=$3; shift 3
  for r in 1 2 3; do
    s=$(chanemu --in "$IN" --out /dev/null --fs "$fs" --block 4096 --loop 10 --profile "$P" --t0 -400 \
        --snr-ref-db 20 --rfi "cw:$rfi:10" "$@" 2>&1 | sed -n 's/^chanemu stats: //p')
    echo "{\"tag\": \"$tag\", \"repeat\": $r, \"stats\": $s}" >>"$J"
  done
  echo "$tag done"
}
for fs in 480000 61.44e6; do
  rfi=$(python3 -c "print(int($fs/19.2))")
  k=$([ "$fs" = 480000 ] && echo 480k || echo 61M)
  run "1_baseline_$k"        "$fs" "$rfi" --mixer sincos --delay-mode exact --noise scalar
  run "2_simd_mixer_$k"      "$fs" "$rfi" --mixer simd   --delay-mode exact --noise scalar
  run "3_plus_block_delay_$k" "$fs" "$rfi" --mixer simd  --delay-mode block --noise scalar
  run "4_plus_simd_noise_$k" "$fs" "$rfi" --mixer simd   --delay-mode block --noise simd
done
echo BENCH_OPT_DONE
