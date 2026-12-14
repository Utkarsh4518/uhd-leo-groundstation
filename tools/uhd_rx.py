#!/usr/bin/env python3
"""Receive IQ from a (simulated) USRP with the UHD 4.11 Python API and send it
to a file and/or gr_satellites over UDP.

  uhd_rx.py --rate 480e3 --duration 20 --file /tmp/rx.cf32
  uhd_rx.py --rate 480e3 --udp 127.0.0.1:7355 --udp-decim 10
      # -> gr_satellites --udp --udp_raw --udp_ipv4_only --iq --samp_rate 48e3

Samples are complex64 (fc32) on the host; the wire format is sc16.
UDP datagrams carry 184 samples (1472 bytes) so they fit one Ethernet MTU,
matching GNU Radio's UDP Source default payload size.
"""
import argparse
import signal
import socket
import sys
import time

import numpy as np
import uhd

UDP_SAMPS = 184  # 184 * 8 B = 1472 B


class Decimator:
    """Streaming low-pass FIR + keep-every-Nth (a minimal host-side DDC).

    Windowed-sinc, cutoff at 0.8 x the output Nyquist frequency. Keeps the
    last len(taps)-1 input samples so filtering is seamless across recv()
    calls. Output phase is tracked so decimation is exact across calls too.
    """

    def __init__(self, factor, num_taps=None):
        self.m = factor
        n = num_taps or 16 * factor + 1
        k = np.arange(n) - (n - 1) / 2
        cutoff = 0.8 / factor / 2  # cycles/sample
        h = 2 * cutoff * np.sinc(2 * cutoff * k) * np.blackman(n)
        self.taps = (h / h.sum()).astype(np.float32)
        self.hist = np.zeros(n - 1, dtype=np.complex64)
        self.phase = 0  # index of next kept sample within the filtered block

    def process(self, x):
        buf = np.concatenate([self.hist, x])
        y = np.convolve(buf, self.taps, mode="valid")  # len == len(x)
        self.hist = buf[-(len(self.taps) - 1) :]
        out = y[self.phase :: self.m]
        self.phase = (self.phase - len(y)) % self.m
        return out.astype(np.complex64)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--args", default="type=e3xx,addr=127.0.0.1")
    p.add_argument("--rate", type=float, default=480e3)
    p.add_argument("--freq", type=float, default=437e6, help="nominal RF centre (cosmetic in the simulator)")
    p.add_argument("--duration", type=float, default=0, help="seconds, 0 = until Ctrl-C")
    p.add_argument("--file")
    p.add_argument("--udp", help="host:port")
    p.add_argument("--udp-decim", type=int, default=1,
                   help="low-pass + decimate before UDP (the file always gets the full rate)")
    a = p.parse_args()

    usrp = uhd.usrp.MultiUSRP(a.args)
    usrp.set_rx_rate(a.rate, 0)
    usrp.set_rx_freq(uhd.types.TuneRequest(a.freq), 0)
    actual = usrp.get_rx_rate(0)
    print(f"[uhd_rx] requested {a.rate:.0f} Sps, got {actual:.0f} Sps", file=sys.stderr)

    st_args = uhd.usrp.StreamArgs("fc32", "sc16")
    st_args.channels = [0]
    rx = usrp.get_rx_stream(st_args)
    spp = rx.get_max_num_samps()
    buf = np.zeros((1, spp), dtype=np.complex64)
    md = uhd.types.RXMetadata()

    fout = open(a.file, "wb") if a.file else None
    sock = dest = None
    if a.udp:
        host, port = a.udp.rsplit(":", 1)
        dest = (host, int(port))
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    decim = Decimator(a.udp_decim) if a.udp_decim > 1 else None
    pending = np.zeros(0, dtype=np.complex64)

    stop = False

    def on_sigint(*_):
        nonlocal stop
        stop = True

    signal.signal(signal.SIGINT, on_sigint)

    cmd = uhd.types.StreamCMD(uhd.types.StreamMode.start_cont)
    cmd.stream_now = True
    rx.issue_stream_cmd(cmd)

    total = overflows = errors = 0
    t0 = time.monotonic()  # not time.time(): the WSL wall clock can step
    while not stop and (a.duration <= 0 or time.monotonic() - t0 < a.duration):
        n = rx.recv(buf, md, 1.0)
        if md.error_code == uhd.types.RXMetadataErrorCode.overflow:
            overflows += 1
            continue
        if md.error_code not in (uhd.types.RXMetadataErrorCode.none,):
            errors += 1
            print(f"[uhd_rx] {md.strerror()}", file=sys.stderr)
            continue
        samples = buf[0, :n]
        total += n
        if fout:
            samples.tofile(fout)
        if sock:
            pending = np.concatenate([pending, decim.process(samples) if decim else samples])
            while len(pending) >= UDP_SAMPS:
                sock.sendto(pending[:UDP_SAMPS].tobytes(), dest)
                pending = pending[UDP_SAMPS:]

    rx.issue_stream_cmd(uhd.types.StreamCMD(uhd.types.StreamMode.stop_cont))
    elapsed = time.monotonic() - t0
    print(f"[uhd_rx] {total} samples in {elapsed:.1f} s = {total / elapsed / 1e3:.1f} kSps "
          f"(asked {actual / 1e3:.1f}); overflows {overflows}, errors {errors}", file=sys.stderr)
    if fout:
        fout.close()


if __name__ == "__main__":
    main()
