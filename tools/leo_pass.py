#!/usr/bin/env python3
"""LEO pass model: from a real TLE, compute a pass over a ground station and
the per-second channel it implies: range, one-way delay, Doppler shift and
Doppler rate, elevation/azimuth, free-space path loss and a link budget.

  leo_pass.py config/tle/39444.tle --freq 145.935e6 --name AO-73 \
      --start 2026-12-10T00:00:00Z --hours 24 --out results/week6/ao73

Geometry: SGP4 (python3-sgp4) gives position/velocity in TEME; we rotate to
Earth-fixed (ECEF) with GMST (IAU-82) and take the station on the WGS-84
ellipsoid. Polar motion and the equation of the equinoxes are ignored (arc-
second level, metres of position). tools/leo_pass_check.py re-computes the
same pass with Skyfield as an independent cross-check.

Link budget: every number is an assumption in LINK (override with --link
key=value); replace them with your own link-budget model.

Outputs: <out>.csv (one row per sample), <out>.json (pass summary).
"""
import argparse
import csv
import json
import math
from datetime import datetime, timedelta, timezone

import numpy as np
from sgp4.api import Satrec, jday

C = 299_792_458.0          # m/s
OMEGA_E = 7.2921158553e-5  # rad/s, Earth rotation rate
WGS84_A = 6378137.0
WGS84_F = 1 / 298.257223563

# Hamburg, TUHH (Harburg campus)
STATION = {"name": "TUHH Hamburg", "lat_deg": 53.4615, "lon_deg": 9.9695, "alt_m": 10.0}

# Link-budget assumptions (all in dB units unless stated). Replace with your model.
LINK = {
    "sat_tx_power_dbm": 24.8,      # ~300 mW (typical cubesat telemetry transmitter)
    "sat_ant_gain_dbi": 0.0,       # monopole/dipole, roughly omnidirectional
    "gs_ant_gain_dbi": 12.0,       # small crossed Yagi
    "pointing_pol_loss_db": 3.0,   # polarisation mismatch + pointing
    "atm_loss_db": 0.5,            # gaseous absorption at VHF/UHF, low elevations worst
    "gs_system_noise_temp_k": 600, # VHF/UHF: galactic + man-made noise dominate
    "bit_rate_bps": 1200,
    "required_ebn0_db": 9.6,       # BPSK at BER 1e-5, uncoded (with FEC much lower)
}


def gmst_rad(jd_ut1):
    """Greenwich mean sidereal time, IAU-82 (Vallado eq. 3-45)."""
    t = (jd_ut1 - 2451545.0) / 36525.0
    sec = (67310.54841 + (876600.0 * 3600 + 8640184.812866) * t
           + 0.093104 * t * t - 6.2e-6 * t * t * t)
    return math.radians((sec % 86400.0) / 240.0)


def teme_to_ecef(r, v, jd_full):
    th = gmst_rad(jd_full)
    c, s = math.cos(th), math.sin(th)
    rot = np.array([[c, s, 0.0], [-s, c, 0.0], [0.0, 0.0, 1.0]])
    r_e = rot @ r
    v_e = rot @ v - np.cross([0.0, 0.0, OMEGA_E], r_e)
    return r_e, v_e


def station_ecef(lat_deg, lon_deg, alt_m):
    lat, lon = math.radians(lat_deg), math.radians(lon_deg)
    e2 = WGS84_F * (2 - WGS84_F)
    n = WGS84_A / math.sqrt(1 - e2 * math.sin(lat) ** 2)
    return np.array([(n + alt_m) * math.cos(lat) * math.cos(lon),
                     (n + alt_m) * math.cos(lat) * math.sin(lon),
                     (n * (1 - e2) + alt_m) * math.sin(lat)])


def enu_matrix(lat_deg, lon_deg):
    lat, lon = math.radians(lat_deg), math.radians(lon_deg)
    return np.array([[-math.sin(lon), math.cos(lon), 0.0],
                     [-math.sin(lat) * math.cos(lon), -math.sin(lat) * math.sin(lon), math.cos(lat)],
                     [math.cos(lat) * math.cos(lon), math.cos(lat) * math.sin(lon), math.sin(lat)]])


def load_tle(path):
    lines = [ln.strip() for ln in open(path) if ln.strip() and not ln.startswith("#")]
    l1 = next(ln for ln in lines if ln.startswith("1 "))
    l2 = next(ln for ln in lines if ln.startswith("2 "))
    name = lines[0] if not lines[0].startswith("1 ") else "satellite"
    return name, Satrec.twoline2rv(l1, l2), (l1, l2)


def geometry(sat, times, st):
    """Range [m], range rate [m/s], elevation/azimuth [deg] at each datetime."""
    rs = station_ecef(st["lat_deg"], st["lon_deg"], st["alt_m"])
    enu = enu_matrix(st["lat_deg"], st["lon_deg"])
    out = []
    for t in times:
        jd, fr = jday(t.year, t.month, t.day, t.hour, t.minute, t.second + t.microsecond * 1e-6)
        err, r, v = sat.sgp4(jd, fr)
        if err:
            raise RuntimeError(f"sgp4 error {err} at {t}")
        r_e, v_e = teme_to_ecef(np.array(r) * 1e3, np.array(v) * 1e3, jd + fr)
        rho = r_e - rs
        rng = float(np.linalg.norm(rho))
        rr = float(rho @ v_e / rng)
        e, n, u = enu @ rho
        el = math.degrees(math.asin(u / rng))
        az = math.degrees(math.atan2(e, n)) % 360
        out.append((rng, rr, el, az))
    return out


def find_passes(sat, start, hours, st, step_s=20):
    times = [start + timedelta(seconds=k) for k in range(0, int(hours * 3600), step_s)]
    els = [g[2] for g in geometry(sat, times, st)]
    passes, i = [], 0
    while i < len(els):
        if els[i] > 0:
            j = i
            while j < len(els) and els[j] > 0:
                j += 1
            k = max(range(i, j), key=lambda x: els[x])
            passes.append({"aos": times[max(i - 1, 0)], "los": times[min(j, len(times) - 1)],
                           "max_el_coarse": els[k]})
            i = j
        else:
            i += 1
    return passes


def link_budget(rng_m, el_deg, freq, lk):
    fspl = 20 * math.log10(4 * math.pi * rng_m * freq / C)
    eirp_dbw = lk["sat_tx_power_dbm"] - 30 + lk["sat_ant_gain_dbi"]
    g_over_t = lk["gs_ant_gain_dbi"] - 10 * math.log10(lk["gs_system_noise_temp_k"])
    # simple low-elevation penalty for atmosphere: scale by cosecant, capped
    atm = lk["atm_loss_db"] / max(math.sin(math.radians(max(el_deg, 1.0))), 0.1) * 0.1 + lk["atm_loss_db"] * 0.9
    cn0 = eirp_dbw - fspl - lk["pointing_pol_loss_db"] - atm + g_over_t + 228.6  # dB-Hz
    ebn0 = cn0 - 10 * math.log10(lk["bit_rate_bps"])
    return fspl, cn0, ebn0, ebn0 - lk["required_ebn0_db"]


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("tle")
    p.add_argument("--freq", type=float, required=True, help="downlink carrier, Hz")
    p.add_argument("--name", default=None)
    p.add_argument("--start", default=None, help="ISO UTC, default now")
    p.add_argument("--hours", type=float, default=24)
    p.add_argument("--pick", default="highest", help="highest | first | N (index)")
    p.add_argument("--step", type=float, default=1.0, help="sample step in s")
    p.add_argument("--link", nargs="*", default=[], help="override LINK entries: key=value")
    p.add_argument("--out", required=True)
    a = p.parse_args()

    lk = dict(LINK)
    for kv in a.link:
        k, v = kv.split("=", 1)
        lk[k] = float(v)
    tle_name, sat, tle_lines = load_tle(a.tle)
    name = a.name or tle_name
    start = (datetime.fromisoformat(a.start.replace("Z", "+00:00")) if a.start
             else datetime.now(timezone.utc).replace(microsecond=0))

    passes = find_passes(sat, start, a.hours, STATION)
    if not passes:
        raise SystemExit("no pass in the window")
    if a.pick == "highest":
        ps = max(passes, key=lambda x: x["max_el_coarse"])
    elif a.pick == "first":
        ps = passes[0]
    else:
        ps = passes[int(a.pick)]

    n = int((ps["los"] - ps["aos"]).total_seconds() / a.step) + 1
    times = [ps["aos"] + timedelta(seconds=k * a.step) for k in range(n)]
    geo = geometry(sat, times, STATION)
    keep = [i for i, g in enumerate(geo) if g[2] >= 0]
    times, geo = [times[i] for i in keep], [geo[i] for i in keep]
    tca_i = min(range(len(geo)), key=lambda i: geo[i][0])
    tca = times[tca_i]

    rows = []
    for t, (rng, rr, el, az) in zip(times, geo):
        fspl, cn0, ebn0, margin = link_budget(rng, el, a.freq, lk)
        rows.append({"utc": t.strftime("%Y-%m-%dT%H:%M:%S.%fZ")[:-4] + "Z",
                     "t_from_tca_s": round((t - tca).total_seconds(), 3),
                     "range_km": rng / 1e3, "range_rate_m_s": rr, "elevation_deg": el, "azimuth_deg": az,
                     "delay_ms": rng / C * 1e3, "doppler_hz": -a.freq * rr / C,
                     "fspl_db": fspl, "cn0_dbhz": cn0, "ebn0_db": ebn0, "margin_db": margin})
    # Doppler rate by central differences
    dop = [r["doppler_hz"] for r in rows]
    for i, r in enumerate(rows):
        j0, j1 = max(i - 1, 0), min(i + 1, len(rows) - 1)
        r["doppler_rate_hz_s"] = (dop[j1] - dop[j0]) / ((j1 - j0) * a.step) if j1 > j0 else 0.0

    with open(a.out + ".csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        for r in rows:
            w.writerow({k: (round(v, 6) if isinstance(v, float) else v) for k, v in r.items()})

    def ext(key, fn):
        return round(fn(r[key] for r in rows), 3)

    summary = {
        "satellite": name, "tle": list(tle_lines), "station": STATION, "freq_hz": a.freq,
        "passes_in_window": len(passes),
        "aos_utc": rows[0]["utc"], "tca_utc": rows[tca_i]["utc"], "los_utc": rows[-1]["utc"],
        "duration_s": round((times[-1] - times[0]).total_seconds(), 1),
        "max_elevation_deg": ext("elevation_deg", max),
        "range_km": [ext("range_km", min), ext("range_km", max)],
        "delay_ms": [ext("delay_ms", min), ext("delay_ms", max)],
        "doppler_hz": [ext("doppler_hz", min), ext("doppler_hz", max)],
        "max_abs_doppler_rate_hz_s": round(max(abs(r["doppler_rate_hz_s"]) for r in rows), 3),
        "fspl_db": [ext("fspl_db", min), ext("fspl_db", max)],
        "ebn0_db": [ext("ebn0_db", min), ext("ebn0_db", max)],
        "time_with_positive_margin_s": round(sum(a.step for r in rows if r["margin_db"] > 0), 1),
        "link_assumptions": lk,
    }
    json.dump(summary, open(a.out + ".json", "w"), indent=1, default=str)
    s = {k: v for k, v in summary.items() if k not in ("tle", "station", "link_assumptions")}
    print(json.dumps(s, default=str))


if __name__ == "__main__":
    main()
