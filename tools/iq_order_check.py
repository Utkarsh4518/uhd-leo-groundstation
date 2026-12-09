#!/usr/bin/env python3
"""End-to-end I/Q order check for the simulator path.

  iq_order_check.py make  out.cf32 [--freq 50e3 --rate 480e3]   # write a complex tone
  iq_order_check.py check rx.cf32  [--rate 480e3]               # report the strongest frequency

If I and Q were swapped anywhere (sim packing, UHD conversion), a +50 kHz tone
comes out at -50 kHz (a swap conjugates the signal, mirroring the spectrum).
That would flip FSK bits and break decoding, so it is worth checking once.
"""
import argparse
import json

import numpy as np

p = argparse.ArgumentParser()
p.add_argument("cmd", choices=["make", "check"])
p.add_argument("path")
p.add_argument("--freq", type=float, default=50e3)
p.add_argument("--rate", type=float, default=480e3)
a = p.parse_args()

if a.cmd == "make":
    n = int(a.rate)  # 1 s
    t = np.arange(n) / a.rate
    (0.5 * np.exp(2j * np.pi * a.freq * t)).astype(np.complex64).tofile(a.path)
    json.dump({"samp_rate": a.rate, "tone_hz": a.freq}, open(a.path + ".json", "w"))
    print(f"wrote {n} samples, tone at {a.freq:+.0f} Hz")
else:
    z = np.fromfile(a.path, dtype=np.complex64)
    z = z[len(z) // 4 :][: 1 << 18]  # skip start-up, take 2^18 samples
    spec = np.abs(np.fft.fftshift(np.fft.fft(z * np.hanning(len(z)))))
    freqs = np.fft.fftshift(np.fft.fftfreq(len(z), 1 / a.rate))
    k = int(np.argmax(spec))
    print(f"{len(z)} samples, peak at {freqs[k]:+.0f} Hz, "
          f"peak/median {20 * np.log10(spec[k] / np.median(spec)):.1f} dB, "
          f"rms {np.sqrt(np.mean(np.abs(z) ** 2)):.3f}")
