#!/usr/bin/env python3
"""Validate gpu/gpudsp against the CPU emulator and against theory."""
import json
import os
import subprocess
import sys
import tempfile

import numpy as np

GS = os.path.expanduser("~/groundstation")
GPU = os.path.join(GS, "prefix/bin/gpudsp")
EMU = os.path.join(GS, "prefix/bin/chanemu")
TMP = tempfile.mkdtemp(prefix="gpu_tests_")
FS = 480_000.0
results = []


def path(n):
    return os.path.join(TMP, n)


def check(name, ok, detail):
    results.append(ok)
    print(f"{'PASS' if ok else 'FAIL'}  {name}: {detail}")


rng = np.random.default_rng(3)
n = 1 << 20
x = ((rng.standard_normal(n) + 1j * rng.standard_normal(n)) * 0.3).astype(np.complex64)
x.tofile(path("noise.cf32"))

# 1. GPU mixer vs CPU emulator (SIMD rotator) and vs exact float64 reference
for dop in (5000.0, -9731.3):
    subprocess.run([GPU, "mix", "--in", path("noise.cf32"), "--out", path("g.cf32"), "--fs", str(FS),
                    "--doppler", str(dop)], check=True, capture_output=True)
    subprocess.run([EMU, "--in", path("noise.cf32"), "--out", path("c.cf32"), "--fs", str(FS),
                    "--const-doppler", str(dop), "--no-delay"], check=True, capture_output=True)
    g = np.fromfile(path("g.cf32"), np.complex64)
    c = np.fromfile(path("c.cf32"), np.complex64)
    exact = x.astype(np.complex128) * np.exp(2j * np.pi * dop * np.arange(n) / FS)
    eg, ec = np.max(np.abs(g - exact)), np.max(np.abs(c - exact))
    check(f"GPU mixer at {dop:+.1f} Hz vs exact", eg < 3e-6,
          f"max error GPU {eg:.1e}, CPU emulator {ec:.1e} ({n} samples)")

# 2. detector false-alarm rate on noise vs theory 1-(1-e^-k)^N
nfft = 1024
m = 1 << 24
z = ((rng.standard_normal(m) + 1j * rng.standard_normal(m))).astype(np.complex64)
z.tofile(path("big.cf32"))
for k in (7.0, 9.0, 11.0):
    r = json.loads(subprocess.run([GPU, "detect", "--in", path("big.cf32"), "--fs", str(FS), "--nfft",
                                   str(nfft), "--k", str(k)], capture_output=True, text=True,
                                  check=True).stdout)
    # |X|^2/mean is Exp(1) per bin; the frame mean also contains the max, so the
    # theory is approximate (slightly optimistic) for large k
    want = 1 - (1 - np.exp(-k)) ** nfft
    got = r["flagged_frac"]
    sigma = np.sqrt(want * (1 - want) / r["frames"])
    check(f"false alarms, noise only, k={k:g}", abs(got - want) < max(5 * sigma, 0.15 * want),
          f"measured {got:.4f}, theory {want:.4f} ({r['frames']} frames)")

# 3. a tone is detected at the right frequency
for f0 in (25_000.0, -100_000.0):
    t = np.arange(1 << 18) / FS
    y = (0.05 * np.exp(2j * np.pi * f0 * t) +
         (rng.standard_normal(1 << 18) + 1j * rng.standard_normal(1 << 18)) * 0.1).astype(np.complex64)
    y.tofile(path("tone.cf32"))
    r = json.loads(subprocess.run([GPU, "detect", "--in", path("tone.cf32"), "--fs", str(FS), "--nfft",
                                   "4096", "--k", "20"], capture_output=True, text=True, check=True).stdout)
    err = abs(r["mean_flagged_freq_hz"] - f0)
    check(f"tone at {f0 / 1e3:+g} kHz detected", r["flagged_frac"] > 0.99 and err <= r["bin_hz"],
          f"flagged {r['flagged_frac']:.3f}, mean freq {r['mean_flagged_freq_hz']:.1f} Hz (bin {r['bin_hz']:.0f} Hz)")

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
