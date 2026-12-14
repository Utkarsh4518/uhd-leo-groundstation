#!/usr/bin/env python3
"""Summarise decode_sweep.py CSVs: success rate per value, and the value where
success first reaches 50% / 90% (linear interpolation between points).

  sweep_summary.py results/week8/e1_ebn0_ao73.csv [more.csv ...]
"""
import csv
import sys
from collections import defaultdict


def summary(path):
    s = defaultdict(lambda: [0, 0])
    for r in csv.DictReader(open(path)):
        v = float(r["value"])
        s[v][0] += 1
        s[v][1] += int(int(r["correct_frames"]) > 0)
    vals = sorted(s)
    rate = [s[v][1] / s[v][0] for v in vals]
    return vals, rate, s


def crossing(vals, rate, level, rising=True):
    """first value where the rate crosses `level` (rising), interpolated"""
    for i in range(1, len(vals)):
        a, b = rate[i - 1], rate[i]
        if (a < level <= b) if rising else (a >= level > b):
            return vals[i - 1] + (level - a) / (b - a) * (vals[i] - vals[i - 1])
    return None


for path in sys.argv[1:]:
    vals, rate, s = summary(path)
    print(f"== {path}")
    print("   " + "  ".join(f"{v:g}:{s[v][1]}/{s[v][0]}" for v in vals))
    if "offset" in path:
        # tolerance: widest contiguous band around 0 with >= 50% / 90% success
        for lvl in (0.5, 0.9):
            ok = [v for v, r in zip(vals, rate) if r >= lvl]
            lo = max((v for v in vals if v < 0 and rate[vals.index(v)] < lvl), default=None)
            hi = min((v for v in vals if v > 0 and rate[vals.index(v)] < lvl), default=None)
            band = [v for v in ok if (lo is None or v > lo) and (hi is None or v < hi)]
            if band:
                print(f"   >= {int(lvl * 100)}% success for offsets {min(band):g} .. {max(band):g} Hz")
    else:
        for lvl in (0.5, 0.9):
            x = crossing(vals, rate, lvl)
            print(f"   {int(lvl * 100)}% success at {x:.1f}" if x is not None else f"   {int(lvl * 100)}%: not crossed")
