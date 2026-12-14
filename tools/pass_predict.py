#!/usr/bin/env python3
"""Predict decode success across a pass from the link budget and measured
decoder curves, and compare with decodes through the emulated channel.

Prediction per pass point:
  P = P_snr(Eb/N0 from the link budget + margin)  x  P_off(Doppler seen by the decoder)
P_snr: measured decode rate vs Eb/N0 (E1, constant channel).
P_off: measured decode rate vs frequency offset at ample SNR (E2; several CSVs
       are merged; 0 outside the measured range). Independence is assumed.
The measured side is a week7_pass_demo.sh decode.csv run with the same
profile (raw Doppler, or TLE-corrected residual) and margin.

  pass_predict.py --decode results/week8/pass_ao73_raw/decode.csv \
      --e1 results/week8/e1_ebn0_ao73.csv --e2 results/week8/e2_offset_ao73.csv
"""
import argparse
import csv
import json
from collections import defaultdict

import numpy as np


def curve(paths):
    s = defaultdict(lambda: [0, 0])
    for path in paths:
        for r in csv.DictReader(open(path)):
            s[float(r["value"])][0] += 1
            s[float(r["value"])][1] += int(int(r["correct_frames"]) > 0)
    x = sorted(s)
    return np.array(x), np.array([s[v][1] / s[v][0] for v in x])


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--decode", required=True)
    p.add_argument("--e1", required=True)
    p.add_argument("--e2", required=True, nargs="+")
    p.add_argument("--margin-db", type=float, default=0.0)
    p.add_argument("--label", default="")
    a = p.parse_args()
    ex, ey = curve([a.e1])
    ox, oy = curve(a.e2)
    rows = list(csv.DictReader(open(a.decode)))
    pred, meas = [], []
    for r in rows:
        p_snr = float(np.interp(float(r["ebn0_db"]) + a.margin_db, ex, ey, left=0.0, right=ey[-1]))
        p_off = float(np.interp(float(r["doppler_hz"]), ox, oy, left=0.0, right=0.0))
        pred.append(p_snr * p_off)
        meas.append(1 if int(r["frames"]) > 0 else 0)
    pred, meas = np.array(pred), np.array(meas)
    out = {"run": a.label or a.decode, "points": len(rows), "margin_db": a.margin_db,
           "predicted_decodes": round(float(pred.sum()), 1), "measured_decodes": int(meas.sum()),
           "pointwise_agreement": round(float(np.mean((pred >= 0.5) == (meas == 1))), 3),
           "brier_score": round(float(np.mean((pred - meas) ** 2)), 3)}
    with open(a.decode.replace(".csv", "_predicted.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["t_s", "doppler_hz", "ebn0_db", "predicted_p", "decoded"])
        for r, pp, m in zip(rows, pred, meas):
            w.writerow([r["t_s"], r["doppler_hz"], r["ebn0_db"], round(pp, 3), m])
    print(json.dumps(out))


if __name__ == "__main__":
    main()
