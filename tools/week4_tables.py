#!/usr/bin/env python3
"""Print the week-4 result tables (markdown) from the sweep CSVs."""
import csv
import statistics
from collections import defaultdict
from pathlib import Path

R = Path.home() / "groundstation/results/week4"
SPP = 371  # samples per packet (1484 B SC16 payload)


def rows(name):
    return [r for r in csv.DictReader(open(R / name)) if r.get("achieved_sps") not in (None, "", "0")]


def m(xs):
    return statistics.mean(xs)


def lo_hi(xs):
    return f"{min(xs):.0f}-{max(xs):.0f}"


def losses(r):
    return sum(int(r[k]) for k in ("rx_dropped", "rx_overruns", "rx_seq_errors"))


# 1. rate sweep, batch 1 vs 8
acc = defaultdict(lambda: defaultdict(list))
for r in rows("rate_cpp.csv"):
    k = (int(r["gen_batch"]), float(r["rate"]) / 1e6)
    acc[k]["rx"].append(float(r["achieved_sps"]) / 1e6)
    acc[k]["uhd"].append(float(r["cpu_bench_pct"]))
    acc[k]["sim"].append(float(r["cpu_sim_pct"]))
    acc[k]["loss"].append(losses(r))
    acc[k]["gen_send"].append(float(r.get("gen_send_us") or "nan"))
rates = sorted({k[1] for k in acc})
print("| Requested (Msps) | Received (Msps) | UHD CPU, batch 1 | UHD CPU, batch 8 | Sim+generator CPU, batch 1 | batch 8 | Losses |")
print("|---|---|---|---|---|---|---|")
for x in rates:
    a, b = acc[(1, x)], acc[(8, x)]
    print(f"| {x:g} | {m(a['rx'] + b['rx']):.2f} | {m(a['uhd']):.0f}% ({lo_hi(a['uhd'])}) | "
          f"{m(b['uhd']):.0f}% ({lo_hi(b['uhd'])}) | {m(a['sim']):.0f}% | {m(b['sim']):.0f}% | "
          f"{sum(a['loss']) + sum(b['loss'])} |")

print()
print("UHD (benchmark_rate) CPU time per packet at 61.44 Msps (= %core / packets per s):")
pps = 61.44e6 / SPP
for bt in (1, 8):
    u = m(acc[(bt, 61.44)]["uhd"]) / 100
    print(f"  batch {bt}: {u * 1e6 / pps:.2f} us/packet ({pps / 1e3:.0f} k packets/s)")

# 2. host format
print()
print("| Host format | 30.72 Msps: UHD CPU | 61.44 Msps: UHD CPU | Losses |")
print("|---|---|---|---|")
for fmt in ("fc32", "sc16"):
    rs = rows(f"format_{fmt}.csv")
    c30 = [float(r["cpu_bench_pct"]) for r in rs if abs(float(r["rate"]) - 30.72e6) < 1]
    c61 = [float(r["cpu_bench_pct"]) for r in rs if abs(float(r["rate"]) - 61.44e6) < 1]
    print(f"| {fmt} | {m(c30):.1f}% | {m(c61):.1f}% | {sum(losses(r) for r in rs)} |")

# 3. buffers
print()
b = rows("buffers.csv")
print(f"buffers: {len(b)} runs at 61.44 Msps, received {min(float(r['achieved_sps']) for r in b) / 1e6:.2f}-"
      f"{max(float(r['achieved_sps']) for r in b) / 1e6:.2f} Msps, losses {sum(losses(r) for r in b)}")

# 4. generator per-packet stages
print()
print("| Batch | Generator µs/pkt at 61.44 Msps: build | send | fc_wait | sleep (slack) |")
print("|---|---|---|---|---|")
for bt in (1, 8):
    rs = [r for r in rows("rate_cpp.csv") if int(r["gen_batch"]) == bt and abs(float(r["rate"]) - 61.44e6) < 1]
    print(f"| {bt} | " + " | ".join(f"{m([float(r[f'gen_{k}_us']) for r in rs]):.2f}"
                                  for k in ("build", "send", "fc_wait", "sleep")) + " |")
