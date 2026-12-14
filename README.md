# Hardware-free LEO ground station + UHD receive-path profiling

Real cubesat telemetry decoded through an **emulated Ettus USRP**, with no radio hardware: satellite recordings → UHD 4.11 MPM simulator (emulated E320) → CHDR over UDP → **UHD 4.11** → gr-satellites. The same rig then measures **where UHD's receive path spends its time**, after replacing the simulator's Python data plane with a C++ CHDR generator so that UHD, not the emulator, is the system under test.

```mermaid
flowchart LR
  R["Satellite recording<br/>(AO-73, AU02, GOMX-1, TY-2)"] --> IQ["audio_to_iq.py<br/>complex baseband, 480 kSps"]
  IQ --> SIM
  subgraph SIM["Emulated USRP E320 (patched UHD 4.11 MPM simulator)"]
    CTRL["Python: discovery, mgmt, control"]
    GEN["C++ chdr_gen: CHDR data + flow control"]
  end
  SIM -- "CHDR / UDP :49153" --> UHD["UHD 4.11<br/>(benchmark_rate or uhd_rx.py)"]
  UHD --> DDC["FIR + decimate ÷10"] -- "UDP cf32" --> GRS["gr-satellites --iq"] --> F["Telemetry frames"]
```

**Simulator:** open [`viz/leo_pass_sim.html`](viz/leo_pass_sim.html) in a browser (download it first) to replay both passes: waterfall, sky plot, decoded packets and an interfering tone. Rebuild with `python3 tools/build_sim.py`.

## Results (WSL2 on an i7-14650HX; indicative, native-Linux rerun planned)
| | |
|---|---|
| Live decode through the emulated USRP | **68/68** frames byte-identical to the original recordings (Python data plane), **41/41** with the C++ data plane |
| Stock simulator ceiling | **8.5 Msps**: one core; MPM runs under gevent, and each packet's greenlet hand-off costs 31.9 of 43.5 µs |
| C++ data plane (`gen/chdr_gen.cpp`) | **61.44 Msps lossless** (the E320's maximum): 0 drops/overruns/sequence errors in 72 runs |
| UHD receive cost at 61.44 Msps (`perf`) | **~1.6–1.9 µs/packet**; the receive thread spends ~57–60% of its time in syscalls (kernel UDP path ~25%, copy to user ~10%), only ~5–6% converting samples |
| **Bottleneck: control-endpoint idle poll** | `sleep_for(1 ns)` in a poll loop wakes **~17,000×/s forever**: 5.4% of a core idle, **18% of UHD's CPU while streaming**. A 100 µs sleep: **−62% wake-ups, −18% UHD CPU, +14 µs** per control round trip. Blocking instead hangs init (shared lock-free I/O mux, UHD's own FIXME) |
| Sender batching (8 packets per send) | **−14%** UHD receive cost (interleaved runs; week 4's "2×" was a measurement confound, corrected) |
| fc32 vs sc16 host format | no measurable difference: per-packet kernel overhead dominates, not conversion |
| LEO pass model (real TLEs, Hamburg) | AO-73 / GOMX-1: delay 2–11 ms, Doppler **±3.4 / ±9.7 kHz** at up to **87 Hz/s**; cross-checked with Skyfield to 13 m / 0.12 Hz |
| C++ channel emulator (`emu/`) | delay + Doppler + path loss + noise + RFI at **147 Msps on one core** (7.9× via SIMD mixer, vectorised delay, 8-lane vector noise); **2.3× real time at 61.44 Msps**; 12/12 validation tests |
| Real recordings through an emulated pass | Raw Doppler: AO-73 (BPSK) decodes **7/48** points, GOMX-1 10/58. **Corrected with a 4-day-old TLE** (residual 1–12 Hz): AO-73 **48/48** |
| **Link budget predicts pass outcomes** | P = measured decode-vs-Eb/N0 curve × measured Doppler window, per pass point: **100% point agreement** for AO-73, **within 2–3 decodes** for GOMX-1 |
| GPU offload (RTX 5050, CUDA) | mix + FFT RFI detect at up to **1.6 Gsps**; at 4096-sample chunks only zero-copy keeps up with 61.44 Msps; copies are 89% of the pinned pipeline; ~10× less host CPU than doing detection on the CPU, but no gain for the mixer alone |
| Decoder thresholds and interference | 90% frames at Eb/N0 **5.6 dB** (coded BPSK) vs **26.4 dB** (AFSK over FM). An in-band CW tone matches "interference = noise" within ~1 dB for BPSK; FM resists **~10 dB** more (capture effect) |

![Flame graph of UHD RX at 61.44 Msps](results/week5/plots/flame_rx_61msps.svg)
![Highest lossless rate by data plane](results/week4/plots/ceiling.svg)

## Bugs found and fixed in the UHD 4.11.0.0 MPM simulator
All in [`patches/0001-mpm-sim-uhd-4.11-rfnoc2.patch`](patches/0001-mpm-sim-uhd-4.11-rfnoc2.patch):
1. **Startup crash:** the base class always opens a sysfs FPGA manager, and a PC has none.
2. **Protocol version:** reported RFNoC 1.0; the 4.11 host requires 2.0.
3. **Control ops:** no BLOCK_READ/BLOCK_WRITE, and write ACKs carried data (2.0 forbids it).
4. **Stream ran at exactly ¼ of the requested rate:** a byte count was paced as samples.
5. **A bigger socket buffer froze the stream:** a 100-slot flow-control queue overflowed and killed the socket thread.
6. **A late flow-control message after stream end** killed the socket thread.
7. **Flow-control status 7.5× too often:** UHD's requested reporting frequency was ignored and 10 KB hard-coded. In profiles this looked like "UHD spends ~19% of its receive thread on flow control"; with UHD's own setting it is ~4.5%.

Plus the experiments built on top: a direct-send switch (+27% ceiling), per-packet stage timers, and the hand-off of RX streams to the C++ generator (`GS_SIM_DATA_PLANE=cpp`). UHD host experiment (control-endpoint poll sleep, off unless `UHD_CTRL_POLL_SLEEP_US` is set): [`patches/0002-uhd-host-ctrl-endpoint-poll-sleep.patch`](patches/0002-uhd-host-ctrl-endpoint-poll-sleep.patch).

## Write-ups
- [Weeks 1–2](notes/week1-2.md): toolchain, I/Q order check, audio→IQ conversion, live decode (Milestone A)
- [Week 3](notes/week3.md): measurement harness, simulator ceiling and its cause
- [Week 4](notes/week4.md): C++ CHDR data plane, UHD's receive cost
- [Week 5](notes/week5.md): `perf` profiling and flame graphs, the control-poll bottleneck, a correction, simulator bug #7
- [Week 6](notes/week6.md): LEO pass model from real TLEs (AO-73, GOMX-1 over Hamburg): delay 2–11 ms, Doppler up to ±9.7 kHz at 87 Hz/s, link budget; cross-checked with Skyfield to 13 m / 0.12 Hz
- [Week 7](notes/week7.md): real-time C++ channel emulator: validation, 7.9× optimisation, decode across an emulated pass
- [Week 8](notes/week8.md): decode success vs Eb/N0, Doppler, TLE age and interference; link-budget prediction vs measured passes (Milestone C)
- [Week 10](notes/week10.md): CUDA mixer and RFI detector; pageable vs pinned vs zero-copy
- [Week 12](notes/week12.md): live demo (`scripts/demo.sh`), a WSL clock fix, and one known unfixed simulator fault (stream restart)

## Repository layout
| Path | What |
|---|---|
| `gen/` | `chdr_gen`: C++ CHDR data-plane generator (UHD public `chdr_types`, `sendmmsg`, RFNoC flow control) |
| `emu/` | `chanemu`: real-time LEO channel emulator (delay, Doppler, path loss, AWGN, RFI; AVX2) |
| `gpu/` | `gpudsp`: CUDA Doppler mixer + cuFFT RFI detector, host-memory benchmark (needs `scripts/install_cuda_wsl.sh`) |
| `sim/recording_source.py` | simulator sample source that plays an IQ recording |
| `patches/` | changes to UHD 4.11.0.0's MPM simulator |
| `tools/` | `sweep.py` (measurement harness), `uhd_rx.py` (UHD → UDP with a DDC), `audio_to_iq.py`, `plot_svg.py`, checks |
| `scripts/` | setup, build, run, and every sweep/decode experiment |
| `results/` | sweep CSVs and charts |
| `notes/` | weekly write-ups |

## Setup (Ubuntu 24.04, also WSL2)
```bash
sudo apt-get install -y build-essential ccache cmake ninja-build git libboost-all-dev libusb-1.0-0-dev \
  libncurses-dev python3-mako python3-ruamel.yaml python3-numpy python3-requests python3-setuptools \
  pybind11-dev python3-pybind11 libgrpc++-dev libprotobuf-dev protobuf-compiler protobuf-compiler-grpc \
  python3-grpcio python3-protobuf python3-gevent python3-pyudev python3-pyroute2 python3-netaddr \
  libsystemd-dev pkg-config gr-satellites gnuradio python3-sgp4 python3-skyfield
git clone <this repo> ~/groundstation        # scripts assume this location
bash ~/groundstation/scripts/setup_uhd.sh       # clone UHD v4.11.0.0, apply patch, build (~30 min)
bash ~/groundstation/scripts/build_emu.sh       # channel emulator (seconds)
sudo sysctl -w net.core.rmem_max=67108864 net.core.wmem_max=67108864   # resets on reboot
```

## Reproduce
```bash
bash scripts/run_sim.sh &  bash scripts/week1_check.sh     # UHD finds the emulated E320, benchmark_rate
bash scripts/get_recordings.sh ao73.wav au02.wav gomx_1.wav ty_2.wav
bash scripts/week2_file_decode.sh && bash scripts/week2_all.sh 30   # live decode, all satellites
bash scripts/week3_sweeps.sh && bash scripts/week3_plots.sh         # ~35 min
bash scripts/week4_decode_check.sh 20 && bash scripts/week4_sweeps.sh && bash scripts/week4_plots.sh
```

## Notes and limits
- Recordings come from the gr-satellites author's test set ([daniestevez/satellite-recordings](https://github.com/daniestevez/satellite-recordings)). They are demodulated 48 kHz audio, converted back to complex baseband here (FM re-modulation for FSK, Hilbert transform for BPSK/SSB). Every decoded frame matches the original byte for byte.
- All numbers so far are from WSL2, where Windows schedules the VM; CPU figures are noisy, and P/E-core placement is not controllable.
- The simulator has one stream endpoint, so it cannot do two simultaneous RX channels.

## Licence
GPL-3.0-or-later (see `LICENSE`): the simulator changes are derived from UHD (GPL-3.0), and `chdr_gen` links against libuhd.
