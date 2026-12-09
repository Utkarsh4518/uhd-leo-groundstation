#!/usr/bin/env python3
"""Fold `perf script` output into stacks, draw an SVG flame graph, and print
the hottest functions. No dependencies.

  perf script -i perf.data | flamegraph.py --svg out.svg --folded out.folded \
      --title "UHD RX, 61.44 Msps, batch 1" [--top 25]

Colour = where the time is spent: kernel, libuhd, C/C++ runtime, application
(benchmark_rate), other. Width = share of samples. Hover a frame for its
function, library, sample count and share.
"""
import argparse
import re
import sys
from collections import Counter, defaultdict
from xml.sax.saxutils import escape

CATS = [  # (name, test on library path, slot)
    ("kernel", lambda d: d.startswith("[kernel") or d == "[unknown]k", 1),
    ("libuhd", lambda d: "libuhd" in d, 2),
    ("C/C++ runtime", lambda d: any(x in d for x in ("libc.so", "libstdc++", "libm.so", "ld-linux", "libpthread")), 3),
    ("benchmark_rate", lambda d: "benchmark_rate" in d, 4),
    ("other", lambda d: True, 6),
]

HEADER = re.compile(r"^(\S.*?)\s+(\d+)(?:/(\d+))?\s+")
FRAME = re.compile(r"^\s+([0-9a-f]+)\s+(.*?)\s+\((.*)\)\s*$")


def short_sym(sym):
    sym = re.sub(r"\+0x[0-9a-f]+$", "", sym)
    if sym in ("[unknown]", ""):
        return "[unknown]"
    # trim template/argument noise so frames stay readable
    out, depth = [], 0
    for ch in sym:
        if ch in "<(":
            if depth == 0:
                out.append("<…>" if ch == "<" else "()")
            depth += 1
        elif ch in ">)":
            depth = max(0, depth - 1)
        elif depth == 0:
            out.append(ch)
    s = "".join(out).replace("()()", "()")
    return s[:120]


def category(dso):
    for name, test, slot in CATS:
        if test(dso):
            return name, slot
    return "other", 6


def parse(stream):
    stacks = Counter()
    frame_dso = {}
    comm, frames = None, []
    for line in stream:
        if not line.strip():
            if comm is not None and frames:
                key = tuple([comm] + [f for f, _ in reversed(frames)])
                stacks[key] += 1
                for f, d in frames:
                    frame_dso.setdefault(f, d)
            comm, frames = None, []
            continue
        m = FRAME.match(line)
        if m and comm is not None:
            dso = m.group(3)
            dso_short = dso.rsplit("/", 1)[-1]
            frames.append((short_sym(m.group(2)), dso_short))
            continue
        h = HEADER.match(line)
        if h:
            comm = h.group(1).strip()
            frames = []
    if comm is not None and frames:
        stacks[tuple([comm] + [f for f, _ in reversed(frames)])] += 1
    frame_dso[None] = ""
    return stacks, frame_dso


def build_tree(stacks):
    root = {"name": "all", "n": 0, "kids": {}}
    for stack, n in stacks.items():
        node = root
        node["n"] += n
        for f in stack:
            node = node["kids"].setdefault(f, {"name": f, "n": 0, "kids": {}})
            node["n"] += n
    return root


def depth_of(node):
    return 1 + max((depth_of(k) for k in node["kids"].values()), default=0)


STYLE = """<style>
  svg { --surface:#ffffff; --ink:#191919; --ink2:#666666;
        --s1:#257de0; --s2:#f47230; --s3:#00b894; --s4:#f2a600; --s5:#ee7fac; --s6:#9c9c9c; }
  @media (prefers-color-scheme: dark) {
    svg { --surface:#191919; --ink:#efefef; --ink2:#9c9c9c;
          --s1:#338ced; --s2:#e76624; --s3:#00a888; --s4:#d28e05; --s5:#e24d8b; --s6:#6b6b6b; }
  }
  text { font-family: system-ui, -apple-system, "Segoe UI", sans-serif; font-size: 11px; fill: var(--ink2); }
  .title { fill: var(--ink); font-size: 15px; font-weight: 600; }
  .f { fill: #ffffff; }
  .fd { fill: #0b0b0b; }
</style>"""


def draw(root, frame_dso, title, subtitle, path, width=1200, fh=17):
    total = root["n"]
    depth = depth_of(root)
    top_pad, legend_h = 64, 28
    height = top_pad + depth * fh + legend_h + 10
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" '
           f'height="{height}" role="img" aria-label="{escape(title)}">', STYLE,
           f'<rect width="{width}" height="{height}" fill="var(--surface)"/>',
           f'<text class="title" x="10" y="24">{escape(title)}</text>',
           f'<text x="10" y="42">{escape(subtitle)}</text>']
    usable = width - 20
    base_y = top_pad + (depth - 1) * fh

    def rec(node, x, level):
        w = usable * node["n"] / total
        if w < 0.3:
            return
        y = base_y - level * fh
        name = node["name"]
        dso = frame_dso.get(name, "") if level > 1 else ""
        cat, slot = ("thread", 5) if level == 1 else (("all", 6) if level == 0 else category(dso))
        pct = 100 * node["n"] / total
        tip = f"{name} [{dso or cat}] {node['n']} samples, {pct:.1f}%"
        out.append(f'<g><title>{escape(tip)}</title><rect x="{x:.2f}" y="{y}" width="{max(w - 0.5, 0.3):.2f}" '
                   f'height="{fh - 1}" rx="2" fill="var(--s{slot})"/>')
        chars = int((w - 6) / 6.3)
        if chars >= 4:
            label = name if len(name) <= chars else name[: chars - 1] + "…"
            cls = "fd" if slot == 4 else "f"
            out.append(f'<text class="{cls}" x="{x + 3:.2f}" y="{y + fh - 5}">{escape(label)}</text>')
        out.append("</g>")
        cx = x
        for kid in sorted(node["kids"].values(), key=lambda k: k["name"]):
            rec(kid, cx, level + 1)
            cx += usable * kid["n"] / total

    rec(root, 10, 0)
    lx, ly = 10, height - 14
    for name, slot in [("thread", 5)] + [(n, s) for n, _, s in CATS]:
        out.append(f'<rect x="{lx}" y="{ly - 9}" width="10" height="10" rx="2" fill="var(--s{slot})"/>')
        out.append(f'<text x="{lx + 15}" y="{ly}">{escape(name)}</text>')
        lx += 15 + 6.5 * len(name) + 22
    out.append("</svg>")
    open(path, "w").write("\n".join(out))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--svg")
    p.add_argument("--folded")
    p.add_argument("--title", default="Flame graph")
    p.add_argument("--top", type=int, default=20)
    a = p.parse_args()
    stacks, frame_dso = parse(sys.stdin)
    total = sum(stacks.values())
    if not total:
        sys.exit("no samples parsed")
    if a.folded:
        with open(a.folded, "w") as f:
            for st, n in stacks.most_common():
                f.write(";".join(st) + f" {n}\n")
    # self time (leaf) and inclusive time per function; per category; per thread
    self_t, incl_t, cat_t, thread_t = Counter(), Counter(), Counter(), Counter()
    for st, n in stacks.items():
        thread_t[st[0]] += n
        leaf = st[-1]
        self_t[leaf] += n
        cat_t[category(frame_dso.get(leaf, ""))[0]] += n
        for f in set(st[1:]):
            incl_t[f] += n
    print(f"samples: {total}")
    print("by thread:   " + ", ".join(f"{k} {100 * v / total:.1f}%" for k, v in thread_t.most_common(6)))
    print("by category (self): " + ", ".join(f"{k} {100 * v / total:.1f}%" for k, v in cat_t.most_common()))
    print(f"\ntop {a.top} by self time:")
    for f, n in self_t.most_common(a.top):
        print(f"  {100 * n / total:5.1f}%  {f}  [{frame_dso.get(f, '')}]")
    print(f"\ntop {a.top} by inclusive time:")
    for f, n in incl_t.most_common(a.top):
        print(f"  {100 * n / total:5.1f}%  {f}  [{frame_dso.get(f, '')}]")
    if a.svg:
        draw(build_tree(stacks), frame_dso, a.title,
             f"{total} samples of software cpu-clock at 997 Hz (WSL2 has no hardware PMU); width = share of samples", a.svg)


if __name__ == "__main__":
    main()
