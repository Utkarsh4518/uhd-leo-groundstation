# Week 4: C++ CHDR data plane, so UHD becomes the system under test

Date: 2026-12-09. WSL2 Ubuntu 24.04.4 on an i7-14650HX, UHD 4.11.0.0 (RelWithDebInfo), `net.core.rmem_max`/`wmem_max` = 64 MB. All numbers are 10 s `benchmark_rate` RX runs against the emulated E320 on loopback. **WSL2 numbers are indicative only** (see caveats).

## What was built
- **`gen/chdr_gen.cpp`** (~330 lines, C++17, links libuhd) generates the data plane: paced CHDR data packets from zeros or an SC16 recording, RFNoC stream flow control (it consumes UHD's STRS replies itself), and `sendmmsg()` batching (1 or 8 packets per call). Packets are built with UHD's public `uhd::rfnoc::chdr::chdr_header` / `strs_payload` types. It prints per-packet stage times on exit. Build: `bash scripts/build_gen.sh`.
- **The simulator hands streams to it.** With `GS_SIM_DATA_PLANE=cpp`, the Python simulator still does discovery, management and control, but when UHD starts an RX stream it launches `chdr_gen` with that stream's parameters (destination, EPID, payload size, rate, flow-control window, timestamp, recording) and stops it when the stream stops (`ExternalOutputStream` in `chdr_stream.py`).
- **Socket routing:** both processes bind UDP port 49153 with `SO_REUSEPORT`. The generator's socket is `connect()`ed to UHD's data socket. The kernel delivers datagrams from that peer to the connected socket in preference, so UHD's STRS go straight to C++ and all control traffic still reaches Python. UHD sees one device address, exactly as before.

## Correctness
- **Satellite decode through the C++ data plane:** 41 of 41 frames byte-identical to the frames decoded from the original recordings (AO-73 3/3, AU02 6/6, GOMX-1 5/5, TY-2 27/27; `scripts/week4_decode_check.sh`).
- **Loss-free:** 0 dropped samples, 0 overruns, 0 sequence errors in all 72 sweep runs, 10–61.44 Msps.
- **Bug found while building it:** the first version stalled after ~378 packets. UHD's flow-control counts use the *padded* packet size: CHDR pads each packet to a whole 64-bit word, so the 1484 B payload + 8 B header = 1492 B goes on the wire as 1496 B. The generator counted 1492, so UHD's acknowledged count ran 4 B/packet ahead, and the *unsigned* in-flight computation wrapped to "window full" once the gap passed a packet. Fixed by padding datagrams like UHD's own packet writer and making the window math signed.

## Results
![Highest lossless rate by data plane](../results/week4/plots/ceiling.svg)

| Data plane | Highest lossless rate | Limit |
|---|---|---|
| Python simulator, stock | 8.0 Msps (ceiling 8.5) | one core: gevent greenlet hand-off per packet (week 3) |
| Python simulator, direct send | 10.0 Msps (ceiling 10.8) | Python per-packet work |
| **C++ chdr_gen** | **61.44 Msps** | **none found: 61.44 Msps is the E320's maximum sample rate** |

### UHD's receive cost (`results/week4/rate_cpp.csv`, mean of 3 runs, CPU = % of one core)
| Requested (Msps) | Received (Msps) | UHD CPU, batch 1 | UHD CPU, batch 8 | Sim+generator CPU, batch 1 | batch 8 | Losses |
|---|---|---|---|---|---|---|
| 10 | 9.97 | 35% (29–40) | 26% (22–28) | 37% | 19% | 0 |
| 20 | 19.91 | 38% (33–41) | 36% (30–40) | 41% | 36% | 0 |
| 30.72 | 30.63 | 44% (40–46) | 36% (20–44) | 49% | 34% | 0 |
| 40 | 39.87 | 50% (42–54) | 22% (20–24) | 58% | 24% | 0 |
| 50 | 49.92 | 56% (49–60) | 23% (18–25) | 62% | 24% | 0 |
| 61.44 | 61.24 | 62% (53–68) | 29% (28–30) | 71% | 32% | 0 |

"UHD CPU" is the whole `benchmark_rate` process (UHD's I/O and streamer threads plus the benchmark's recv loop). "Received" includes ~0.1 s of start-up per 10 s run.

![UHD CPU vs rate](../results/week4/plots/uhd_cpu.svg)

> **Correction (week 5):** the "halves UHD's cost" finding below was wrong. In this sweep every batch-1 run came before every batch-8 run, so the difference was confounded with time. Interleaved, repeated `perf stat` runs in week 5 measure **1.88 vs 1.62 µs per packet (−14%)**, and it is not caused by fewer wake-ups. See [week 5](week5.md#3-correction-to-week-4-sender-batching-saves-14-not-2). The original text is kept below for the record.

~~**Finding: how packets arrive halves UHD's cost.** At 61.44 Msps (166 k packets/s) UHD spends **3.76 µs of CPU per packet** when the sender emits one packet per `sendmmsg()`, and **1.74 µs** when it emits bursts of 8.~~ The data and the rate were identical. Week-4 hypothesis: with bursts, each blocking receive finds several datagrams already queued, so UHD pays the sleep/wake-up once per burst instead of once per packet. Week 5 rejected that: the receive thread's context switches barely change with batching.

**Sample conversion is not the cost:** fc32 (convert to float) vs sc16 (copy) output: 20.7% vs 20.8% at 30.72 Msps, 26.4% vs 26.8% at 61.44 Msps (batch 8, 3 runs each). UHD's SIMD converter is cheap next to per-packet overhead.

**Buffers don't matter at this rate:** `num_recv_frames` 32/512 × `recv_buff_size` 0.2/2.5/16.8 MB at 61.44 Msps: 12 runs, 61.35–61.37 Msps, 0 losses.

**Generator cost** at 61.44 Msps (µs per packet): batch 1: send 3.42, flow control 0.48, idle 1.93; batch 8: send 1.64, flow control 0.10, idle 4.28. It is not the bottleneck: it idles even at the maximum rate.

## Caveats and open points
- **UHD never dropped in the sweeps.** In an earlier probe (batch 1, 61.44 Msps, kernel buffer limit still at the 208 KB default after a WSL restart) one of two runs lost 2 packets. With the limit raised it never happened again (0 in 51 runs at 61.44 Msps). The E320's 61.44 Msps cap is the limit of this setup, not UHD.
- **Ways to load UHD harder** (it uses ≤ 30% of a core at the E320's maximum with batched arrivals): (a) a second simultaneous RX channel, which the simulator cannot do (one stream endpoint, one shared stream spec); (b) a simulated 10 GbE link with 8 KB frames (fewer, bigger packets, which tests per-byte cost); (c) several UHD sessions/devices at once; (d) pinning UHD to an E-core.
- **Noise:** batch-8 CPU is non-monotonic (36% at 20–30.72 Msps with a 20–44% spread, 22% at 40–50 Msps). Likely Windows moving the VM's vCPUs between P- and E-cores, or frequency scaling. The native-Linux rerun with pinned cores should settle it.
- **Kernel buffer limit** resets on every WSL restart. `sudo sysctl -w net.core.rmem_max=67108864 net.core.wmem_max=67108864` restores it (`scripts/week4_sweeps.sh` refuses to run without it).

## Reproduce
```
bash ~/groundstation/scripts/build_gen.sh
bash ~/groundstation/scripts/week4_decode_check.sh 20     # satellite frames through the C++ data plane
bash ~/groundstation/scripts/week4_sweeps.sh             # ~20 min
python3 ~/groundstation/tools/week4_tables.py && bash ~/groundstation/scripts/week4_plots.sh
```
