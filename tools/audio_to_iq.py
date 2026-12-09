#!/usr/bin/env python3
"""Turn a demodulated satellite recording (real 48 kHz audio WAV) back into
complex baseband IQ, so the whole receive chain (USRP -> UHD -> demodulator)
has real RF-like work to do.

Modes
  fm   FSK/AFSK satellites. The audio *is* the FM discriminator output, so
       FM-modulating it again gives the IQ a narrowband FM receiver would
       have seen. The peak audio level is mapped to +/- deviation Hz.
  ssb  BPSK/SSB satellites (e.g. FUNcube). The audio is USB-demodulated, so
       its analytic signal (Hilbert transform) is the IQ; shifting it by
       -f_carrier puts the carrier at 0 Hz.

The IQ is then upsampled by an integer factor (the simulated E320 cannot run
as slow as 48 kSps) and written as complex64 (interleaved float32 I,Q), the
format of gr_satellites --rawfile --iq.

Usage:
  audio_to_iq.py in.wav out.cf32 --mode fm --deviation 3000 --upsample 10
  audio_to_iq.py in.wav out.cf32 --mode ssb --f-carrier 1500 --upsample 10
"""
import argparse
import json
import wave

import numpy as np


def read_wav_mono(path):
    with wave.open(path, "rb") as w:
        assert w.getnchannels() == 1, "expected mono WAV"
        assert w.getsampwidth() == 2, "expected 16-bit WAV"
        fs = w.getframerate()
        x = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float64)
    return fs, x / 32768.0


def analytic(x):
    """Analytic signal via FFT (numpy-only Hilbert transform)."""
    n = len(x)
    spec = np.fft.fft(x)
    h = np.zeros(n)
    h[0] = 1
    if n % 2 == 0:
        h[n // 2] = 1
        h[1 : n // 2] = 2
    else:
        h[1 : (n + 1) // 2] = 2
    return np.fft.ifft(spec * h)


def fft_upsample(z, factor):
    """Band-limited integer upsampling of a complex signal by zero-padding
    its spectrum (exact for a periodic signal; fine for short clips)."""
    n = len(z)
    spec = np.fft.fft(z)
    out = np.zeros(n * factor, dtype=complex)
    half = n // 2
    out[:half] = spec[:half]
    out[-(n - half) :] = spec[half:]
    return np.fft.ifft(out) * factor


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("wav")
    p.add_argument("out")
    p.add_argument("--mode", choices=["fm", "ssb"], required=True)
    p.add_argument("--deviation", type=float, default=3000.0, help="FM peak deviation, Hz")
    p.add_argument("--f-carrier", type=float, default=1500.0, help="SSB audio carrier, Hz")
    p.add_argument("--upsample", type=int, default=10)
    p.add_argument("--snr-db", type=float, default=30.0, help="add complex white noise (in-band at output rate)")
    p.add_argument("--seed", type=int, default=1)
    a = p.parse_args()

    fs, x = read_wav_mono(a.wav)
    x = x - np.mean(x)
    t = np.arange(len(x)) / fs
    if a.mode == "fm":
        x = x / np.max(np.abs(x))
        phase = 2 * np.pi * a.deviation * np.cumsum(x) / fs
        z = np.exp(1j * phase)
    else:
        z = analytic(x) * np.exp(-2j * np.pi * a.f_carrier * t)
        z = z / np.sqrt(np.mean(np.abs(z) ** 2))

    z = fft_upsample(z, a.upsample)
    fs_out = fs * a.upsample
    rng = np.random.default_rng(a.seed)
    p_sig = np.mean(np.abs(z) ** 2)
    p_noise = p_sig / 10 ** (a.snr_db / 10)
    z = z + np.sqrt(p_noise / 2) * (rng.standard_normal(len(z)) + 1j * rng.standard_normal(len(z)))
    z = z / np.max(np.abs(z)) * 0.7  # leave headroom for sc16 conversion

    z.astype(np.complex64).tofile(a.out)
    meta = {"source": a.wav, "mode": a.mode, "samp_rate": fs_out, "num_samples": len(z),
            "duration_s": len(z) / fs_out, "deviation_hz": a.deviation if a.mode == "fm" else None,
            "f_carrier_hz": a.f_carrier if a.mode == "ssb" else None, "snr_db": a.snr_db}
    with open(a.out + ".json", "w") as f:
        json.dump(meta, f, indent=2)
    print(json.dumps(meta))


if __name__ == "__main__":
    main()
