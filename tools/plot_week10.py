#!/usr/bin/env python3
"""Week 10 chart: end-to-end throughput vs chunk size for the three host-memory
modes (log y), with the E320's 61.44 Msps as a reference line."""
import json
import math
import os
import statistics
import sys
from collections import defaultdict
from xml.sax.saxutils import escape

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from plot_svg import H, MB, ML, MR, MT, W, legend_row, svg_open  # noqa: E402

by = defaultdict(list)
for line in open("results/week10/bench.jsonl"):
    s = json.loads(line)["stats"]
    if s["nco"] == "int":
        by[(s["mem"], s["chunk"])].append(s["end_to_end_msps"])
chunks = sorted({k[1] for k in by})
ymin, ymax = 10, 3000
sx = lambda i: ML + (W - ML - MR) * (i + 0.5) / len(chunks)
sy = lambda v: H - MB - (H - MT - MB) * (math.log10(v) - math.log10(ymin)) / (math.log10(ymax) - math.log10(ymin))
out = svg_open("Zero-copy wins at small chunks; pinned catches up at large ones",
               "Send to GPU, Doppler mix, FFT detect, return: end-to-end Msps (log scale), median of 3")
for v in (10, 30, 100, 300, 1000, 3000):
    out.append(f'<line class="grid" x1="{ML}" x2="{W - MR}" y1="{sy(v):.1f}" y2="{sy(v):.1f}"/>')
    out.append(f'<text class="tick" x="{ML - 8}" y="{sy(v) + 4:.1f}" text-anchor="end">{v:,}</text>')
out.append(f'<line class="ref" x1="{ML}" x2="{W - MR}" y1="{sy(61.44):.1f}" y2="{sy(61.44):.1f}"/>')
out.append(f'<text x="{W - MR + 8}" y="{sy(61.44) + 4:.1f}">61.44 Msps</text>')
for i, c in enumerate(chunks):
    out.append(f'<text class="tick" x="{sx(i):.1f}" y="{H - MB + 20}" text-anchor="middle">{c:,}</text>')
out.append(f'<text x="{(ML + W - MR) / 2}" y="{H - 12}" text-anchor="middle">Chunk size (samples)</text>')
out.append(f'<text x="16" y="{(MT + H - MB) / 2}" text-anchor="middle" '
           f'transform="rotate(-90 16 {(MT + H - MB) / 2})">Msps</text>')
series = [("pageable", 1), ("pinned", 2), ("mapped", 3)]
for mem, slot in series:
    pts = [(i, statistics.median(by[(mem, c)])) for i, c in enumerate(chunks)]
    d = " ".join(f"{'M' if k == 0 else 'L'}{sx(i):.1f},{sy(v):.1f}" for k, (i, v) in enumerate(pts))
    out.append(f'<path d="{d}" fill="none" stroke="var(--s{slot})" stroke-width="2"/>')
    for i, v in pts:
        out.append(f'<g><title>{escape(f"{mem}, {chunks[i]:,} samples: {v:,.0f} Msps")}</title>'
                   f'<circle cx="{sx(i):.1f}" cy="{sy(v):.1f}" r="4" fill="var(--s{slot})" '
                   f'stroke="var(--surface)" stroke-width="2"/></g>')
    dy = {"mapped": -6, "pinned": 10}.get(mem, 4)  # the two curves nearly meet
    out.append(f'<text class="lbl" x="{sx(len(chunks) - 1) + 10:.1f}" y="{sy(pts[-1][1]) + dy:.1f}">{mem}</text>')
out += legend_row([(m, s) for m, s in series])
out.append("</svg>")
os.makedirs("results/week10/plots", exist_ok=True)
open("results/week10/plots/throughput.svg", "w").write("\n".join(out))
print("ok")
