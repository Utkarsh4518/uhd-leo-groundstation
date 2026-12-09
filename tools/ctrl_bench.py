#!/usr/bin/env python3
"""Measure UHD's control-endpoint cost against the simulator.

  ctrl_bench.py idle 10        open the device, stream nothing, sleep 10 s
                               (profile the process meanwhile; prints READY <pid>)
  ctrl_bench.py peek 2000      time 2000 register reads on the radio block
                               (each goes out as a CHDR control packet and its
                               reply comes back through chdr_ctrl_endpoint's
                               recv_worker thread, the polling loop under test)
"""
import json
import os
import statistics
import sys
import time

import uhd

ARGS = "type=e3xx,addr=127.0.0.1"


def main():
    mode, n = sys.argv[1], float(sys.argv[2])
    t0 = time.perf_counter()
    graph = uhd.rfnoc.RfnocGraph(ARGS)
    t_open = time.perf_counter() - t0
    if mode == "idle":
        print(f"READY {os.getpid()} open_s={t_open:.2f}", flush=True)
        time.sleep(n)
        return
    radio = graph.get_block("0/Radio#0")
    reg = 0x0  # compat/ID register of the block: a plain read
    lat = []
    for _ in range(int(n)):
        t = time.perf_counter()
        radio.peek32(reg)
        lat.append((time.perf_counter() - t) * 1e6)
    lat.sort()
    print(json.dumps({"open_s": round(t_open, 2), "peeks": len(lat),
                      "median_us": round(statistics.median(lat), 1),
                      "p90_us": round(lat[int(0.9 * len(lat))], 1),
                      "p99_us": round(lat[int(0.99 * len(lat))], 1),
                      "mean_us": round(statistics.mean(lat), 1)}))


if __name__ == "__main__":
    main()
