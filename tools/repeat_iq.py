#!/usr/bin/env python3
"""Write N copies of a cf32 recording separated by noise gaps (offline twin of
what RecordingSource plays on a loop)."""
import argparse

import numpy as np

p = argparse.ArgumentParser()
p.add_argument("src")
p.add_argument("dst")
p.add_argument("--n", type=int, default=3)
p.add_argument("--gap-s", type=float, default=1.0)
p.add_argument("--rate", type=float, default=480e3)
p.add_argument("--noise-rms", type=float, default=0.002)
a = p.parse_args()
z = np.fromfile(a.src, dtype=np.complex64)
rng = np.random.default_rng(0)
ng = int(a.gap_s * a.rate)
gap = (a.noise_rms * (rng.standard_normal(ng) + 1j * rng.standard_normal(ng))).astype(np.complex64)
np.concatenate([np.concatenate([z, gap]) for _ in range(a.n)]).tofile(a.dst)
