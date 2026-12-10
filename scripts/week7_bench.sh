#!/usr/bin/env bash
# Week 7 emulator benchmarks: throughput, ns/sample per stage, block latency.
# Input: 4 M samples of complex noise, looped 10x (40 M samples per run), output
# discarded (/dev/null) so we time the channel, not the disk. 3 repeats each.
set -euo pipefail
source "$(dirname "$0")/env.sh"
OUT="$GS_ROOT/results/week7"; mkdir -p "$OUT"
IN=/tmp/chanemu_bench_in.cf32
[ -f "$IN" ] || python3 -c "
import numpy as np; r=np.random.default_rng(0)
(0.5*(r.standard_normal(1<<22)+1j*r.standard_normal(1<<22))).astype(np.complex64).tofile('$IN')"
P="$GS_ROOT/results/week6/gomx1.csv"   # the harder pass: +-9.7 kHz, 87 Hz/s
J="$OUT/bench.jsonl"; : >"$J"
run() { # tag fs block mixer extra...
  local tag=$1 fs=$2 blk=$3 mix=$4; shift 4
  for r in 1 2 3; do
    s=$(chanemu --in "$IN" --out /dev/null --fs "$fs" --block "$blk" --mixer "$mix" --loop 10 \
        --profile "$P" --t0 -400 --snr-ref-db 20 "$@" 2>&1 | sed -n 's/^chanemu stats: //p')
    echo "{\"tag\": \"$tag\", \"repeat\": $r, \"stats\": $s}" >>"$J"
  done
  echo "$tag done"
}
# full channel (delay + Doppler + gain + noise + RFI)
run full_simd_480k    480000   4096  simd   --rfi cw:25000:10
run full_sincos_480k  480000   4096  sincos --rfi cw:25000:10
run full_simd_61M     61.44e6  4096  simd   --rfi cw:2500000:10
run full_sincos_61M   61.44e6  4096  sincos --rfi cw:2500000:10
# block size vs latency (480 kSps, SIMD)
for b in 256 1024 16384 65536; do run "block${b}_480k" 480000 "$b" simd --rfi cw:25000:10; done
# Doppler-only cost, SIMD vs sincos (no delay/gain/noise/RFI)
run dopp_only_simd   480000 4096 simd   --no-delay --no-gain
run dopp_only_sincos 480000 4096 sincos --no-delay --no-gain
echo BENCH_DONE
