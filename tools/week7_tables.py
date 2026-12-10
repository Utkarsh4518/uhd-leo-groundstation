#!/usr/bin/env python3
"""Summarise results/week7/bench.jsonl (chanemu benchmarks) as markdown tables."""
import json
import statistics
from collections import defaultdict
from pathlib import Path

rows = [json.loads(l) for l in open(Path.home() / "groundstation/results/week7/bench.jsonl")]
by = defaultdict(list)
for r in rows:
    by[r["tag"]].append(r["stats"])


def m(tag, *keys):
    vals = []
    for s in by[tag]:
        v = s
        for k in keys:
            v = v[k]
        vals.append(v)
    return statistics.median(vals), min(vals), max(vals)


print("| Configuration | Throughput (Msps) | x real time | % of a core per Msps | delay | Doppler | gain | noise | RFI (ns/sample) |")
print("|---|---|---|---|---|---|---|---|---|")
for tag in ("full_simd_480k", "full_sincos_480k", "full_simd_61M", "full_sincos_61M",
            "dopp_only_simd", "dopp_only_sincos"):
    if tag not in by:
        continue
    tp = m(tag, "throughput_msps")
    rt = m(tag, "realtime_factor")[0]
    cpm = m(tag, "cpu_pct_per_msps")[0]
    ns = {k: m(tag, "ns_per_sample", k)[0] for k in ("delay", "doppler", "gain", "noise", "rfi")}
    print(f"| {tag} | {tp[0]:.1f} ({tp[1]:.1f}–{tp[2]:.1f}) | {rt:,.0f} | {cpm:.2f} | "
          + " | ".join(f"{ns[k]:.2f}" for k in ("delay", "doppler", "gain", "noise", "rfi")) + " |")

print()
print("| Block (480 kSps) | Buffering latency | Block processing p50 / p99 | Throughput (Msps) |")
print("|---|---|---|---|")
for b in (256, 1024, 4096, 16384, 65536):
    tag = "full_simd_480k" if b == 4096 else f"block{b}_480k"
    if tag not in by:
        continue
    s = by[tag]
    lat = s[0]["added_latency_ms"]["buffering"]
    p50 = statistics.median(x["block_proc_us"]["p50"] for x in s)
    p99 = statistics.median(x["block_proc_us"]["p99"] for x in s)
    tp = statistics.median(x["throughput_msps"] for x in s)
    print(f"| {b} | {lat:.2f} ms | {p50:.0f} / {p99:.0f} µs | {tp:.1f} |")
