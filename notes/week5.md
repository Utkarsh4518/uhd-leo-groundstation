# Week 5: profiling UHD's receive path

Date: 2026-12-09. WSL2 Ubuntu 24.04.4 (kernel 6.6.87.2-microsoft) on an i7-14650HX, UHD 4.11.0.0 (RelWithDebInfo), C++ data plane (`gen/chdr_gen`), `benchmark_rate` RX at 61.44 Msps (the E320's maximum; 166 k packets/s, 371 samples each). `perf` 6.8 (`linux-tools-generic`) with `perf_event_paranoid=-1`.

WSL2 has no hardware PMU: `/sys/bus/event_source/devices` lists only software/tracepoint/kprobe/uprobe sources, so there are no cycles, instructions or cache misses. Profiles use the software `cpu-clock` at 997 Hz with DWARF unwinding (UHD has no frame pointers). Hardware counters need native Linux.

Tools: `scripts/profile_rx.sh` (perf stat + perf record on a live benchmark), `tools/flamegraph.py` (dependency-free folding + SVG), `tools/rx_breakdown.py` (per-stage share of the receive thread), `scripts/ctrl_cost.sh` / `tools/ctrl_bench.py` (idle cost and control round trips).

## 1. Anatomy of the receive path (61.44 Msps)
![Flame graph of UHD RX at 61.44 Msps](../results/week5/plots/flame_rx_61msps.svg)

Receive thread (`bmark_rx_stream`), share of its samples, simulator flow-control fixed (section 4):

| Stage | Share |
|---|---|
| inside any syscall | ~57-59% |
| `recv()` | ~46% |
| kernel UDP/socket receive code | ~31% |
| copy to user space (`copyout`) | ~11-14% |
| waiting in `poll()` | ~17-19% |
| sc16 -> fc32 conversion (SIMD) | ~5% |
| CHDR header parsing | ~4% |
| sending flow-control status (STRS) | ~4.5% |

These are the two `fcfreq_uhd` runs, and the stages overlap (`copyout` is inside `recv()`). Correction: the `recv()`, kernel, copy and `poll()` rows first showed values from runs made before the flow-control fix (about 38%, 25%, 10% and 9-13%).

UHD's receive cost is the kernel's per-packet UDP path, not sample conversion. That matches week 4's fc32 ≈ sc16 result. UHD's recv strategy (`udp_common.hpp: recv_udp_packet`): try `recv(MSG_DONTWAIT)`; if empty, `poll()` then `recv()`.

## 2. The bottleneck: the control endpoint's idle poll loop
The first profile showed 21% of UHD's samples in `uhd_ctrl_ep0001`, a thread that moves no data. In `chdr_ctrl_endpoint.cpp: recv_worker()`, when no control packet is waiting it calls `std::this_thread::sleep_for(1 ns)` and polls again (the comment explains this is meant to avoid "railing a CPU core"). Linux cannot sleep 1 ns: each call is a full timer sleep plus wake-up (~60 µs with the default 50 µs timer slack). So the thread wakes ~17,000 times/s whether or not anything is streaming.

Idle cost (device open, nothing streaming), mean of 2 interleaved rounds:

| Control poll | Idle CPU (% of a core) | Wake-ups/s | Device open | Register read median | p99 |
|---|---|---|---|---|---|
| stock (`sleep_for(1 ns)`) | 5.4% | 16,550 | 0.67 s | 148 µs | 263-568 µs |
| sleep 100 µs | 2.3% | 6,220 (-62%) | 0.65 s | 162 µs (+14 µs) | 325-333 µs |
| sleep 500 µs | 1.3% | 1,660 | 0.83 s | 581 µs | 729-758 µs |
| sleep 2000 µs | 0.4% | 500 | 1.44 s | 2,067 µs | 2,256-2,276 µs |

Register reads (`peek32`, 2000 per run) go out as CHDR control packets, and their replies come back through this same thread. So above ~100 µs, the latency grows one for one with the sleep. 100 µs is a good compromise: 62% fewer wake-ups and less than half the idle CPU for 14 µs more per control round trip.

While streaming (61.44 Msps, per-thread `perf stat`): the control thread drops from 5.2-5.9% to 2.1-2.5% of a core. That is -18% of UHD's total CPU (31.2% -> 25.6% at batch 1, 26.9% -> 22.0% at batch 8), with 0 losses in all runs.

Blocking instead of sleeping does not work. Waiting in `poll()` for the next control packet (`get_recv_buff(T ms)` instead of `get_recv_buff(0)` + sleep) would remove the wake-ups with no latency cost. It hangs device initialisation (at the radio's CODEC loopback test, a burst of register reads). The control link is shared with the management client through `inline_io_service`'s receive mux, which has no locking. A thread parked inside the link races the other user, and packets land in the wrong queue. The source has `// FIXME Move lock back once have threaded_io_service`; the proper fix needs that thread-safe I/O service.

Patch: `patches/0002-uhd-host-ctrl-endpoint-poll-sleep.patch` (env `UHD_CTRL_POLL_SLEEP_US`; unset = stock).

## 3. Correction to week 4: sender batching saves ~14%, not 2×
Interleaved runs (batch 1, 8, 1, 8), perf stat over 5 s, stock control poll:

| 61.44 Msps | UHD CPU | µs / packet | Context switches / packet |
|---|---|---|---|
| batch 1 | 31.2% (32.1, 30.2) | 1.88 | 0.17 |
| batch 8 | 26.9% (27.0, 26.7) | 1.62 | 0.16 |
| batch 1 + 100 µs poll | 25.6% | 1.54 | 0.12 |
| batch 8 + 100 µs poll | 22.0% | 1.33 | 0.10 |

Week 4 reported 3.76 vs 1.74 µs/packet (2.2×). In that sweep every batch-1 run came before every batch-8 run, so the difference was confounded with time (thermal state, background load, Windows scheduling of the VM). The 2x claim was wrong; the interleaved measurement is 14%.

Where the 14% comes from: the receive thread's own context switches barely change (most of the 0.17/packet is the control thread's 17 k/s). So it is not fewer wake-ups. About 30% of the saving is less `poll()` time; the rest is spread evenly over the kernel UDP path, the copy and the header parsing. That pattern fits better cache/branch locality when packets are handled back to back, which needs hardware counters (native Linux) to confirm.

## 4. Simulator bug #7: flow-control status 7.5× too often
The flame graph showed 16-21% of the receive thread sending (`chdr_rx_data_xport::_send_fc_response() -> send_strs()`): UHD's flow-control status (STRS) replies, one per 7.0 data packets. Changing `num_recv_frames` (512/1024/2048) changed nothing. The cause: UHD writes the reporting frequency it wants into the stream endpoint (`REG_OSTRM_FC_FREQ_*`, 1/32 of its receive buffer = 78,125 B with 2.5 MB), but the simulator dropped those writes (`pass  # TODO`) and hard-coded 10 KB / 10 packets in its STRC INIT.

After fixing it to pass UHD's values on (`GS_SIM_STOCK_FC_FREQ=1` restores the old behaviour for A/B):

| STRS frequency | One STRS per | STRS share of receive thread | Receive-thread samples |
|---|---|---|---|
| simulator hard-coded 10 KB | 7.0 packets | 20.7%, 16.9% | 2068, 1821 |
| UHD's request (78 KB) | 53.0 packets | 4.3%, 4.7% | 1646, 1604 (-16%) |

Whole-process CPU moved only -2%, inside the run-to-run noise. Without this, "UHD spends ~19% of its receive thread on flow control" would have been reported as a UHD finding; it was the simulator. Also, the week-4 and section-3 numbers were measured with the hard-coded rate, so their absolute UHD CPU is somewhat inflated. Their comparisons hold because both sides had the same rate, and the control-thread result (section 2) is a separate thread.

## Caveats
- WSL2: software-clock sampling only, VM scheduled by Windows, run-to-run noise ±2-3% of a core. Every comparison here is interleaved and repeated.
- Loopback inflates send costs (sending also runs the receiving side's kernel path inline).
- Syscall counts per packet were not collected: tracefs event files stay root-only after the remount, and the context-switch data answered the question instead.

## Reproduce
```
sudo bash scripts/enable_profiling.sh                       # once per WSL boot
bash scripts/profile_rx.sh 1 fc32 61.44e6 mytag && bash scripts/flame.sh results/week5/mytag "title"
bash scripts/ctrl_ab.sh                                     # idle cost + control latency, 4 settings x 2
bash scripts/week5_profiles.sh 100                           # batch 1/8 x stock/100 us poll x 2
bash scripts/week5_fcfix.sh                                  # STRS frequency A/B
cp results/week5/fcfreq_uhd_r1/flame.svg results/week5/plots/flame_rx_61msps.svg   # the graph shown above
```
