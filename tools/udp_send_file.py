#!/usr/bin/env python3
"""Send a cf32 file over UDP in 1472-byte datagrams, paced at --rate Sps
(debug helper: tests the gr_satellites UDP input without UHD)."""
import argparse
import socket
import time

import numpy as np

p = argparse.ArgumentParser()
p.add_argument("path")
p.add_argument("--rate", type=float, default=480e3)
p.add_argument("--dest", default="127.0.0.1:7355")
p.add_argument("--repeat", type=int, default=1)
a = p.parse_args()
host, port = a.dest.rsplit(":", 1)
z = np.fromfile(a.path, dtype=np.complex64)
sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
chunk = 184
t0 = time.time()
sent = 0
for _ in range(a.repeat):
    for i in range(0, len(z) - chunk + 1, chunk):
        sock.sendto(z[i : i + chunk].tobytes(), (host, int(port)))
        sent += chunk
        lag = sent / a.rate - (time.time() - t0)
        if lag > 0:
            time.sleep(lag)
print(f"sent {sent} samples in {time.time() - t0:.1f} s")
