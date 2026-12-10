#!/usr/bin/env python3
"""Independent cross-check of tools/leo_pass.py with Skyfield.

Skyfield does its own TEME -> ITRS conversion (with proper time scales,
equation of the equinoxes and its own WGS-84 station), so agreement with our
GMST-only rotation checks the geometry, the Doppler sign and the units.

  leo_pass_check.py results/week6/ao73        (reads ao73.csv + ao73.json)
"""
import csv
import json
import sys
from datetime import datetime

import numpy as np
from skyfield.api import EarthSatellite, load, wgs84

C = 299_792_458.0


def main():
    base = sys.argv[1]
    meta = json.load(open(base + ".json"))
    rows = list(csv.DictReader(open(base + ".csv")))
    ts = load.timescale(builtin=True)
    sat = EarthSatellite(meta["tle"][0], meta["tle"][1], meta["satellite"], ts)
    st = meta["station"]
    gs = wgs84.latlon(st["lat_deg"], st["lon_deg"], elevation_m=st["alt_m"])
    diff = sat - gs

    utc = [datetime.fromisoformat(r["utc"].replace("Z", "+00:00")) for r in rows]
    t = ts.from_datetimes(utc)
    topo = diff.at(t)
    alt, az, dist = topo.altaz()
    # range rate: Skyfield's own topocentric velocity projected on the line of sight
    pos = topo.position.m
    vel = topo.velocity.m_per_s
    rr = np.sum(pos * vel, axis=0) / np.linalg.norm(pos, axis=0)

    ours_rng = np.array([float(r["range_km"]) for r in rows]) * 1e3
    ours_el = np.array([float(r["elevation_deg"]) for r in rows])
    ours_dop = np.array([float(r["doppler_hz"]) for r in rows])
    sky_dop = -meta["freq_hz"] * rr / C

    res = {
        "satellite": meta["satellite"], "samples": len(rows),
        "max_abs_range_diff_m": round(float(np.max(np.abs(dist.m - ours_rng))), 2),
        "max_abs_elevation_diff_deg": round(float(np.max(np.abs(alt.degrees - ours_el))), 5),
        "max_abs_doppler_diff_hz": round(float(np.max(np.abs(sky_dop - ours_dop))), 3),
        "doppler_span_hz": [round(float(ours_dop.min()), 1), round(float(ours_dop.max()), 1)],
    }
    # internal check: Doppler must equal -f/c * d(range)/dt from our own range samples
    tt = np.array([float(r["t_from_tca_s"]) for r in rows])
    dr = np.gradient(ours_rng, tt)
    res["max_abs_doppler_vs_drange_dt_hz"] = round(float(np.max(np.abs(-meta["freq_hz"] * dr / C - ours_dop)[2:-2])), 3)
    print(json.dumps(res))


if __name__ == "__main__":
    main()
