#!/usr/bin/env python3
"""Report figure: the four pass waterfalls as one PNG (no plotting libraries).

Left to right: no Doppler correction, corrected with a 4-day-old orbit.
Top to bottom: AO-73, GOMX-1. White line: carrier. Orange dashes: the
decoder's frequency window. Reads the data built into viz/leo_pass_sim.html.

  python3 tools/render_waterfalls.py   -> results/week12/waterfalls.png
"""
import base64
import json
import os
import struct
import zlib

import numpy as np

GS = os.path.expanduser("~/groundstation")
html = open(f"{GS}/viz/leo_pass_sim.html", encoding="utf-8").read()
start = html.index("const D = ") + len("const D = ")
D, _ = json.JSONDecoder().raw_decode(html[start:])

STOPS = [(0, (12, 16, 38)), (0.25, (40, 52, 110)), (0.5, (30, 125, 140)), (0.75, (110, 190, 105)), (1, (250, 232, 90))]
x = np.linspace(0, 1, 256)
LUT = np.stack([np.interp(x, [s[0] for s in STOPS], [s[1][c] for s in STOPS]) for c in range(3)], 1).astype(np.uint8)

SCALE_X = 2
GAP = 20


def panel(sat, mode):
    s = D["sats"][sat]
    w = s["water"][mode]
    a = np.frombuffer(base64.b64decode(w["data"]), np.uint8).reshape(w["h"], w["w"])
    img = np.repeat(LUT[a], SCALE_X, axis=1)
    H, W = img.shape[:2]
    X = lambda f: int(round((f + D["span"]) / (2 * D["span"]) * (W - 1)))
    for f in s["window"]:
        for y in range(H):
            if (y // 8) % 2 == 0:
                img[y, max(X(f) - 1, 0):X(f) + 1] = (240, 162, 58)
    t = np.array(s["geo"]["t"])
    dop = np.interp(w["t0"] + np.arange(H) * w["dt"], t, s["geo"][mode])
    for y in range(H):
        cx = X(dop[y])
        img[y, max(cx - 1, 0):cx + 2] = (255, 255, 255)
    return img


rows = [np.concatenate([panel(s, "raw"), np.full((400, GAP, 3), 255, np.uint8), panel(s, "fixed")], axis=1)
        for s in ("ao73", "gomx1")]
full = np.concatenate([rows[0], np.full((GAP, rows[0].shape[1], 3), 255, np.uint8), rows[1]], axis=0)


def write_png(path, rgb):
    h, w = rgb.shape[:2]
    raw = b"".join(b"\x00" + rgb[y].tobytes() for y in range(h))
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    open(path, "wb").write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                           + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


os.makedirs(f"{GS}/results/week12", exist_ok=True)
write_png(f"{GS}/results/week12/waterfalls.png", full)
print(full.shape, os.path.getsize(f"{GS}/results/week12/waterfalls.png"))
