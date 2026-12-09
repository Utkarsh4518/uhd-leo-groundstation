#!/usr/bin/env bash
# Week 5: what does UHD cost with the device open and NOT streaming, and how
# fast are control round trips? Usage: ctrl_cost.sh <tag>
set -euo pipefail
source "$(dirname "$0")/env.sh"
TAG="${1:-stock}"
PERF="$(ls -d /usr/lib/linux-tools/*/perf | sort -V | tail -n 1)"
OUT="$GS_ROOT/results/week5/ctrl_$TAG"; mkdir -p "$OUT"
cleanup() { pkill -f "[c]trl_bench.py" || true; pkill -INT -f "[u]srp_hwd.py" || true; sleep 2; pkill -f "[u]srp_hwd.py" || true; }
cleanup  # no leftovers from an earlier run
bash "$GS_ROOT/scripts/run_sim.sh" >"$OUT/sim.log" 2>&1 &
for _ in $(seq 60); do grep -q "RPC server ready" "$OUT/sim.log" && break; sleep 0.5; done

# 1. idle: device open, no streaming
python3 "$GS_ROOT/tools/ctrl_bench.py" idle 14 >"$OUT/idle.log" 2>&1 &
IDLE=$!
for _ in $(seq 300); do grep -q "^READY" "$OUT/idle.log" && break; sleep 0.1; done
PID=$(awk '/^READY/{print $2}' "$OUT/idle.log")
if [ -z "$PID" ]; then
  echo "{\"tag\": \"$TAG\", \"error\": \"device did not open within 30 s\"}" | tee "$OUT/summary.json"
  cleanup; exit 0
fi
sleep 2
"$PERF" stat -x, --per-thread -o "$OUT/idle_threads.csv" -p "$PID" -e task-clock,context-switches -- sleep 5
wait "$IDLE" || true  # not a bare wait: that would also wait for the simulator
# 2. control round-trip latency
timeout 120 python3 "$GS_ROOT/tools/ctrl_bench.py" peek 2000 2>/dev/null | tail -n 1 >"$OUT/peek.json"
[ -s "$OUT/peek.json" ] || echo '{"peek_error": "no result"}' >"$OUT/peek.json"
cleanup

python3 - "$OUT" <<'EOF'
import csv, json, sys
out = sys.argv[1]
threads = {}
for row in csv.reader(open(f"{out}/idle_threads.csv")):
    if len(row) > 3 and row[0] and not row[0].startswith("#"):
        name, val, ev = row[0], row[1], row[3]
        try:
            threads.setdefault(name, {})[ev] = float(val)
        except ValueError:
            pass
tot_ms = sum(t.get("task-clock", 0) for t in threads.values())
tot_cs = sum(t.get("context-switches", 0) for t in threads.values())
busiest = sorted(threads.items(), key=lambda kv: -kv[1].get("task-clock", 0))[:3]
res = {"idle_cpu_pct_of_core": round(tot_ms / 5000 * 100, 2),
       "idle_wakeups_per_s": round(tot_cs / 5),
       "busiest_threads": {k: {"cpu_pct": round(v.get("task-clock", 0) / 5000 * 100, 2),
                               "switches_per_s": round(v.get("context-switches", 0) / 5)} for k, v in busiest},
       **json.load(open(f"{out}/peek.json"))}
json.dump(res, open(f"{out}/summary.json", "w"), indent=1)
print(json.dumps(res))
EOF
