#!/usr/bin/env python3
"""README chart: where UHD's time goes while receiving.

  rx_time.py results/week5/fcfreq_uhd_r1 results/week5/fcfreq_uhd_r2
      recompute results/week5/rx_time.json from the profiles, then draw
  rx_time.py
      draw docs/rx-time-{light,dark}.svg from the saved JSON
"""
import collections
import json
import os
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
DATA = os.path.join(ROOT, "results/week5/rx_time.json")
RX, CTRL = "bmark_rx_stream", "uhd_ctrl_ep0001"

# receive-thread rows; each sample falls in exactly one
ROWS = {
    "recv": ("Receiving each packet", "recv(): network code in the kernel", "os"),
    "uhd": ("UHD's own packet handling", "headers, buffers, timestamps", "uhd"),
    "poll": ("Waiting for the next packet", "poll()", "os"),
    "copy": ("Copying the data to UHD", "from the kernel to user memory", "os"),
    "convert": ("Converting the samples", "16-bit integers to floating point", "uhd"),
    "flow": ("Sending flow-control replies", "tells the radio to keep sending", "os"),
}
THEMES = {
    "light": dict(text="#1f2328", muted="#59636e", card="#ffffff", line="#d1d9e0", track="#eef1f4",
                  os="#0969da", uhd="#bc6c00", ctrl="#bf3989", ctrlbg="#fdeef6", neutral="#57606a", on="#ffffff"),
    "dark": dict(text="#e6edf3", muted="#9da7b3", card="#161b22", line="#3d444d", track="#21262d",
                 os="#6cb0ff", uhd="#f0a840", ctrl="#f778ba", ctrlbg="#2a1422", neutral="#8b949e", on="#0d1117"),
}
FONT = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"


def category(stack):
    if "__libc_send" in stack or "__sys_sendto" in stack:
        return "flow"
    if "copyout" in stack:
        return "copy"
    if "__libc_recv" in stack:
        return "recv"
    if "__GI___poll" in stack or "do_sys_poll" in stack:
        return "poll"
    if "convert_sc16" in stack:
        return "convert"
    return "uhd"


def measure(dirs):
    rows = collections.Counter()
    threads = collections.Counter()
    for d in dirs:
        per_thread = collections.Counter()
        cats = collections.Counter()
        for line in open(f"{d}/stacks.folded", encoding="utf-8"):
            stack, n = line.rsplit(" ", 1)
            thread = stack.split(";", 1)[0]
            per_thread[thread] += int(n)
            if thread == RX:
                cats[category(stack)] += int(n)
        for k in ROWS:
            rows[k] += 100 * cats[k] / per_thread[RX] / len(dirs)
        for k in (RX, CTRL):
            threads[k] += 100 * per_thread[k] / sum(per_thread.values()) / len(dirs)
    return {"runs": [os.path.basename(d.rstrip("/")) for d in dirs],
            "threads_pct": {k: round(v, 1) for k, v in threads.items()},
            "receive_thread_pct": {k: round(rows[k], 1) for k in ROWS}}


def draw(c, data):
    out = []

    def rect(x, y, w, h, fill, stroke="none", r=8, sw=1.5):
        out.append(f'<rect x="{x:.1f}" y="{y}" width="{w:.1f}" height="{h}" rx="{r}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>')

    def text(x, y, s, size=14, fill=None, weight=400, anchor="start"):
        out.append(f'<text x="{x:.1f}" y="{y}" font-size="{size}" font-weight="{weight}" fill="{fill or c["muted"]}" text-anchor="{anchor}">{s}</text>')

    rx, ctrl = data["threads_pct"][RX], data["threads_pct"][CTRL]
    rows = sorted(data["receive_thread_pct"].items(), key=lambda kv: -kv[1])
    text(20, 30, "Where UHD spends its time receiving at 61.44 Msps", 21, c["text"], 600)
    text(20, 53, "Share of CPU samples, mean of two profiled runs", 14)

    split = 20 + 840 * rx / (rx + ctrl)
    rect(20, 72, split - 23, 54, c["neutral"])
    rect(split + 3, 72, 860 - split - 3, 54, c["ctrl"])
    text((20 + split) / 2, 96, f"Receive thread  {rx:.0f}%", 17, c["on"], 700, "middle")
    text((20 + split) / 2, 115, "moves the samples", 13, c["on"], 400, "middle")
    text((split + 860) / 2, 96, f"Control thread  {ctrl:.0f}%", 17, c["on"], 700, "middle")
    text((split + 860) / 2, 115, "moves no data", 13, c["on"], 400, "middle")

    text(20, 164, "Inside the receive thread", 16, c["text"], 600)
    y = 180
    top = rows[0][1]
    for key, value in rows:
        title, detail, group = ROWS[key]
        text(20, y + 17, title, 15, c["text"], 600)
        text(20, y + 35, detail, 12.5)
        rect(300, y + 5, 490, 32, c["track"], r=6)
        rect(300, y + 5, 490 * value / top, 32, c[group], r=6)
        text(860, y + 28, f"{value:.0f}%", 18, c["text"], 700, "end")
        y += 52

    totals = {g: sum(v for k, v in rows if ROWS[k][2] == g) for g in ("os", "uhd")}
    y += 8
    for x, g, label in ((20, "os", "Getting packets through the operating system"), (500, "uhd", "UHD's own work")):
        rect(x, y, 14, 14, c[g], r=3)
        text(x + 22, y + 12, f"{label}: {totals[g]:.0f}%", 14, c["text"])

    y += 36
    rect(20, y, 840, 72, c["ctrlbg"], c["ctrl"], 10)
    text(38, y + 29, "Why the control thread is busy", 15, c["text"], 600)
    text(38, y + 52, "It sleeps for 1 ns at a time and wakes about 17,000 times a second. A 100 µs sleep cut UHD's CPU by 18%.", 13.5, c["text"])
    height = y + 90

    label = ("UHD profile at 61.44 Msps: the receive thread takes "
             f"{rx:.0f}% of samples and the control thread {ctrl:.0f}%. Most receive time goes on getting packets through the operating system.")
    head = (f'<svg xmlns="http://www.w3.org/2000/svg" width="880" height="{height}" viewBox="0 0 880 {height}" '
            f'font-family="{FONT}" role="img" aria-label="{label}">\n')
    return head + "\n".join(out) + "\n</svg>\n"


if len(sys.argv) > 1:
    with open(DATA, "w", newline="\n") as f:
        json.dump(measure(sys.argv[1:]), f, indent=1)
        f.write("\n")
data = json.load(open(DATA))
os.makedirs(os.path.join(ROOT, "docs"), exist_ok=True)
for name, colours in THEMES.items():
    with open(os.path.join(ROOT, f"docs/rx-time-{name}.svg"), "w", encoding="utf-8", newline="\n") as f:
        f.write(draw(colours, data))
print(json.dumps(data))
