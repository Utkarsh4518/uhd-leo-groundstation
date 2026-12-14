#!/usr/bin/env python3
"""CPU reference for gpudsp's detector: batched FFT + peak/mean test on one
core (scipy.fft, complex64, workers=1). Prints ns per sample."""
import json
import time

import numpy as np
from scipy import fft

NFFT, N, K = 4096, 1 << 22, 20.0
rng = np.random.default_rng(0)
x = ((rng.standard_normal(N) + 1j * rng.standard_normal(N))).astype(np.complex64).reshape(-1, NFFT)
times = []
for _ in range(7):
    t0 = time.process_time()
    X = fft.fft(x, axis=1, workers=1)
    p = X.real ** 2 + X.imag ** 2
    mean = p.mean(axis=1)
    idx = p.argmax(axis=1)
    flagged = p[np.arange(len(p)), idx] > K * mean
    times.append(time.process_time() - t0)
assert X.dtype == np.complex64
print(json.dumps({"cpu_detect_ns_per_sample": round(float(np.median(times)) / N * 1e9, 3),
                  "nfft": NFFT, "flagged": int(flagged.sum())}))
