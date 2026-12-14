#!/usr/bin/env python3
"""Markdown tables for results/week10/bench.jsonl (median of 3 runs)."""
import json
import statistics
from collections import defaultdict
from pathlib import Path

rows = [json.loads(l) for l in open(Path.home() / "groundstation/results/week10/bench.jsonl")]
by = defaultdict(list)
for r in rows:
    s = r["stats"]
    by[(s["nco"], s["mem"], s["chunk"])].append(s)


def med(k, key):
    return statistics.median(x[key] for x in by[k])


def chunk_med(k, key):
    return statistics.median(x["per_chunk_ms"][key] for x in by[k])


chunks = sorted({k[2] for k in by if k[0] == "int"})
mems = ("pageable", "pinned", "mapped")
print("End-to-end throughput, Msps (min-max)\n")
print("| Chunk (samples) | " + " | ".join(mems) + " |")
print("|---|" + "---|" * 3)
for c in chunks:
    cells = []
    for m in mems:
        k = ("int", m, c)
        v = [x["end_to_end_msps"] for x in by[k]]
        cells.append(f"{statistics.median(v):,.0f} ({min(v):,.0f}-{max(v):,.0f})")
    print(f"| {c:,} | " + " | ".join(cells) + " |")

print("\nCPU time of the host thread, ns per sample\n")
print("| Chunk | " + " | ".join(mems) + " |")
print("|---|" + "---|" * 3)
for c in chunks:
    print(f"| {c:,} | " + " | ".join(f"{med(('int', m, c), 'cpu_ns_per_sample'):.3f}" for m in mems) + " |")

print("\nStage times for one chunk on its own, ms\n")
print("| Chunk | mode | H2D | mix | FFT+detect | D2H | H2D GB/s | D2H GB/s |")
print("|---|---|---|---|---|---|---|---|")
for c in chunks:
    for m in mems:
        k = ("int", m, c)
        print(f"| {c:,} | {m} | {chunk_med(k, 'h2d'):.3f} | {chunk_med(k, 'mix'):.3f} | "
              f"{chunk_med(k, 'fft_detect'):.3f} | {chunk_med(k, 'd2h'):.3f} | "
              f"{med(k, 'h2d_gbps'):.1f} | {med(k, 'd2h_gbps'):.1f} |")

print("\nFP64 vs integer NCO (pinned, 1,048,576 samples)\n")
for nco in ("int", "fp64"):
    k = (nco, "pinned", 1048576)
    print(f"  {nco}: mix {chunk_med(k, 'mix'):.3f} ms/chunk, end-to-end {med(k, 'end_to_end_msps'):,.0f} Msps")
