#!/usr/bin/env python3
"""Build viz/leo_pass_sim.html: an interactive replay of the two satellite passes.

Everything shown is produced by the project's own tools:
  * waterfalls: each recording, repeated with a gap, through emu/chanemu with the
    pass profile (raw or TLE-corrected Doppler), then averaged FFTs;
  * geometry: results/week6 (pass model); decodes: results/week8/pass_*;
  * interference spectra: chanemu with a CW tone; success rates: results/week8/e4_*;
  * packet contents: gr_satellites' own parsing of the original recording.

  python3 tools/build_sim.py      (run scripts/week6/8 first)
"""
import base64
import csv
import json
import math
import os
import re
import subprocess
import tempfile

import numpy as np

GS = os.path.expanduser("~/groundstation")
EMU = f"{GS}/prefix/bin/chanemu"
FS = 480_000
NFFT = 4096
SPAN = 18_000  # +- Hz shown
ROWS = 400
GAP_S = 2.0

freqs = np.fft.fftshift(np.fft.fftfreq(NFFT, 1 / FS))
KEEP = np.where(np.abs(freqs) <= SPAN)[0]
WIN = np.hanning(NFFT).astype(np.float32)

SATS = {
    "ao73": dict(name="AO-73 (FUNcube-1)", short="AO-73", key="ao73", prof="ao73", mhz=145.935,
                 mod="BPSK 1200 bit/s with error correction", rb=1200, margin=0.0, need=5.6,
                 window=[-2250, 1250], e4="ao73", e1="ao73", ebn0_ref=13.6, tone=300, sat="AO-73",
                 decode={"raw": "pass_ao73_raw", "fixed": "pass_ao73_tle"}),
    "gomx1": dict(name="GOMX-1", short="GOMX-1", key="gomx_1", prof="gomx1", mhz=437.250,
                  mod="AFSK 4800 bit/s over FM", rb=4800, margin=6.0, need=26.4,
                  window=[-7000, 7000], e4="gomx1", e1="gomx1", ebn0_ref=32.4, tone=3000, sat="GOMX-1",
                  decode={"raw": "pass_gomx_1_raw_m6", "fixed": "pass_gomx_1_tle_m6"}),
}


def rows_of(path):
    return list(csv.DictReader(open(path)))


def psd(x):
    """mean power spectrum (kept bins) of complex samples"""
    n = len(x) // NFFT
    seg = x[: n * NFFT].reshape(n, NFFT) * WIN
    X = np.fft.fft(seg, axis=1)
    p = (X.real ** 2 + X.imag ** 2).mean(axis=0)
    return np.fft.fftshift(p)[KEEP]


def waterfall(s, mode):
    prof = f"{GS}/results/week6/{s['prof']}.csv" if mode == "raw" else f"{GS}/results/week8/tle_{s['prof']}_residual.csv"
    pr = rows_of(prof)
    t0, t1 = float(pr[0]["t_from_tca_s"]), float(pr[-1]["t_from_tca_s"])
    tca = min(pr, key=lambda r: float(r["range_km"]))
    snr = float(tca["ebn0_db"]) + s["margin"] + 10 * math.log10(s["rb"] / FS)
    clip = np.fromfile(f"{GS}/data/iq/{s['key']}.cf32", np.complex64)
    looped = np.concatenate([clip, np.zeros(int(GAP_S * FS), np.complex64)])
    # chanemu sets noise from the mean input power, which the gap lowers: compensate
    snr += 10 * math.log10(len(clip) / len(looped))
    per_row = int((t1 - t0) / ROWS * FS) // NFFT * NFFT
    loops = math.ceil(ROWS * per_row / len(looped)) + 1
    with tempfile.TemporaryDirectory() as d:
        looped.tofile(f"{d}/in.cf32")
        p = subprocess.Popen([EMU, "--in", f"{d}/in.cf32", "--out", "-", "--fs", str(FS), "--loop", str(loops),
                              "--profile", prof, "--t0", str(t0), "--snr-ref-db", f"{snr:.3f}"],
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        out = []
        for _ in range(ROWS):
            buf = p.stdout.read(per_row * 8)
            if len(buf) < per_row * 8:
                break
            out.append(psd(np.frombuffer(buf, np.complex64)))
        p.kill()
        p.wait()
    img = 10 * np.log10(np.array(out) / np.median(out))
    img8 = np.clip((img + 3) / 30 * 255, 0, 255).astype(np.uint8)
    print(f"  waterfall {s['short']} {mode}: {img8.shape[0]} rows x {img8.shape[1]} bins")
    return {"w": int(img8.shape[1]), "h": int(img8.shape[0]), "t0": t0, "dt": per_row / FS,
            "data": base64.b64encode(img8.tobytes()).decode()}


def geometry(s):
    out = {}
    for mode, path in (("raw", f"{GS}/results/week6/{s['prof']}.csv"),
                       ("fixed", f"{GS}/results/week8/tle_{s['prof']}_residual.csv")):
        pr = rows_of(path)[::2]
        out[mode] = [round(float(r["doppler_hz"]), 1) for r in pr]
    pr = rows_of(f"{GS}/results/week6/{s['prof']}.csv")[::2]
    col = lambda k, nd: [round(float(r[k]), nd) for r in pr]
    out.update(t=col("t_from_tca_s", 1), el=col("elevation_deg", 2), az=col("azimuth_deg", 2),
               range=col("range_km", 1), delay=col("delay_ms", 3),
               ebn0=[round(float(r["ebn0_db"]) + s["margin"], 2) for r in pr],
               utc=[r["utc"][11:19] for r in pr])
    return out


def decodes(s):
    out = {}
    for mode, folder in s["decode"].items():
        d = f"{GS}/results/week8/{folder}"
        pred = {r["t_s"]: float(r["predicted_p"]) for r in rows_of(f"{d}/decode_predicted.csv")}
        out[mode] = [{"t": float(r["t_s"]), "ok": int(int(r["frames"]) > 0), "p": round(pred[r["t_s"]], 3)}
                     for r in rows_of(f"{d}/decode.csv")]
    return out


def telemetry(s):
    """A few fields of the packet, as gr_satellites parses them, plus the raw bytes."""
    base = ["gr_satellites", s["sat"], "--rawfile", f"{GS}/data/iq/{s['key']}.cf32", "--iq", "--samp_rate", str(FS)]
    txt = subprocess.run(base, capture_output=True, text=True, timeout=300).stdout

    def get(name):
        m = re.search(rf"^\s*{re.escape(name)} = (.+)$", txt, re.M)
        return m.group(1).strip() if m else None

    def lst(name):
        m = re.search(rf"^\s*{re.escape(name)} = ListContainer:\s*\n((?:\s+-?[\d.]+\s*\n)+)", txt, re.M)
        return [float(v) for v in m.group(1).split()] if m else []

    fields = []
    if s["short"] == "AO-73":
        if get("batteryvoltage"):
            fields.append(["Battery", f"{int(get('batteryvoltage')) / 1000:.2f} V"])
        fields.append(["Battery temperature", f"{get('batterytemp')} °C"])
        fields.append(["System current", f"{get('systemcurrent')} mA"])
        fields.append(["Reboots", get("rebootcount")])
        for axis in ("X+", "X-", "Y+", "Y-"):
            v = get("paneltemp" + axis)
            if v:
                fields.append([f"Panel {axis} temperature", f"{float(v):.1f} °C"])
    else:
        fields.append(["Beacon time (recorded)", get("beacon_time")])
        fields.append(["Battery", f"{get('last_batt_volt')} V"])
        fields.append(["Computer reboots", get("boot_count")])
        fields.append(["Last uplink signal", f"{get('last_rssi')} dBm"])
        t = lst("panel_temp")
        if t:
            fields.append(["Panel temperatures", " / ".join(f"{v:.0f}" for v in t) + " °C"])
    hexes = []
    for line in open(f"{GS}/logs/week2/{s['key']}_wav.txt"):
        m = re.match(r"^[0-9a-f]{4}: ((?:[0-9a-f]{2} ?)+)", line)
        if m:
            hexes += m.group(1).split()
        elif hexes and line.startswith("***"):
            break
    return {"fields": fields, "hex": hexes[:64], "bytes": len(hexes)}


def rate_table(path):
    agg = {}
    for r in rows_of(path):
        a = agg.setdefault(float(r["value"]), [0, 0])
        a[0] += 1
        a[1] += int(int(r["correct_frames"]) > 0)
    return {v: a[1] / a[0] for v, a in sorted(agg.items())}


def interference(s):
    measured = rate_table(f"{GS}/results/week8/e4_rfi_inband_{s['e4']}.csv")
    curve = rate_table(f"{GS}/results/week8/e1_ebn0_{s['e1']}.csv")
    ex, ey = np.array(list(curve)), np.array(list(curve.values()))
    off = 10 * math.log10(s["rb"] / FS)
    levels, spectra, pred = [], [], []
    floor = None
    for inr in measured:
        with tempfile.TemporaryDirectory() as d:
            subprocess.run([EMU, "--in", f"{GS}/data/iq/{s['key']}.cf32", "--out", f"{d}/o.cf32", "--fs", str(FS),
                            "--snr-ref-db", f"{s['ebn0_ref'] + off:.3f}", "--rfi", f"cw:{s['tone']}:{inr + off:.3f}",
                            "--no-doppler", "--no-delay"], check=True, capture_output=True)
            p = psd(np.fromfile(f"{d}/o.cf32", np.complex64))
        floor = floor or float(np.median(p))
        levels.append(inr)
        spectra.append([round(float(v), 1) for v in 10 * np.log10(p / floor)])
        pred.append(round(float(np.interp(s["ebn0_ref"] - 10 * math.log10(1 + 10 ** (inr / 10)), ex, ey)), 3))
    print(f"  interference {s['short']}: {len(levels)} levels")
    return {"inr": levels, "spectra": spectra, "measured": [measured[v] for v in levels], "predicted": pred,
            "tone": s["tone"]}


def main():
    data = {"span": SPAN, "sats": {}}
    for sid, s in SATS.items():
        g = geometry(s)
        data["sats"][sid] = {
            "name": s["name"], "short": s["short"], "mhz": s["mhz"], "mod": s["mod"], "margin": s["margin"],
            "need": s["need"], "window": s["window"], "geo": g, "decodes": decodes(s), "packet": telemetry(s),
            "water": {m: waterfall(s, m) for m in ("raw", "fixed")}, "rfi": interference(s),
        }
    tpl = open(f"{GS}/viz/template.html", encoding="utf-8").read()
    page = tpl.replace("/*DATA*/null", json.dumps(data, separators=(",", ":")))
    open(f"{GS}/viz/leo_pass_sim.html", "w", encoding="utf-8").write(page)
    print(f"wrote viz/leo_pass_sim.html ({len(page) / 1e6:.2f} MB)")


if __name__ == "__main__":
    main()
