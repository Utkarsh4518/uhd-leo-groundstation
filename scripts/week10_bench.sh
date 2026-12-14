#!/usr/bin/env bash
# Week 10: pageable vs pinned vs mapped host memory, across chunk sizes, for the
# pipeline H2D -> mix -> FFT RFI detect -> D2H. 3 repeats; plus int vs FP64 NCO.
set -euo pipefail
source "$(dirname "$0")/env.sh"
OUT="$GS_ROOT/results/week10"; mkdir -p "$OUT"
J="$OUT/bench.jsonl"; : >"$J"
for chunk in 4096 16384 65536 262144 1048576 4194304; do
  for mem in pageable pinned mapped; do
    for r in 1 2 3; do
      s=$(gpudsp bench --mem "$mem" --chunk "$chunk" --total 268435456)
      echo "{\"repeat\": $r, \"stats\": $s}" >>"$J"
    done
    echo "chunk $chunk $mem done"
  done
done
for r in 1 2 3; do
  s=$(gpudsp bench --mem pinned --chunk 1048576 --total 268435456 --nco fp64)
  echo "{\"repeat\": $r, \"stats\": $s}" >>"$J"
done
nvidia-smi --query-gpu=name,driver_version,clocks.max.sm,power.limit --format=csv,noheader >"$OUT/gpu.txt" 2>/dev/null || true
echo BENCH_DONE
