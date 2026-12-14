#!/usr/bin/env python3
"""Where is the carrier in a converted IQ recording?

For (D)BPSK, squaring the signal removes the +-1 modulation and leaves a tone
at twice the carrier frequency: peak(FFT(z^2)) / 2 = carrier offset.

  carrier_check.py data/iq/ao73.cf32 --fs 480000
"""
import argparse

import numpy as np

p = argparse.ArgumentParser()
p.add_argument("iq")
p.add_argument("--fs", type=float, default=480e3)
p.add_argument("--decim", type=int, default=10, help="decimate first (signal is narrowband)")
a = p.parse_args()
z = np.fromfile(a.iq, dtype=np.complex64).astype(np.complex128)
# crude low-pass + decimate (the BPSK signal is ~2.4 kHz wide)
k = a.decim
z = np.convolve(z, np.ones(k) / k, mode="valid")[::k]
fs = a.fs / k
sq = z ** 2
n = 1 << int(np.ceil(np.log2(len(sq))))
spec = np.abs(np.fft.fft(sq * np.hanning(len(sq)), n))
f = np.fft.fftfreq(n, 1 / fs)
band = np.abs(f) < 6000  # carrier*2 within +-6 kHz
i = np.argmax(np.where(band, spec, 0))
print(f"squared-signal peak at {f[i]:+.1f} Hz -> carrier offset {f[i] / 2:+.1f} Hz "
      f"(peak {20 * np.log10(spec[i] / np.median(spec[band])):.1f} dB above median)")
