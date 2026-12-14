#!/usr/bin/env python3
"""Markdown table of the week-7 optimisation steps (results/week7/bench_opt.jsonl)."""
import json
import statistics
from collections import defaultdict
from pathlib import Path

rows = [json.loads(l) for l in open(Path.home() / "groundstation/results/week7/bench_opt.jsonl")]
by = defaultdict(list)
for r in rows:
    by[r["tag"]].append(r["stats"])
STAGES = ("delay", "doppler", "gain", "noise", "rfi")
for k, fs in (("480k", 480e3), ("61M", 61.44e6)):
    print(f"\n**fs = {fs / 1e6:g} Msps**\n")
    print("| Step | Throughput (Msps) | Real-time factor | % core per Msps | " + " | ".join(STAGES) + " (ns/sample) |")
    print("|---|---|---|---|" + "---|" * len(STAGES))
    base = None
    for tag in sorted(t for t in by if t.endswith(k)):
        s = by[tag]
        tp = statistics.median(x["throughput_msps"] for x in s)
        base = base or tp
        ns = [statistics.median(x["ns_per_sample"][st] for x in s) for st in STAGES]
        print(f"| {tag.rsplit('_', 1)[0]} | {tp:.1f} ({min(x['throughput_msps'] for x in s):.1f}-"
              f"{max(x['throughput_msps'] for x in s):.1f}), {tp / base:.1f}× | {tp * 1e6 / fs:.2f} | "
              f"{100 / tp:.2f} | " + " | ".join(f"{v:.2f}" for v in ns) + " |")
