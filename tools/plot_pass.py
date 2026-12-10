#!/usr/bin/env python3
"""Time-series charts of LEO passes (week 6), same style as plot_svg.py.

  plot_pass.py results/week6/plots/doppler.svg doppler_hz 1e-3 kHz \
      "Doppler shift over the pass" "subtitle" "Doppler (kHz)" \
      results/week6/ao73.csv:"AO-73, 145.935 MHz" results/week6/gomx1.csv:"GOMX-1, 437.250 MHz"

x is minutes from closest approach (TCA), so passes of different satellites
share one axis. One y-axis per chart; legend plus direct end labels.
"""
import csv
import math
import sys
from xml.sax.saxutils import escape

sys.path.insert(0, __file__.rsplit("/", 1)[0])
from plot_svg import H, MB, ML, MR, MT, W, fmt, legend_row, svg_open  # noqa: E402


def ticks(lo, hi, n=6):
    span = hi - lo
    raw = span / n
    mag = 10 ** math.floor(math.log10(raw)) if raw > 0 else 1
    step = next(m * mag for m in (1, 2, 2.5, 5, 10) if span / (m * mag) <= n)
    t0 = math.floor(lo / step) * step
    out, v = [], t0
    while v <= hi + step * 1e-9:
        out.append(round(v, 10))
        v += step
    if out[-1] < hi:
        out.append(round(v, 10))
    return out


def main():
    out_path, ycol, scale, unit, title, subtitle, ylabel = sys.argv[1:8]
    scale = float(scale)
    series = []
    for i, spec in enumerate(sys.argv[8:]):
        path, label = spec.split(":", 1)
        rows = list(csv.DictReader(open(path)))
        pts = [(float(r["t_from_tca_s"]) / 60, float(r[ycol]) * scale) for r in rows]
        series.append((label, i + 1, pts))
    xs = [x for _, _, p in series for x, _ in p]
    ys = [y for _, _, p in series for _, y in p]
    xt, yt = ticks(min(xs), max(xs)), ticks(min(ys), max(ys))
    sx = lambda v: ML + (W - ML - MR) * (v - xt[0]) / (xt[-1] - xt[0])
    sy = lambda v: H - MB - (H - MT - MB) * (v - yt[0]) / (yt[-1] - yt[0])
    out = svg_open(title, subtitle)
    for t in yt:
        out.append(f'<line class="{"axis" if t == 0 else "grid"}" x1="{ML}" x2="{W - MR}" y1="{sy(t):.1f}" y2="{sy(t):.1f}"/>')
        out.append(f'<text class="tick" x="{ML - 8}" y="{sy(t) + 4:.1f}" text-anchor="end">{fmt(t)}</text>')
    for t in xt:
        out.append(f'<text class="tick" x="{sx(t):.1f}" y="{H - MB + 22}" text-anchor="middle">{fmt(t)}</text>')
    out.append(f'<line class="axis" x1="{sx(0):.1f}" x2="{sx(0):.1f}" y1="{MT}" y2="{H - MB}" stroke-dasharray="3 3"/>')
    out.append(f'<text x="{sx(0) + 4:.1f}" y="{MT + 12}">closest approach</text>')
    out.append(f'<text x="{(ML + W - MR) / 2}" y="{H - 12}" text-anchor="middle">Minutes from closest approach (TCA)</text>')
    out.append(f'<text x="16" y="{(MT + H - MB) / 2}" text-anchor="middle" '
               f'transform="rotate(-90 16 {(MT + H - MB) / 2})">{escape(ylabel)}</text>')
    ends = []
    for label, slot, pts in series:
        d = " ".join(f"{'M' if i == 0 else 'L'}{sx(x):.1f},{sy(y):.1f}" for i, (x, y) in enumerate(pts))
        out.append(f'<path d="{d}" fill="none" stroke="var(--s{slot})" stroke-width="2" stroke-linejoin="round"/>')
        for x, y in pts[:: max(1, len(pts) // 40)]:  # hover targets, ~40 per series
            out.append(f'<g><title>{escape(f"{label}: {x:+.2f} min from TCA, {y:.3g} {unit}")}</title>'
                       f'<circle cx="{sx(x):.1f}" cy="{sy(y):.1f}" r="7" fill="transparent"/></g>')
        ends.append([sy(pts[-1][1]), label, pts[-1][1], slot])
    ends.sort()
    for i in range(1, len(ends)):
        if ends[i][0] - ends[i - 1][0] < 38:
            ends[i][0] = ends[i - 1][0] + 38
    for y, label, val, slot in ends:
        out.append(f'<text class="lbl" x="{W - MR + 8}" y="{y - 3:.1f}">{escape(label.split(",")[0])}</text>')
        out.append(f'<text x="{W - MR + 8}" y="{y + 14:.1f}">{val:.3g} {escape(unit)} at LOS</text>')
    out += legend_row([(label, slot) for label, slot, _ in series])
    out.append("</svg>")
    open(out_path, "w").write("\n".join(out))


if __name__ == "__main__":
    main()
