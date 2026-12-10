#!/usr/bin/env python3
"""Validation tests for emu/chanemu: each channel effect against a known answer.

  chanemu_tests.py            prints one line per test and PASS/FAIL, exits 1 on failure
"""
import csv
import json
import os
import subprocess
import sys
import tempfile

import numpy as np

GS = os.path.expanduser("~/groundstation")
EXE = os.path.join(GS, "prefix/bin/chanemu")
PROFILE = os.path.join(GS, "results/week6/ao73.csv")
TMP = tempfile.mkdtemp(prefix="chanemu_tests_")
results = []


def run(x, args, fs):
    fi, fo = os.path.join(TMP, "in.cf32"), os.path.join(TMP, "out.cf32")
    x.astype(np.complex64).tofile(fi)
    r = subprocess.run([EXE, "--in", fi, "--out", fo, "--fs", str(fs)] + args,
                       capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(r.stderr)
    stats = json.loads(r.stderr.split("chanemu stats: ", 1)[1])
    return np.fromfile(fo, dtype=np.complex64), stats


def check(name, ok, detail):
    results.append(ok)
    print(f"{'PASS' if ok else 'FAIL'}  {name}: {detail}")


def peak_freq(y, fs):
    n = len(y)
    spec = np.abs(np.fft.fft(y * np.hanning(n)))
    k = int(np.argmax(spec))
    # parabolic interpolation of the peak bin
    a, b, c = np.log(spec[k - 1] + 1e-30), np.log(spec[k] + 1e-30), np.log(spec[(k + 1) % n] + 1e-30)
    delta = 0.5 * (a - c) / (a - 2 * b + c)
    f = (k + delta) * fs / n
    return f - fs if f > fs / 2 else f


fs = 480_000.0
rng = np.random.default_rng(1)

# 1. constant Doppler on a DC tone, SIMD vs sincos
x = np.ones(1 << 18, dtype=np.complex64)
y_simd, _ = run(x, ["--const-doppler", "5000", "--mixer", "simd"], fs)
y_sc, _ = run(x, ["--const-doppler", "5000", "--mixer", "sincos"], fs)
f = peak_freq(y_simd, fs)
check("Doppler +5 kHz (SIMD rotator)", abs(f - 5000) < 0.5, f"peak at {f:.3f} Hz")
err = float(np.max(np.abs(y_simd - y_sc)))
check("SIMD rotator vs exact sincos", err < 1e-4, f"max |difference| {err:.2e} over {len(x)} samples")
amp = float(np.max(np.abs(np.abs(y_simd) - 1)))
check("SIMD rotator amplitude drift", amp < 1e-5, f"max | |y|-1 | = {amp:.2e}")

# 2. Doppler following the whole AO-73 pass (time compressed 60x)
fs2 = 48_000.0
prof = list(csv.DictReader(open(PROFILE)))
t_prof = np.array([float(r["t_from_tca_s"]) for r in prof])
d_prof = np.array([float(r["doppler_hz"]) for r in prof])
t0, scale = t_prof[0], 60.0
n = int((t_prof[-1] - t_prof[0]) / scale * fs2)
y, st = run(np.ones(n, dtype=np.complex64), ["--profile", PROFILE, "--t0", str(t0), "--time-scale", str(scale),
                                             "--no-delay", "--no-gain", "--block", "1024"], fs2)
inst = np.angle(y[1:] * np.conj(y[:-1])) * fs2 / (2 * np.pi)
blk = 1024
blocks = len(inst) // blk
meas = inst[: blocks * blk].reshape(blocks, blk).mean(axis=1)
t_blk = t0 + (np.arange(blocks) + 0.5) * blk / fs2 * scale
want = np.interp(t_blk, t_prof, d_prof)
# with 60x time compression the true Doppler rate is 60x higher (up to ~2.7 kHz/s), so
# holding the frequency per 1024-sample block gives up to rate*block/fs/2 of error
e = float(np.max(np.abs(meas - want)[1:-1]))
bound = 60 * 45 * blk / fs2 / 2
check("Doppler tracks the AO-73 pass profile", e < bound,
      f"{blocks} blocks, {d_prof.min():.0f}..{d_prof.max():.0f} Hz, max error {e:.2f} Hz "
      f"(bound {bound:.1f} Hz from per-block hold at 60x compression)")

# 3. fractional delay, read from the phase shift of pure tones (exact per frequency;
#    cross-correlation peak picking is biased toward whole samples). A 4-tap cubic
#    Lagrange interpolator is accurate at low frequency and degrades toward fs/2.
d_true = 1234.37
for f0, tol in ((1_000, 0.01), (10_000, 0.01), (48_000, 0.05)):
    m = np.arange(1 << 16)
    x = np.exp(1j * 2 * np.pi * f0 * m / fs).astype(np.complex64)
    y, _ = run(x, ["--const-delay-s", repr(d_true / fs), "--no-doppler"], fs)
    seg = slice(4096, len(m))  # after the delay line has filled
    # accumulate in float64: a complex64 dot product over 61k samples loses enough
    # precision to fake a 0.01-sample error at 1 kHz (checked against a float64 reference)
    ph = np.angle(np.vdot(x[seg].astype(np.complex128), y[seg].astype(np.complex128)))  # -2*pi*f0*d/fs
    frac = (-ph * fs / (2 * np.pi * f0))
    # resolve the 2*pi ambiguity with the known integer part
    period = fs / f0
    d_est = frac + period * np.round((d_true - frac) / period)
    check(f"fractional delay {d_true} samples, tone {f0 / 1e3:g} kHz", abs(d_est - d_true) < tol,
          f"estimated {d_est:.4f} samples (error {d_est - d_true:+.4f})")

# 4. path-loss gain at the start and end of the pass
fspl = np.array([float(r["fspl_db"]) for r in prof])
n = 48_000
y, _ = run(np.ones(n, dtype=np.complex64), ["--profile", PROFILE, "--t0", str(t0), "--no-doppler", "--no-delay"], fs2)
g_meas = 20 * np.log10(np.abs(y[100]))
g_want = -(np.interp(t0 + 100 / fs2, t_prof, fspl) - fspl.min())
check("path-loss gain at AOS", abs(g_meas - g_want) < 0.05, f"{g_meas:.2f} dB vs profile {g_want:.2f} dB")

# 5. AWGN at the requested SNR
x = np.exp(1j * 2 * np.pi * 1000 * np.arange(1 << 18) / fs).astype(np.complex64)
y, _ = run(x, ["--snr-ref-db", "10", "--no-doppler", "--no-delay"], fs)
noise = y - x
snr = 10 * np.log10(np.mean(np.abs(x) ** 2) / np.mean(np.abs(noise) ** 2))
check("AWGN at SNR 10 dB", abs(snr - 10) < 0.1, f"measured {snr:.2f} dB")

# 5b. the vectorised noise generator must be Gaussian and white, like the scalar one
for mode in ("simd", "scalar"):
    y, _ = run(np.full(1 << 20, 1.0, dtype=np.complex64), ["--snr-ref-db", "0", "--noise", mode,
                                                           "--no-doppler", "--no-delay"], fs)
    w = (y - 1.0).astype(np.complex128)
    re = w.real / w.real.std()
    kurt = float(np.mean(re ** 4) - 3)              # 0 for a Gaussian
    rho = float(np.abs(np.vdot(w[:-1], w[1:])) / np.vdot(w, w).real)  # lag-1 correlation
    check(f"noise ({mode}) Gaussian and white", abs(kurt) < 0.03 and rho < 0.005,
          f"excess kurtosis {kurt:+.4f}, lag-1 correlation {rho:.5f}, power {np.mean(np.abs(w) ** 2):.4f}")

# 6. CW RFI at +25 kHz, INR 10 dB
x = np.full(1 << 18, 1e-3, dtype=np.complex64)  # weak DC "signal": sets the noise level
y, _ = run(x, ["--snr-ref-db", "0", "--rfi", "cw:25000:10", "--no-doppler", "--no-delay"], fs)
f = peak_freq(y, fs)
tone = np.exp(1j * 2 * np.pi * 25000 * np.arange(len(y)) / fs)
amp = np.abs(np.vdot(tone, y)) / len(y)
# residual = noise only: remove the input and the fitted tone
resid = y - x - amp * tone * np.exp(1j * np.angle(np.vdot(tone, y)))
inr = 10 * np.log10(amp ** 2 / np.mean(np.abs(resid) ** 2))
check("CW RFI +25 kHz, INR 10 dB", abs(f - 25000) < 0.5 and abs(inr - 10) < 0.2,
      f"peak at {f:.2f} Hz, INR {inr:.2f} dB")

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
