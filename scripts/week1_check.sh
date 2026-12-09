#!/usr/bin/env bash
# Week 1 "done when" check: UHD finds the simulated USRP and receives samples.
# Start the simulator first (scripts/run_sim.sh) in another shell.
source "$(dirname "$0")/env.sh"
ARGS="type=e3xx,addr=127.0.0.1"
export UHD_TIMEOUT_MULTIPLIER="${UHD_TIMEOUT_MULTIPLIER:-10}"
echo "=== uhd_find_devices"
timeout 60 uhd_find_devices --args "$ARGS"
echo "=== benchmark_rate (RX only, 1 Msps, 10 s)"
timeout 120 "$GS_PREFIX/lib/uhd/examples/benchmark_rate" \
  --args "$ARGS" --rx_rate 1e6 --duration 10 --channels 0
echo "EXIT=$?"
