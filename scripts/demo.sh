#!/usr/bin/env bash
# Live demo for a screen recording (about 3 minutes of runtime).
# Press Enter to move to each step. DEMO_AUTO=1 runs without pausing (testing).
set -uo pipefail
cd "$(dirname "$0")/.."
source scripts/env.sh
ARGS="type=e3xx,addr=127.0.0.1"

step() {
  printf '\n\033[1;34m== %s\033[0m\n' "$1"
  [ "${DEMO_AUTO:-0}" = 1 ] || read -r -p "   (Enter) " _
}
quiet() { grep -v -i -E "sock buff|sysctl|application notes|buff_size|could not be resized|CODEC|^\[INFO\]"; }
stop_sim() { pkill -INT -f "[u]srp_hwd.py" 2>/dev/null; sleep 2; pkill -f "[u]srp_hwd.py" 2>/dev/null; sleep 1; }
trap stop_sim EXIT

step "1. UHD finds a USRP that is not there: the emulated E320"
stop_sim
export GS_SIM_DATA_PLANE=cpp
bash scripts/run_sim.sh >/tmp/demo_sim.log 2>&1 &
for _ in $(seq 60); do grep -q "RPC server ready" /tmp/demo_sim.log && break; sleep 0.5; done
uhd_find_devices --args "$ARGS" 2>&1 | quiet

step "2. UHD receives 30.72 Msps from the C++ data plane (10 s)"
"$GS_PREFIX/lib/uhd/examples/benchmark_rate" --args "$ARGS" --rx_rate 30.72e6 --duration 10 --channels 0 2>&1 \
  | grep -E "Testing receive|Num received|Num dropped|overruns detected|sequence errors \(Rx"
stop_sim

step "3. Real telemetry through the emulated radio: AU02 (AFSK 4800)"
bash scripts/week2_one.sh au02 15 2>&1 | grep -E "uhd_rx|frames decoded"
grep -m1 -A4 "pdu length" logs/week2/au02_chain.txt

step "4. A satellite pass: AO-73, 200 s before closest approach"
decode() {  # profile label
  chanemu --in data/iq/ao73.cf32 --out /tmp/demo_pass.cf32 --fs 480000 --profile "$1" \
    --t0 -200 --snr-ref-db 16 2>/dev/null
  n=$(gr_satellites AO-73 --rawfile /tmp/demo_pass.cf32 --iq --samp_rate 480e3 --hexdump 2>&1 | grep -c "pdu length")
  printf '   %-44s frames decoded: %s\n' "$2" "$n"
}
decode results/week6/ao73.csv              "raw Doppler (about +3.3 kHz)"
decode results/week8/tle_ao73_residual.csv "corrected with a 4-day-old orbit (residual)"

step "5. Where UHD spends its time, and what the link budget predicted"
echo "   Open: results/week5/plots/flame_rx_61msps.svg"
echo "         results/week8/plots/pass_ao73.svg"
echo "         results/week10/plots/throughput.svg"
step "Done"
