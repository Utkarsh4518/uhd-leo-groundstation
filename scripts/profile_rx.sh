#!/usr/bin/env bash
# Week 5: profile UHD's receive path while benchmark_rate streams from the
# C++ data plane.
#   1. perf stat (5 s): task clock, context switches, and syscall counts
#      (recvfrom/poll/futex) -> per-packet rates
#   2. perf record (8 s): call-graph samples (software cpu-clock; WSL2 has
#      no hardware PMU) for flame graphs
# Usage: profile_rx.sh <batch> <fc32|sc16> [rate] [tag]
# Needs: kernel.perf_event_paranoid=-1 (and kptr_restrict=0 for kernel symbols)
set -euo pipefail
source "$(dirname "$0")/env.sh"
BATCH="${1:-1}"; FMT="${2:-fc32}"; RATE="${3:-61.44e6}"; TAG="${4:-b${BATCH}_${FMT}}"
PERF="$(ls -d /usr/lib/linux-tools/*/perf 2>/dev/null | sort -V | tail -1)"
[ -x "$PERF" ] || { echo "perf not found under /usr/lib/linux-tools"; exit 1; }
OUT="$GS_ROOT/results/week5/$TAG"; mkdir -p "$OUT"
SPP=371

export GS_SIM_DATA_PLANE=cpp GS_GEN_BATCH="$BATCH"
bash "$GS_ROOT/scripts/run_sim.sh" >"$OUT/sim.log" 2>&1 &
for _ in $(seq 60); do grep -q "RPC server ready" "$OUT/sim.log" && break; sleep 0.5; done

DEV_ARGS="type=e3xx,addr=127.0.0.1${PROFILE_DEV_ARGS:+,$PROFILE_DEV_ARGS}"  # extra args via env
echo "device args: $DEV_ARGS" >"$OUT/args.txt"
stdbuf -oL -eL "$GS_PREFIX/lib/uhd/examples/benchmark_rate" --args "$DEV_ARGS" \
  --rx_rate "$RATE" --duration 22 --channels 0 --rx_cpu "$FMT" >"$OUT/bench.log" 2>&1 &
BP=$!
for _ in $(seq 200); do grep -q "Testing receive rate" "$OUT/bench.log" && break; sleep 0.1; done
sleep 2  # settle

# 1. counts (whole process, all threads). Syscall tracepoints need a readable
# tracefs: sudo mount -o remount,mode=755 /sys/kernel/tracing
SYSCALL_EVENTS=()
if [ -r /sys/kernel/tracing/events/syscalls/sys_enter_poll/id ]; then
  SYSCALL_EVENTS=(-e syscalls:sys_enter_recvfrom,syscalls:sys_enter_poll,syscalls:sys_enter_futex,syscalls:sys_enter_sched_yield)
else
  echo "note: tracefs not readable, skipping syscall counts" >&2
fi
"$PERF" stat -x, -o "$OUT/stat.csv" -p "$BP" \
  -e task-clock,context-switches,cpu-migrations,page-faults "${SYSCALL_EVENTS[@]}" \
  -- sleep 5
# per-thread task clock, to see which UHD thread does the work
"$PERF" stat --per-thread -x, -o "$OUT/stat_threads.csv" -p "$BP" -e task-clock -- sleep 3

# 2. call graphs. UHD is built without frame pointers, so unwind with DWARF.
"$PERF" record -q -F 997 --call-graph dwarf,32768 -p "$BP" -o "$OUT/perf.data" -- sleep 8 2>/dev/null

wait "$BP" || true
pkill -INT -f "[u]srp_hwd.py" || true; sleep 2; pkill -f "[u]srp_hwd.py" || true

# summary: per-packet syscall and switch rates over the 5 s stat window
python3 - "$OUT" "$RATE" "$SPP" <<'EOF'
import csv, json, sys
out, rate, spp = sys.argv[1], float(sys.argv[2]), int(sys.argv[3])
vals = {}
for row in csv.reader(open(f"{out}/stat.csv")):
    if len(row) > 2 and row[0] and not row[0].startswith("#"):
        try:
            vals[row[2]] = float(row[0])
        except ValueError:
            pass
pkts = rate / spp * 5.0
summary = {"packets_in_window": round(pkts),
           "cpu_pct_of_core": round(vals.get("task-clock", 0) / 5000 * 100, 1)}
for k, v in vals.items():
    if k != "task-clock":
        summary[f"{k.split(':')[-1]}_per_pkt"] = round(v / pkts, 3)
summary["cpu_us_per_pkt"] = round(vals.get("task-clock", 0) * 1000 / pkts, 3)
bench = open(f"{out}/bench.log").read()
for key in ("Num received samples", "Num dropped samples", "Num overruns detected", "Num sequence errors (Rx)"):
    for line in bench.splitlines():
        if key in line:
            summary[key] = int(line.split()[-1])
json.dump(summary, open(f"{out}/summary.json", "w"), indent=1)
print(json.dumps(summary))
EOF
