"""Simulator SampleSource that plays an IQ recording into the simulated USRP.

Loaded by the MPM simulator through the config file:
    [sample.source]
    class = RecordingSource
    import_path = $GS_ROOT/sim/recording_source.py
    path = $GS_ROOT/data/iq/au02.cf32
    gap_s = 1.0          # noise-only gap between repeats (seconds)
    swap_iq = False      # see wire-order note below

The recording is complex64 (cf32) at the *same* rate UHD streams at (the
simulator has no resampler: set --rate in the receiver to the file's rate).

Wire order: the payload is int16 [I, Q] per sample (little-endian). Measured
with tools/iq_order_check.py: a +50 kHz tone packed [Q, I] came out of UHD at
-50 kHz (spectrum mirrored), packed [I, Q] it comes out at +50 kHz.
swap_iq = True restores the mirrored [Q, I] packing (only for experiments).
"""
import json
import os

import numpy as np

FULL_SCALE = 32767


class RecordingSource:
    def __init__(self, path, gap_s="1.0", swap_iq="False", noise_rms="0.002", samp_rate=None, log=None):
        z = np.fromfile(path, dtype=np.complex64)
        if samp_rate is None:
            meta_path = path + ".json"
            samp_rate = json.load(open(meta_path))["samp_rate"] if os.path.exists(meta_path) else 480e3
        samp_rate = float(samp_rate)
        rng = np.random.default_rng(0)
        n_gap = int(float(gap_s) * samp_rate)
        noise = float(noise_rms) * (rng.standard_normal(n_gap) + 1j * rng.standard_normal(n_gap))
        z = np.concatenate([z, noise.astype(np.complex64)])

        iq = np.empty(2 * len(z), dtype="<i2")
        i = np.clip(np.round(z.real * FULL_SCALE), -FULL_SCALE, FULL_SCALE).astype("<i2")
        q = np.clip(np.round(z.imag * FULL_SCALE), -FULL_SCALE, FULL_SCALE).astype("<i2")
        if str(swap_iq) == "True":
            iq[0::2], iq[1::2] = q, i
        else:
            iq[0::2], iq[1::2] = i, q  # verified end to end, see module docstring
        self.buf = iq.tobytes()
        self.pos = 0

    def fill_packet(self, packet, payload_size):
        """Return exactly payload_size bytes, looping over the recording."""
        out = bytearray()
        while len(out) < payload_size:
            take = min(payload_size - len(out), len(self.buf) - self.pos)
            out += self.buf[self.pos : self.pos + take]
            self.pos = (self.pos + take) % len(self.buf)
        packet.set_payload_bytes(bytes(out))
        return packet

    def close(self):
        pass
