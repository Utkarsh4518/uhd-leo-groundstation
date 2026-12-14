#!/usr/bin/env python3
"""Week 8 charts (decode success curves, RFI vs prediction, pass prediction vs
measurement), same style as plot_svg.py / plot_pass.py. Run from the repo root:

  python3 tools/plot_week8.py        -> results/week8/plots/*.svg
"""
import csv
import math
import os
import sys
from collections import defaultdict
from xml.sax.saxutils import escape

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from plot_pass import ticks  # noqa: E402
from plot_svg import H, MB, ML, MR, MT, W, fmt, legend_row, svg_open  # noqa: E402

R = "results/week8"


def rate(*paths):
    s = defaultdict(lambda: [0, 0])
    for p in paths:
        for r in csv.DictReader(open(p)):
            s[float(r["value"])][0] += 1
            s[float(r["value"])][1] += int(int(r["correct_frames"]) > 0)
    x = sorted(s)
    return [(v, 100 * s[v][1] / s[v][0]) for v in x]


def chart(path, title, sub, xlabel, ylabel, series, unit="", y_range=None, x_range=None, notes=()):
    """series: [(label, slot, points, style)] style: 'line', 'dash', 'dots'"""
    xs = [x for _, _, p, _ in series for x, _ in p]
    ys = [y for _, _, p, _ in series for _, y in p]
    xt = ticks(*(x_range or (min(xs), max(xs))))
    yt = ticks(*(y_range or (min(ys), max(ys))))
    sx = lambda v: ML + (W - ML - MR) * (v - xt[0]) / (xt[-1] - xt[0])
    sy = lambda v: H - MB - (H - MT - MB) * (v - yt[0]) / (yt[-1] - yt[0])
    out = svg_open(title, sub)
    for t in yt:
        out.append(f'<line class="grid" x1="{ML}" x2="{W - MR}" y1="{sy(t):.1f}" y2="{sy(t):.1f}"/>')
        out.append(f'<text class="tick" x="{ML - 8}" y="{sy(t) + 4:.1f}" text-anchor="end">{fmt(t)}</text>')
    out.append(f'<line class="axis" x1="{ML}" x2="{W - MR}" y1="{sy(yt[0]):.1f}" y2="{sy(yt[0]):.1f}"/>')
    for t in xt:
        out.append(f'<text class="tick" x="{sx(t):.1f}" y="{H - MB + 22}" text-anchor="middle">{fmt(t)}</text>')
    out.append(f'<text x="{(ML + W - MR) / 2}" y="{H - 12}" text-anchor="middle">{escape(xlabel)}</text>')
    out.append(f'<text x="16" y="{(MT + H - MB) / 2}" text-anchor="middle" '
               f'transform="rotate(-90 16 {(MT + H - MB) / 2})">{escape(ylabel)}</text>')
    for i, note in enumerate(notes):
        out.append(f'<text x="{W - MR + 8}" y="{MT + 14 + 16 * i}">{escape(note)}</text>')
    for label, slot, pts, style in series:
        if style in ("line", "dash"):
            d = " ".join(f"{'M' if i == 0 else 'L'}{sx(x):.1f},{sy(y):.1f}" for i, (x, y) in enumerate(pts))
            dash = ' stroke-dasharray="6 4"' if style == "dash" else ""
            out.append(f'<path d="{d}" fill="none" stroke="var(--s{slot})" stroke-width="2"{dash} stroke-linejoin="round"/>')
        for x, y in pts:
            r = 4 if style != "dash" else 0
            out.append(f'<g><title>{escape(f"{label}: {x:g}{unit}, {y:.0f}%")}</title>'
                       f'<circle cx="{sx(x):.1f}" cy="{sy(y):.1f}" r="8" fill="transparent"/>'
                       + (f'<circle cx="{sx(x):.1f}" cy="{sy(y):.1f}" r="{r}" fill="var(--s{slot})" '
                          f'stroke="var(--surface)" stroke-width="2"/>' if r else "") + "</g>")
    out += legend_row([(label, slot) for label, slot, _, _ in series])
    out.append("</svg>")
    open(path, "w").write("\n".join(out))


def predicted_rfi(e1_path, ebn0_ref, inrs):
    pts = rate(e1_path)
    ex, ey = np.array([p[0] for p in pts]), np.array([p[1] for p in pts])
    return [(i, float(np.interp(ebn0_ref - 10 * math.log10(1 + 10 ** (i / 10)), ex, ey))) for i in inrs]


def main():
    os.makedirs(f"{R}/plots", exist_ok=True)
    chart(f"{R}/plots/e1_ebn0.svg", "Coded BPSK needs ~21 dB less than AFSK over FM",
          "Correct-frame rate vs Eb/N0, constant channel, 8 noisy trials per point (emulator + gr_satellites)",
          "Eb/N0 (dB)", "Frames decoded correctly (%)",
          [("AO-73, DBPSK 1200 + FEC", 1, rate(f"{R}/e1_ebn0_ao73.csv"), "line"),
           ("GOMX-1, AFSK 4800 over FM", 2, rate(f"{R}/e1_ebn0_gomx1.csv"), "line")],
          unit=" dB", y_range=(0, 100))
    ao = [(v / 1e3, y) for v, y in rate(f"{R}/e2_offset_ao73.csv")]
    go = [(v / 1e3, y) for v, y in rate(f"{R}/e2_offset_gomx1.csv", f"{R}/e2_offset_gomx1_fine.csv")]
    chart(f"{R}/plots/e2_offset.svg", "Doppler tolerance: a lopsided BPSK window, a wide FM one",
          "Correct-frame rate vs constant frequency offset at ample SNR, 6-18 trials per point",
          "Frequency offset (kHz)", "Frames decoded correctly (%)",
          [("AO-73 (window -2.3 ... +1.4 kHz)", 1, ao, "line"),
           ("GOMX-1 (to +-7 kHz, dips near +-4.5 kHz)", 2, go, "line")],
          unit=" kHz", y_range=(0, 100))
    inr = [x for x, _ in rate(f"{R}/e4_rfi_inband_ao73.csv")]
    chart(f"{R}/plots/e4_rfi.svg", "In-band tone: BPSK fails as predicted, FM resists ~10 dB longer",
          "In-band INR: tone vs noise in a bandwidth of the bit rate. Dashed: 'interference counts as noise'",
          "In-band INR (dB)", "Frames decoded correctly (%)",
          [("AO-73 measured", 1, rate(f"{R}/e4_rfi_inband_ao73.csv"), "line"),
           ("AO-73 predicted", 1, predicted_rfi(f"{R}/e1_ebn0_ao73.csv", 13.6, inr), "dash"),
           ("GOMX-1 measured", 2, rate(f"{R}/e4_rfi_inband_gomx1.csv"), "line"),
           ("GOMX-1 predicted", 2, predicted_rfi(f"{R}/e1_ebn0_gomx1.csv", 32.4, inr), "dash")],
          unit=" dB", y_range=(0, 100), notes=("out-of-band tone:", "no effect to +20 dB"))
    for key, title, runs in (
        ("ao73", "AO-73 pass: the prediction matches every point",
         [("raw", "raw", 1), ("tle", "TLE", 2)]),
        ("gomx_1", "GOMX-1 pass (+6 dB margin): SNR-limited edges, predicted within 2-3 decodes",
         [("raw_m6", "raw", 1), ("tle_m6", "TLE", 2)])):
        series = []
        for tag, lab, slot in runs:
            rows = list(csv.DictReader(open(f"{R}/pass_{key}_{tag}/decode_predicted.csv")))
            series.append((f"{lab}, predicted", slot, [(float(r['t_s']) / 60, 100 * float(r["predicted_p"])) for r in rows], "dash"))
            series.append((f"{lab}, decoded", slot, [(float(r['t_s']) / 60, 100 * int(r["decoded"])) for r in rows], "dots"))
        chart(f"{R}/plots/pass_{key}.svg", title,
              "Every 15 s of the 10 Dec pass. raw: no Doppler correction; TLE: corrected with a 4-day-old TLE",
              "Minutes from closest approach", "Decode (%)", series, unit=" min", y_range=(0, 100))
    print("\n".join(sorted(os.listdir(f"{R}/plots"))))


if __name__ == "__main__":
    main()
