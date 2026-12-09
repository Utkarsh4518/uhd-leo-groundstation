# Week 3: measurement harness and baseline

Date: 2026-12-07. WSL2 Ubuntu 24.04.4 on an i7-14650HX, UHD 4.11.0.0 (RelWithDebInfo), MPM simulator (emulated E320) on loopback. `net.core.rmem_max`/`wmem_max` = 64 MB. All numbers are 10 s `benchmark_rate` RX runs, mean of 2, with a fresh simulator per run. **WSL2 numbers are indicative only**: the VM is scheduled by Windows, so final figures need the native-Linux rerun in week 4.

Harness: `tools/sweep.py` (rate × `recv_frame_size` × `num_recv_frames` × `recv_buff_size` × simulator send path). Per run it records requested vs received rate, drops/overruns/sequence errors, the simulator's packet size and flow-control window, CPU of the simulator and of UHD (whole process and busiest thread), per-core load, and the simulator's per-packet stage timers. Rerun everything: `bash scripts/week3_sweeps.sh` (~35 min), then `bash scripts/week3_plots.sh`.

## Headline
**The simulator, not UHD, is the bottleneck: it tops out at 8.5 Msps** on one core, while UHD uses only ~18% of a core to receive it, with zero losses anywhere. The cause is specific: MPM runs under `gevent.monkey.patch_all()`, so the simulator's "threads" are greenlets on **one OS thread**, and every data packet is handed from the generator greenlet to the socket greenlet through gevent's event hub. That handoff costs **31.9 µs of the 43.5 µs per packet**. Letting the generator send directly (one flag, same socket) raises the ceiling to **10.8 Msps (+27%)** and cuts simulator CPU at 8 Msps from 92% to 69%.

![Received vs requested rate](../results/week3/plots/rate.svg)
![Per-packet stage times](../results/week3/plots/stages.svg)

## Results
### Throughput and CPU vs requested rate (`results/week3/rate_sendpath.csv`)
| Requested (Msps) | Stock: received | Stock: sim CPU | Direct: received | Direct: sim CPU | UHD CPU (stock / direct) | Losses |
|---|---|---|---|---|---|---|
| 1 | 1.00 | 17% | 1.00 | 12% | 9% / 9% | 0 |
| 2 | 2.00 | 28% | 2.00 | 20% | 10% / 10% | 0 |
| 4 | 4.00 | 52% | 4.00 | 36% | 13% / 13% | 0 |
| 6 | 6.01 | 91% | 6.01 | 53% | 17% / 15% | 0 |
| 8 | 7.98 | 92% | 7.98 | 69% | 18% / 18% | 0 |
| 10 | 8.50 | 92% | 9.98 | 88% | 18% / 20% | 0 |
| 12 | 8.54 | 92% | 10.59 (1 run failed to start) | 91% | 18% / 21% | 0 |
| 16 | 8.53 | 93% | 10.76 | 92% | 17% / 22% | 0 |
| 20 | 8.47 | 92% | 10.82 | 93% | 18% / 21% | 0 |
| 30.72 | 8.49 | 91% | 10.78 | 92% | 18% / 21% | 0 |

CPU is % of one core. "Losses" = dropped samples + overruns + sequence errors, summed over both paths and both runs.

![Simulator CPU](../results/week3/plots/cpu.svg)

### Where the simulator's time goes, µs per packet at 30.72 Msps requested
| Send path | build packet | fill payload | serialize | pacing sleep | flow-control wait | send / hand-off | total |
|---|---|---|---|---|---|---|---|
| stock (queue) | 0.9 | 0.9 | 6.8 | 0.2 | 2.8 | **31.9** | 43.5 µs |
| direct | 2.1 | 1.6 | 7.2 | 0.4 | 10.1 | **12.4** | 33.9 µs |

1484 B payload = 371 samples per packet, so 43.5 µs/packet ≈ 8.5 Msps and 33.9 µs ≈ 10.9 Msps: the stage timers predict the measured ceilings. With direct send, the flow-control stage grows (2.8 → 10.1 µs) because the work the socket greenlet used to do now runs there, during the yield every 8 packets.

### Host-side buffering just below the ceiling (8 Msps, `results/week3/buffers.csv`)
| num_recv_frames \ recv_buff_size | 0.21 MB | 2.5 MB | 17 MB |
|---|---|---|---|
| 16 – 512 (5 values) | 7.98 Msps, 0 lost | 7.98 Msps, 0 lost | 7.98 Msps, 0 lost |

There is no effect anywhere in the grid: at ≤ 8 Msps on loopback, UHD's receive side has plenty of headroom, so its buffers never fill.

### recv_frame_size has no effect (`results/week3/frame_size.csv`)
1472 / 2000 / 4000 / 8000 B all gave 8.1–8.6 Msps (stock) and 10.2–10.8 Msps (direct), because the payload stayed at 1456–1484 B. UHD's MPMD UDP link treats this link as 1 GbE and caps data frames at `MPMD_1GE_DATA_FRAME_MAX_SIZE = 1500` (`host/lib/usrp/mpmd/mpmd_link_if_ctrl_udp.cpp`), whatever `recv_frame_size` asks for. Testing jumbo frames needs the simulator to advertise a 10 GbE link (cap 8016 B). That is a week-4 option, and it would cut per-packet overhead about 5×.

![Frame size](../results/week3/plots/frames.svg)

## Simulator bugs found this week (patched, in `patches/0001-mpm-sim-uhd-4.11-rfnoc2.patch`)
5. **A large socket buffer froze the stream.** UHD's flow-control status messages (STRS) go into a 100-slot queue that was only drained when the send window was full. With UHD's default 2.5 MB buffer (≈1700-packet window), the 101st STRS raised `queue.Full` in the socket thread and killed it. Every run then delivered the same ~260 k samples whatever the requested rate, then stalled. Fix: drain STRS every iteration; on overflow drop the oldest (the counts are cumulative).
6. **Late STRS after stream end** hit `None.queue_packet` and killed the socket thread (and all control traffic with it). Fix: ignore it.

Bugs 1–4 are in `notes/week1-2.md`.

## Caveats
- **Direct send is an experiment, not a fix.** 4 of 26 direct runs above the ceiling never started streaming (0 samples, simulator at 100%). The generator greenlet still starves the control greenlet at start-up sometimes. The stock path never failed. Week 4 replaces the Python data plane with C++ anyway.
- **WSL2:** CPU percentages come from `/proc` inside the VM; P/E-core placement is invisible to us here.
- **Early runs are superseded.** `rate.csv` (stock path, run before fix 5) shows the 0.026 Msps stall with a 2.5 MB buffer, kept as evidence of the bug; `rate_untuned.csv` is a partial run that was interrupted when the buffer limit changed mid-sweep.

## Implications for week 4
1. A C++ CHDR generator removes both the greenlet handoff and the ~10 µs of Python work per packet. It is the only way to get UHD, not the simulator, to drop packets.
2. Advertise a 10 GbE link (8016 B frames) to test the per-packet vs per-byte cost on the UHD side.
3. UHD receive cost so far: ~9% of a core at 1 Msps, rising to ~21% at 10.8 Msps (fc32 output). Linear extrapolation puts saturation of one core somewhere around 50 Msps, a guess to test.
