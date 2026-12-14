#!/usr/bin/env bash
# Week 10 extras: does double buffering (2 streams) actually overlap copies with
# kernels, and what does the same detector cost on the CPU?
set -euo pipefail
source "$(dirname "$0")/env.sh"
OUT="$GS_ROOT/results/week10"; J="$OUT/slots.jsonl"; : >"$J"
for r in 1 2 3; do
  for slots in 1 2; do
    for mem in pageable pinned mapped; do
      s=$(gpudsp bench --mem "$mem" --chunk 1048576 --total 268435456 --slots "$slots")
      echo "{\"slots\": $slots, \"stats\": $s}" >>"$J"
    done
  done
done
python3 - "$J" <<'EOF'
import json, statistics, sys
from collections import defaultdict
by = defaultdict(list)
for l in open(sys.argv[1]):
    r = json.loads(l)
    by[(r["stats"]["mem"], r["slots"])].append(r["stats"]["end_to_end_msps"])
for mem in ("pageable", "pinned", "mapped"):
    one, two = statistics.median(by[(mem, 1)]), statistics.median(by[(mem, 2)])
    print(f"{mem:9s} 1 buffer {one:7.0f} Msps   2 buffers {two:7.0f} Msps   ({two / one - 1:+.0%})")
EOF
python3 "$GS_ROOT/tools/cpu_detect_bench.py" | tee "$OUT/cpu_detect.json"
