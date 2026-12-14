#!/usr/bin/env python3
"""How wrong is Doppler correction from an older/newer TLE? (week 8, E3)

Evaluates two TLEs of the same satellite at every sample of a week-6 pass
(results/week6/<key>.csv, computed with the TLE closest to the pass) and
reports the residual Doppler a ground station would see if it corrected with
the other TLE, the position error, and the equivalent along-track timing
error (TLE errors are mostly along-track: right path, wrong time).

  tle_age.py results/week6/ao73.csv config/tle/39444.tle config/tle/2026-12-14/39444.tle \
      --freq 145.935e6 --out results/week8/tle_ao73

Writes <out>.json (summary) and <out>_residual.csv: the week-6 profile with
doppler_hz replaced by the residual (truth - prediction), for chanemu.
"""
import argparse
import csv
import json
import math
import os
import sys
from datetime import datetime

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from leo_pass import C, STATION, geometry, load_tle  # noqa: E402
from sgp4.api import jday  # noqa: E402


def epoch_dt(sat):
    jd = sat.jdsatepoch + sat.jdsatepochF
    return (jd - 2440587.5) * 86400.0  # unix seconds


def main():
    p = argparse.ArgumentParser()
    p.add_argument("profile")
    p.add_argument("tle_truth")
    p.add_argument("tle_pred")
    p.add_argument("--freq", type=float, required=True)
    p.add_argument("--out", required=True)
    a = p.parse_args()

    rows = list(csv.DictReader(open(a.profile)))
    times = [datetime.fromisoformat(r["utc"].replace("Z", "+00:00")) for r in rows]
    _, s_true, _ = load_tle(a.tle_truth)
    _, s_pred, _ = load_tle(a.tle_pred)
    g_true = geometry(s_true, times, STATION)
    g_pred = geometry(s_pred, times, STATION)
    d_true = np.array([-a.freq * g[1] / C for g in g_true])
    d_pred = np.array([-a.freq * g[1] / C for g in g_pred])
    resid = d_true - d_pred
    rng_err = np.array([gt[0] - gp[0] for gt, gp in zip(g_true, g_pred)])

    # equivalent along-track timing error: shift the prediction in time to best match
    t = np.array([float(r["t_from_tca_s"]) for r in rows])
    best = (1e18, 0.0)
    for dt in np.arange(-30, 30.0001, 0.01):
        err = np.sqrt(np.mean((d_true - np.interp(t + dt, t, d_pred)) ** 2))
        best = min(best, (err, dt))
    pass_mid = times[len(times) // 2].timestamp()
    out = {
        "profile": a.profile, "freq_hz": a.freq,
        "truth_tle_age_at_pass_days": round((pass_mid - epoch_dt(s_true)) / 86400, 2),
        "pred_tle_age_at_pass_days": round((pass_mid - epoch_dt(s_pred)) / 86400, 2),
        "residual_doppler_hz": {"max_abs": round(float(np.max(np.abs(resid))), 1),
                                "rms": round(float(np.sqrt(np.mean(resid ** 2))), 1),
                                "at_tca": round(float(resid[np.argmin(np.abs(t))]), 1)},
        "range_error_km": {"max_abs": round(float(np.max(np.abs(rng_err))) / 1e3, 3)},
        "equivalent_timing_error_s": round(float(best[1]), 2),
        "doppler_rms_after_timing_fit_hz": round(float(best[0]), 1),
    }
    with open(a.out + "_residual.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        for r, x in zip(rows, resid):
            r = dict(r)
            r["doppler_hz"] = f"{x:.4f}"
            w.writerow(r)
    json.dump(out, open(a.out + ".json", "w"), indent=1)
    print(json.dumps(out))


if __name__ == "__main__":
    main()
