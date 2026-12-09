#!/usr/bin/env python3
"""Print the week-3 result tables (markdown) from the sweep CSVs."""
import csv
import statistics
from collections import defaultdict
from pathlib import Path

R = Path.home() / "groundstation/results/week3"


def rows(name):
    return list(csv.DictReader(open(R / name)))


def ok(r):
    return r.get("achieved_sps") not in (None, "", "0")


def mean(xs):
    return statistics.mean(xs) if xs else float("nan")


# 1. rate sweep
acc = defaultdict(lambda: defaultdict(list))
fails = defaultdict(int)
for r in rows("rate_sendpath.csv"):
    key = (r["send_path"], float(r["rate"]) / 1e6)
    if not ok(r):
        fails[key] += 1
        continue
    for k in ("achieved_sps", "rx_dropped", "rx_overruns", "rx_seq_errors", "cpu_sim_pct", "cpu_bench_pct", "sim_send_us"):
        acc[key][k].append(float(r[k]))
rates = sorted({k[1] for k in acc})
print("| Requested (Msps) | Stock: received | Stock: sim CPU | Direct: received | Direct: sim CPU | UHD CPU (stock / direct) | Losses |")
print("|---|---|---|---|---|---|---|")
for x in rates:
    q, d = acc[("queue", x)], acc[("direct", x)]
    loss = sum(sum(v[k]) for v in (q, d) for k in ("rx_dropped", "rx_overruns", "rx_seq_errors"))
    note = f" ({fails[('direct', x)]} run(s) failed to start)" if fails[("direct", x)] else ""
    print(f"| {x:g} | {mean(q['achieved_sps']) / 1e6:.2f} | {mean(q['cpu_sim_pct']):.0f}% | "
          f"{mean(d['achieved_sps']) / 1e6:.2f}{note} | {mean(d['cpu_sim_pct']):.0f}% | "
          f"{mean(q['cpu_bench_pct']):.0f}% / {mean(d['cpu_bench_pct']):.0f}% | {int(loss)} |")

# 2. stage breakdown at the top rate
print()
stages = ["packet", "fill", "serialize", "sleep", "fc_wait", "send"]
print("| Send path (30.72 Msps requested) | " + " | ".join(stages) + " | total |")
print("|---|" + "---|" * (len(stages) + 1))
for sp in ("queue", "direct"):
    rs = [r for r in rows("rate_sendpath.csv") if r["send_path"] == sp and abs(float(r["rate"]) - 30.72e6) < 1 and r.get("sim_send_us")]
    vals = [mean([float(r[f"sim_{s}_us"]) for r in rs]) for s in stages]
    print(f"| {sp} | " + " | ".join(f"{v:.1f}" for v in vals) + f" | {sum(vals):.1f} us |")

# 3. buffers
print()
b = rows("buffers.csv")
nfs = sorted({int(float(r["num_recv_frames"])) for r in b})
bss = sorted({int(float(r["recv_buff_size"])) for r in b})
print("| num_recv_frames \\ recv_buff_size | " + " | ".join(f"{s / 1e6:.2g} MB" for s in bss) + " |")
print("|---|" + "---|" * len(bss))
for nf in nfs:
    cells = []
    for s in bss:
        r = [x for x in b if int(float(x["num_recv_frames"])) == nf and int(float(x["recv_buff_size"])) == s][0]
        loss = sum(int(r[k]) for k in ("rx_dropped", "rx_overruns", "rx_seq_errors"))
        cells.append(f"{float(r['achieved_sps']) / 1e6:.2f} Msps, {loss} lost")
    print(f"| {nf} | " + " | ".join(cells) + " |")
