#!/usr/bin/env python3
"""Dependency-free SVG charts for the week-3 results (no matplotlib on this box).

  plot_svg.py rate    results/week3/rate_sendpath.csv  results/week3/rate.svg
  plot_svg.py cpu     results/week3/rate_sendpath.csv  results/week3/cpu.svg
  plot_svg.py stages  results/week3/rate_sendpath.csv  results/week3/stages.svg
  plot_svg.py frames  results/week3/frame_size.csv     results/week3/frames.svg

Charts follow one system: categorical slots in fixed order (validated light and
dark with the dataviz validator), 2 px lines, 8 px markers, hairline grid,
one y-axis, legend plus direct labels, native <title> hover tooltips, and a
prefers-color-scheme dark variant inside the SVG.
"""
import csv
import statistics
import sys
from collections import defaultdict
from xml.sax.saxutils import escape

W, H = 720, 400
ML, MR, MT, MB = 64, 140, 84, 52  # plot margins; right margin holds direct labels, top holds the legend row

STYLE = """
<style>
  svg { --surface:#ffffff; --ink:#191919; --ink2:#666666; --grid:#e7e7e7; --axis:#c2c2c2;
        --s1:#257de0; --s2:#f47230; --s3:#00b894; --s4:#f2a600; --s5:#ee7fac; --s6:#008a17; }
  @media (prefers-color-scheme: dark) {
    svg { --surface:#191919; --ink:#efefef; --ink2:#9c9c9c; --grid:#303030; --axis:#474747;
          --s1:#338ced; --s2:#e76624; --s3:#00a888; --s4:#d28e05; --s5:#e24d8b; --s6:#0aac23; }
  }
  text { font-family: system-ui, -apple-system, "Segoe UI", sans-serif; fill: var(--ink2); font-size: 12px; }
  .title { fill: var(--ink); font-size: 15px; font-weight: 600; }
  .sub { font-size: 12px; }
  .tick { font-variant-numeric: tabular-nums; }
  .lbl { fill: var(--ink); font-size: 12px; }
  .grid { stroke: var(--grid); stroke-width: 1; }
  .axis { stroke: var(--axis); stroke-width: 1; }
  .ref { stroke: var(--axis); stroke-width: 1.5; stroke-dasharray: 5 4; fill: none; }
</style>"""

SERIES_LABEL = {"queue": "Stock simulator (queue hand-off)", "direct": "Direct send (patched)",
                "b1": "1 packet per send (sendmmsg)", "b8": "8 packets per send (sendmmsg)"}
SERIES_SLOT = {"queue": 1, "direct": 2, "b1": 1, "b8": 2}
SERIES_ORDER = ("queue", "direct", "b1", "b8")


def load(path):
    rows = list(csv.DictReader(open(path)))
    return [r for r in rows if r.get("achieved_sps") not in (None, "", "0")]


def nice_ticks(vmax, n=5):
    raw = vmax / n
    mag = 10 ** len(str(int(raw))) / 10 if raw >= 1 else 0.1
    for m in (1, 2, 2.5, 5, 10):
        step = m * mag
        if vmax / step <= n:
            break
    ticks, v = [], 0.0
    while v <= vmax + 1e-9:
        ticks.append(round(v, 6))
        v += step
    if ticks[-1] < vmax:
        ticks.append(round(v, 6))
    return ticks


def fmt(v):
    return f"{v:g}"


def svg_open(title, subtitle):
    return [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" '
            f'role="img" aria-label="{escape(title)}">', STYLE,
            f'<rect width="{W}" height="{H}" fill="var(--surface)"/>',
            f'<text class="title" x="{ML}" y="24">{escape(title)}</text>',
            f'<text class="sub" x="{ML}" y="42">{escape(subtitle)}</text>']


def legend_row(items):
    """items: [(label, slot)] in one row under the subtitle, above the plot."""
    out, x, y = [], ML, MT - 14
    for label, slot in items:
        out.append(f'<rect x="{x}" y="{y - 9}" width="10" height="10" rx="2" fill="var(--s{slot})"/>')
        out.append(f'<text x="{x + 16}" y="{y}">{escape(label)}</text>')
        x += 16 + 6.6 * len(label) + 24
    return out


legend = legend_row


def axes(xticks, yticks, sx, sy, xlabel, ylabel):
    out = []
    for t in yticks:
        y = sy(t)
        out.append(f'<line class="grid" x1="{ML}" x2="{W - MR}" y1="{y:.1f}" y2="{y:.1f}"/>')
        out.append(f'<text class="tick" x="{ML - 8}" y="{y + 4:.1f}" text-anchor="end">{fmt(t)}</text>')
    out.append(f'<line class="axis" x1="{ML}" x2="{W - MR}" y1="{sy(0):.1f}" y2="{sy(0):.1f}"/>')
    for t in xticks:
        x = sx(t)
        out.append(f'<text class="tick" x="{x:.1f}" y="{H - MB + 18}" text-anchor="middle">{fmt(t)}</text>')
    out.append(f'<text x="{(ML + W - MR) / 2}" y="{H - 12}" text-anchor="middle">{escape(xlabel)}</text>')
    out.append(f'<text x="16" y="{(MT + H - MB) / 2}" text-anchor="middle" '
               f'transform="rotate(-90 16 {(MT + H - MB) / 2})">{escape(ylabel)}</text>')
    return out


def by_series(rows, ykey, scale=1.0):
    """{send_path: [(requested Msps, mean y, [values])]} averaged over repeats."""
    acc = defaultdict(lambda: defaultdict(list))
    for r in rows:
        if r.get(ykey) in (None, ""):
            continue
        acc[r["send_path"]][float(r["rate"]) / 1e6].append(float(r[ykey]) * scale)
    return {sp: sorted((x, statistics.mean(v), v) for x, v in d.items()) for sp, d in acc.items()}


def line_chart(rows, ykey, scale, title, subtitle, ylabel, ref_line, unit, out_path):
    data = by_series(rows, ykey, scale)
    xmax = max(x for s in data.values() for x, _, _ in s)
    ymax = max(max(y for _, y, _ in s) for s in data.values())
    if ref_line:
        ymax = max(ymax, xmax)
    xt, yt = nice_ticks(xmax), nice_ticks(ymax)
    sx = lambda v: ML + (W - ML - MR) * v / xt[-1]
    sy = lambda v: H - MB - (H - MT - MB) * v / yt[-1]
    out = svg_open(title, subtitle) + axes(xt, yt, sx, sy, "Requested sample rate (Msps)", ylabel)
    if ref_line:
        out.append(f'<line class="ref" x1="{sx(0):.1f}" y1="{sy(0):.1f}" x2="{sx(xt[-1]):.1f}" '
                   f'y2="{sy(min(xt[-1], yt[-1])):.1f}"/>')
        out.append(f'<text x="{sx(min(xt[-1], yt[-1]) * 0.62):.1f}" y="{sy(min(xt[-1], yt[-1]) * 0.62) - 8:.1f}" '
                   f'text-anchor="end">achieved = requested</text>')
    order = [sp for sp in SERIES_ORDER if sp in data]
    ends = []
    for sp in order:
        pts = data[sp]
        slot = SERIES_SLOT[sp]
        path = " ".join(f"{'M' if i == 0 else 'L'}{sx(x):.1f},{sy(y):.1f}" for i, (x, y, _) in enumerate(pts))
        out.append(f'<path d="{path}" fill="none" stroke="var(--s{slot})" stroke-width="2" '
                   f'stroke-linejoin="round" stroke-linecap="round"/>')
        for x, y, vals in pts:
            tip = f"{SERIES_LABEL[sp]}: requested {x:g} Msps -> {y:.2f} {unit} (runs: {', '.join(f'{v:.2f}' for v in vals)})"
            out.append(f'<g><title>{escape(tip)}</title>'
                       f'<circle cx="{sx(x):.1f}" cy="{sy(y):.1f}" r="12" fill="transparent"/>'
                       f'<circle cx="{sx(x):.1f}" cy="{sy(y):.1f}" r="4" fill="var(--s{slot})" '
                       f'stroke="var(--surface)" stroke-width="2"/></g>')
        ends.append([sy(pts[-1][1]), sp, pts[-1][1]])
    # direct labels at line ends, nudged apart if they collide
    ends.sort()
    # each label is two lines (~34 px incl. descenders); keep blocks 38 px apart
    for i in range(1, len(ends)):
        if ends[i][0] - ends[i - 1][0] < 38:
            ends[i][0] = ends[i - 1][0] + 38
    for y, sp, val in ends:
        out.append(f'<text class="lbl" x="{sx(xt[-1]) + 8:.1f}" y="{y - 3:.1f}">{escape(SERIES_LABEL[sp].split(" (")[0])}</text>')
        out.append(f'<text x="{sx(xt[-1]) + 8:.1f}" y="{y + 14:.1f}">{val:.1f} {escape(unit)}</text>')
    out += legend_row([(SERIES_LABEL[sp], SERIES_SLOT[sp]) for sp in order])
    out.append("</svg>")
    open(out_path, "w").write("\n".join(out))


STAGES = [("send", "send / hand-off", 1), ("serialize", "serialize", 2), ("fc_wait", "flow-control wait", 3),
          ("packet", "build packet", 4), ("fill", "fill payload", 5), ("sleep", "pacing sleep", 6)]


def stages_chart(rows, rate, out_path):
    rows = [r for r in rows if abs(float(r["rate"]) - rate) < 1 and r.get("sim_send_us")]
    groups = defaultdict(lambda: defaultdict(list))
    for r in rows:
        for key, _, _ in STAGES:
            groups[r["send_path"]][key].append(float(r[f"sim_{key}_us"]))
    order = [sp for sp in ("queue", "direct") if sp in groups]
    means = {sp: {k: statistics.mean(v) for k, v in groups[sp].items()} for sp in order}
    total_max = max(sum(m.values()) for m in means.values())
    xt = nice_ticks(total_max)
    left = 200
    sx = lambda v: left + (W - left - 40) * v / xt[-1]
    out = svg_open(f"Where the simulator's time goes per packet at {rate / 1e6:g} Msps requested",
                   "Mean wall time per packet in the simulator's send loop (us), stage timers added to chdr_stream.py")
    top, bar_h, gap = 96, 44, 40
    for t in xt:
        out.append(f'<line class="grid" x1="{sx(t):.1f}" x2="{sx(t):.1f}" y1="{top - 10}" '
                   f'y2="{top + len(order) * (bar_h + gap) - gap + 10}"/>')
        out.append(f'<text class="tick" x="{sx(t):.1f}" y="{top + len(order) * (bar_h + gap) - gap + 28}" '
                   f'text-anchor="middle">{fmt(t)}</text>')
    out.append(f'<text x="{(left + W - 40) / 2}" y="{top + len(order) * (bar_h + gap) - gap + 48}" '
               f'text-anchor="middle">Microseconds per packet</text>')
    for i, sp in enumerate(order):
        y = top + i * (bar_h + gap)
        out.append(f'<text class="lbl" x="{left - 10}" y="{y + bar_h / 2 - 2}" text-anchor="end">'
                   f'{escape(SERIES_LABEL[sp].split(" (")[0])}</text>')
        total = sum(means[sp].values())
        out.append(f'<text x="{left - 10}" y="{y + bar_h / 2 + 14}" text-anchor="end">'
                   f'{total:.1f} us/pkt</text>')
        x0 = 0.0
        visible = [(k, lab, s) for k, lab, s in STAGES if means[sp][k] > 0.05]
        for j, (key, lab, slot) in enumerate(visible):
            v = means[sp][key]
            xa, xb = sx(x0), sx(x0 + v)
            w = max(0.5, xb - xa - (2 if j < len(visible) - 1 else 0))  # 2 px surface gap
            rx = 4 if j == len(visible) - 1 else 0
            out.append(f'<g><title>{escape(f"{SERIES_LABEL[sp]}: {lab} {v:.1f} us/pkt")}</title>'
                       f'<rect x="{xa:.1f}" y="{y}" width="{w:.1f}" height="{bar_h}" rx="{rx}" fill="var(--s{slot})"/></g>')
            if w > 44:
                ink = "#0b0b0b" if slot == 4 else "#ffffff"
                out.append(f'<text x="{xa + w / 2:.1f}" y="{y + bar_h / 2 + 4}" text-anchor="middle" '
                           f'style="fill:{ink}">{v:.1f}</text>')
            x0 += v
    ly = top + len(order) * (bar_h + gap) + 60
    lx = left
    for key, lab, slot in STAGES:
        item_w = 16 + 6.8 * len(lab) + 18
        if lx + item_w > W - 20:  # wrap to a new legend row
            lx, ly = left, ly + 20
        out.append(f'<rect x="{lx}" y="{ly - 9}" width="10" height="10" rx="2" fill="var(--s{slot})"/>')
        out.append(f'<text x="{lx + 16}" y="{ly}">{escape(lab)}</text>')
        lx += item_w
    out[0] = out[0].replace(f'viewBox="0 0 {W} {H}" width="{W}" height="{H}"',
                            f'viewBox="0 0 {W} {ly + 20}" width="{W}" height="{ly + 20}"')
    out[2] = f'<rect width="{W}" height="{ly + 20}" fill="var(--surface)"/>'
    out.append("</svg>")
    open(out_path, "w").write("\n".join(out))


def frames_chart(rows, out_path):
    acc = defaultdict(lambda: defaultdict(list))
    for r in rows:
        acc[r["send_path"]][int(float(r["recv_frame_size"]))].append(float(r["achieved_sps"]) / 1e6)
    order = [sp for sp in ("queue", "direct") if sp in acc]
    sizes = sorted({s for d in acc.values() for s in d})
    ymax = max(statistics.mean(v) for d in acc.values() for v in d.values())
    yt = nice_ticks(ymax)
    sy = lambda v: H - MB - (H - MT - MB) * v / yt[-1]
    out = svg_open("recv_frame_size has no effect: UHD caps frames at 1500 B on a 1 GbE link",
                   "Achieved rate at 30.72 Msps requested vs recv_frame_size; payload stayed 1456-1484 B (mean of successful runs)")
    out += axes([], yt, lambda v: 0, sy, "recv_frame_size (bytes)", "Achieved (Msps)")
    gw = (W - ML - MR) / len(sizes)
    bw = min(36, gw / (len(order) + 1.5))
    for i, s in enumerate(sizes):
        cx = ML + gw * (i + 0.5)
        out.append(f'<text class="tick" x="{cx:.1f}" y="{H - MB + 18}" text-anchor="middle">{s}</text>')
        for j, sp in enumerate(order):
            vals = acc[sp].get(s)
            if not vals:
                continue
            v = statistics.mean(vals)
            x = cx + (j - len(order) / 2) * (bw + 2)
            y0, y1 = sy(0), sy(v)
            slot = SERIES_SLOT[sp]
            # bar with 4 px rounded data end, square at the baseline
            path = (f"M{x:.1f},{y0:.1f} L{x:.1f},{y1 + 4:.1f} Q{x:.1f},{y1:.1f} {x + 4:.1f},{y1:.1f} "
                    f"L{x + bw - 4:.1f},{y1:.1f} Q{x + bw:.1f},{y1:.1f} {x + bw:.1f},{y1 + 4:.1f} L{x + bw:.1f},{y0:.1f} Z")
            out.append(f'<g><title>{escape(f"{SERIES_LABEL[sp]}, frame {s} B: {v:.2f} Msps")}</title>'
                       f'<path d="{path}" fill="var(--s{slot})"/></g>')
            if i == len(sizes) - 1 or i == 0:
                out.append(f'<text class="lbl" x="{x + bw / 2:.1f}" y="{y1 - 6:.1f}" text-anchor="middle">{v:.1f}</text>')
    out += legend([(SERIES_LABEL[sp], SERIES_SLOT[sp]) for sp in order])
    out.append("</svg>")
    open(out_path, "w").write("\n".join(out))


def main():
    kind, src, dst = sys.argv[1:4]
    rows = load(src)
    if kind == "rate":
        line_chart(rows, "achieved_sps", 1e-6, "The simulator tops out around 8.5 Msps; direct send lifts it",
                   "Received rate vs requested, benchmark_rate against the UHD 4.11 MPM simulator (mean of 2 runs)",
                   "Received (Msps)", True, "Msps", dst)
    elif kind == "cpu":
        line_chart(rows, "cpu_sim_pct", 1.0, "Simulator CPU: one core is the limit",
                   "Simulator process CPU, 100 = one full core (it runs on one OS thread under gevent)",
                   "CPU (% of one core)", False, "%", dst)
    elif kind == "stages":
        stages_chart(rows, float(sys.argv[4]) if len(sys.argv) > 4 else 30.72e6, dst)
    elif kind == "frames":
        frames_chart(rows, dst)
    elif kind == "uhdcpu":  # week 4: series = generator batch size
        for r in rows:
            r["send_path"] = f"b{int(float(r['gen_batch']))}"
        line_chart(rows, "cpu_bench_pct", 1.0, "UHD's receive cost depends on how packets arrive",
                   "UHD + benchmark_rate CPU vs rate, C++ data plane, all runs lossless (mean of 3 runs)",
                   "CPU (% of one core)", False, "%", dst)
    elif kind == "ceiling":
        ceiling_chart(dst)


def ceiling_chart(out_path):
    """Highest rate each data plane delivered without loss (weeks 3-4)."""
    bars = [("Python simulator, stock", 8.0, 1, "ceiling 8.5 Msps (one core, gevent hand-off)"),
            ("Python simulator, direct send", 10.0, 2, "ceiling 10.8 Msps"),
            ("C++ chdr_gen", 61.44, 3, "no ceiling found: E320 maximum rate")]
    xt = nice_ticks(70)
    left, top, bar_h, gap = 230, 96, 40, 34
    sx = lambda v: left + (W - left - 60) * v / xt[-1]
    hh = top + len(bars) * (bar_h + gap) + 42
    out = svg_open("Highest lossless rate by data plane", "benchmark_rate RX against the emulated E320; "
                   "0 dropped samples, overruns and sequence errors")
    out[0] = out[0].replace(f'viewBox="0 0 {W} {H}" width="{W}" height="{H}"',
                            f'viewBox="0 0 {W} {hh}" width="{W}" height="{hh}"')
    out[2] = f'<rect width="{W}" height="{hh}" fill="var(--surface)"/>'
    for t in xt:
        out.append(f'<line class="grid" x1="{sx(t):.1f}" x2="{sx(t):.1f}" y1="{top - 8}" y2="{hh - 46}"/>')
        out.append(f'<text class="tick" x="{sx(t):.1f}" y="{hh - 30}" text-anchor="middle">{fmt(t)}</text>')
    out.append(f'<text x="{(left + W - 60) / 2}" y="{hh - 10}" text-anchor="middle">Msps</text>')
    for i, (label, v, slot, note) in enumerate(bars):
        y = top + i * (bar_h + gap)
        x0, x1 = sx(0), sx(v)
        path = (f"M{x0:.1f},{y} L{x1 - 4:.1f},{y} Q{x1:.1f},{y} {x1:.1f},{y + 4} L{x1:.1f},{y + bar_h - 4} "
                f"Q{x1:.1f},{y + bar_h} {x1 - 4:.1f},{y + bar_h} L{x0:.1f},{y + bar_h} Z")
        out.append(f'<g><title>{escape(f"{label}: {v:g} Msps lossless; {note}")}</title>'
                   f'<path d="{path}" fill="var(--s{slot})"/></g>')
        out.append(f'<text class="lbl" x="{left - 10}" y="{y + bar_h / 2 + 4}" text-anchor="end">{escape(label)}</text>')
        out.append(f'<text class="lbl" x="{x1 + 6:.1f}" y="{y + bar_h / 2 - 4}">{v:g}</text>')
        out.append(f'<text x="{x1 + 6:.1f}" y="{y + bar_h / 2 + 14}">{escape(note)}</text>' if x1 + 6 + 6.5 * len(note) < W
                   else f'<text x="{x1 - 6:.1f}" y="{y + bar_h + 14}" text-anchor="end">{escape(note)}</text>')
    out.append("</svg>")
    open(out_path, "w").write("\n".join(out))


if __name__ == "__main__":
    main()
