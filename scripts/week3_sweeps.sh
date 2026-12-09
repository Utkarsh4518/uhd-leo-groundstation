#!/usr/bin/env bash
# Week 3 baseline measurement set (about 25 minutes). Needs:
#   sudo sysctl -w net.core.rmem_max=67108864 net.core.wmem_max=67108864
set -euo pipefail
cd "$HOME/groundstation"
R=results/week3
echo "rmem_max=$(sysctl -n net.core.rmem_max) wmem_max=$(sysctl -n net.core.wmem_max)"

# 1. Throughput vs requested rate, stock simulator send path vs direct send
python3 tools/sweep.py --send-paths queue,direct \
  --rates 1e6,2e6,4e6,6e6,8e6,10e6,12e6,16e6,20e6,30.72e6 --repeats 2 --duration 10 \
  --out $R/rate_sendpath.csv

# 2. Frame size (bigger packets = fewer per-packet costs) at a saturating rate
python3 tools/sweep.py --send-paths queue,direct --rates 30.72e6 \
  --frame-sizes 1472,2000,4000,8000 --repeats 2 --duration 10 \
  --out $R/frame_size.csv

# 3. Host-side buffering just below the ceiling: num_recv_frames x recv_buff_size
python3 tools/sweep.py --send-paths queue --rates 8e6 \
  --num-frames 16,32,64,128,512 --buff-sizes 212992,2500000,16777216 --duration 10 \
  --out $R/buffers.csv
echo WEEK3_SWEEPS_DONE
