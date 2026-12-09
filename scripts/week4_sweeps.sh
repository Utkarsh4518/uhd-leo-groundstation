#!/usr/bin/env bash
# Week 4 measurement set: C++ data plane (gen/chdr_gen) pushes UHD up to the
# E320's 61.44 Msps limit. About 20 minutes.
set -euo pipefail
cd "$HOME/groundstation"
R=results/week4
need=67108864
have=$(sysctl -n net.core.rmem_max)
if [ "$have" -lt "$need" ]; then
  echo "net.core.rmem_max is $have; run: sudo sysctl -w net.core.rmem_max=$need net.core.wmem_max=$need"
  exit 1
fi

# 1. Rate sweep, C++ data plane, 1 vs 8 packets per sendmmsg()
python3 tools/sweep.py --send-paths cpp --gen-batches 1,8 \
  --rates 10e6,20e6,30.72e6,40e6,50e6,61.44e6 --repeats 3 --duration 10 \
  --out $R/rate_cpp.csv

# 2. UHD host sample format: fc32 (convert sc16 -> float) vs sc16 (copy only)
for fmt in fc32 sc16; do
  python3 tools/sweep.py --send-paths cpp --gen-batches 8 --rates 30.72e6,61.44e6 \
    --repeats 3 --duration 10 --rx-cpu $fmt --out $R/format_$fmt.csv
done

# 3. Host buffering at the top rate
python3 tools/sweep.py --send-paths cpp --gen-batches 8 --rates 61.44e6 \
  --num-frames 32,512 --buff-sizes 212992,2500000,16777216 --repeats 2 --duration 10 \
  --out $R/buffers.csv
echo WEEK4_SWEEPS_DONE
