# LEO ground station without hardware, and a profile of UHD's receive path

Recorded cubesat telemetry is played into an emulated Ettus USRP and received through the real UHD 4.11 driver and gr-satellites. No radio is involved. The same setup is then used to measure where UHD's receive path spends its time, after moving the simulator's data plane from Python to C++ so that UHD is the limit and the emulator is not.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/architecture-dark.svg">
    <img src="docs/architecture-light.svg" width="880" alt="A satellite recording is converted to radio samples, then either received through an emulated USRP and UHD, or passed through a channel emulator, and decoded into telemetry frames">
  </picture>
</p>

To replay the two satellite passes in a browser, download [`viz/leo_pass_sim.html`](viz/leo_pass_sim.html) and open it. It shows a waterfall, a sky plot, the decoded packets and an interfering tone. Rebuild it with `python3 tools/build_sim.py`.

## Results

Measured under WSL2 on an i7-14650HX. Treat the figures as indicative; a native Linux rerun is still to be done.

| Topic | Result |
|---|---|
| Live decode through the emulated USRP | 68 of 68 frames byte-identical to the original recordings (Python data plane), 41 of 41 with the C++ data plane |
| Stock simulator limit | 8.5 Msps on one core. MPM runs under gevent, and each packet's greenlet hand-off costs 31.9 of 43.5 µs |
| C++ data plane (`gen/chdr_gen.cpp`) | 61.44 Msps (the E320's maximum) with no drops, overruns or sequence errors in 72 runs |
| UHD receive cost at 61.44 Msps (`perf`) | About 1.6 to 1.9 µs per packet. The receive thread spends about 58% of its time in system calls (UDP and socket code about 31%, copy to user about 12%) and about 5% converting samples |
| Control endpoint idle poll | `sleep_for(1 ns)` in a poll loop wakes about 17,000 times a second: 5.4% of a core when idle. A 100 µs sleep gives 62% fewer wake-ups and 18% less UHD CPU while streaming, for 14 µs more per control round trip. Blocking instead hangs device init (the I/O mux has no locking, noted in a UHD FIXME) |
| Sender batching (8 packets per send) | 14% lower UHD receive cost. An earlier figure of 2x was wrong: the runs were not interleaved |
| fc32 vs sc16 host format | No measurable difference. Per-packet kernel overhead outweighs conversion |
| LEO pass model (real TLEs, Hamburg) | AO-73 and GOMX-1: delay 2 to 11 ms, Doppler up to ±3.4 and ±9.7 kHz, changing by up to 87 Hz/s. Agrees with Skyfield to 13 m and 0.12 Hz |
| Channel emulator (`emu/`) | Delay, Doppler, path loss, noise and interference at 147 Msps on one core (7.9x faster after SIMD work), 2.3x real time at 61.44 Msps. 12 of 12 validation tests pass |
| Recordings through an emulated pass | Without Doppler correction AO-73 decodes at 7 of 48 points and GOMX-1 at 10 of 58. Corrected with a 4-day-old TLE (1 to 12 Hz left over), AO-73 decodes at 48 of 48 |
| Link-budget prediction of a pass | Measured decode-vs-Eb/N0 curve times measured Doppler window: matches every AO-73 point, and is within 2 to 3 decodes for GOMX-1 |
| GPU offload (RTX 5050, CUDA) | Mix and FFT interference detection at up to 1.6 Gsps. At 4096-sample chunks only zero-copy keeps up with 61.44 Msps. Copies are 89% of the pinned-memory pipeline. Detection needs about 10x less host CPU than on the CPU; mixing alone gains nothing |
| Decoder thresholds and interference | 90% of frames decode at Eb/N0 5.6 dB (coded BPSK) and 26.4 dB (AFSK over FM). A tone inside the BPSK signal acts like added noise, within about 1 dB. FM withstands about 10 dB more (capture effect) |

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/rx-time-dark.svg">
    <img src="docs/rx-time-light.svg" width="880" alt="UHD profile at 61.44 Msps: the receive thread takes 76% of samples and the control thread, which moves no data, 24%. Most receive time goes on getting packets through the operating system">
  </picture>
</p>

Every function is in the [full flame graph](results/week5/plots/flame_rx_61msps.svg); the [week 5 notes](notes/week5.md) explain it.

![Highest lossless rate by data plane](results/week4/plots/ceiling.svg)

## Fixes to the UHD 4.11.0.0 MPM simulator

All are in [`patches/0001-mpm-sim-uhd-4.11-rfnoc2.patch`](patches/0001-mpm-sim-uhd-4.11-rfnoc2.patch).

1. Startup crash: the base class always opens a sysfs FPGA manager, and a PC has none.
2. Protocol version: the simulator reported RFNoC 1.0, and the 4.11 host requires 2.0.
3. Control operations: BLOCK_READ and BLOCK_WRITE were missing, and write acknowledgements carried data, which 2.0 forbids.
4. The stream ran at a quarter of the requested rate because a byte count was paced as samples.
5. A larger socket buffer froze the stream: a 100-slot flow-control queue overflowed and killed the socket thread.
6. A late flow-control message after the end of a stream killed the socket thread.
7. Flow-control status was sent 7.5 times too often: UHD's requested frequency was ignored in favour of a hard-coded 10 KB. In profiles this looked like UHD spending about 19% of its receive thread on flow control; with UHD's own setting it is about 4.5%.

The patch also carries the experiment switches: direct send (27% higher limit), per-stage packet timers, and handing RX streams to the C++ generator (`GS_SIM_DATA_PLANE=cpp`). The UHD host experiment with the control endpoint's poll sleep is in [`patches/0002-uhd-host-ctrl-endpoint-poll-sleep.patch`](patches/0002-uhd-host-ctrl-endpoint-poll-sleep.patch), and is off unless `UHD_CTRL_POLL_SLEEP_US` is set.

## Write-ups

- [Weeks 1 and 2](notes/week1-2.md): toolchain, I/Q order check, audio to IQ conversion, live decode
- [Week 3](notes/week3.md): measurement harness, the simulator's limit and its cause
- [Week 4](notes/week4.md): C++ CHDR data plane and UHD's receive cost
- [Week 5](notes/week5.md): `perf` profiles and flame graphs, the control poll, a correction to week 4, simulator fix 7
- [Week 6](notes/week6.md): pass model from real TLEs and the link budget
- [Week 7](notes/week7.md): channel emulator validation, optimisation and decoding across a pass
- [Week 8](notes/week8.md): decode success against Eb/N0, Doppler, TLE age and interference; predicted vs measured passes
- [Week 10](notes/week10.md): CUDA mixer and interference detector
- [Week 12](notes/week12.md): terminal demo (`scripts/demo.sh`), a WSL clock fix, and one known unfixed simulator fault

## Repository layout

| Path | Contents |
|---|---|
| `gen/` | `chdr_gen`, the C++ CHDR data generator (UHD public `chdr_types`, `sendmmsg`, RFNoC flow control) |
| `emu/` | `chanemu`, the LEO channel emulator (delay, Doppler, path loss, noise, interference; AVX2) |
| `gpu/` | `gpudsp`, the CUDA Doppler mixer and cuFFT interference detector (needs `scripts/install_cuda_wsl.sh`) |
| `sim/` | simulator sample source that plays an IQ recording |
| `patches/` | changes to UHD 4.11.0.0 |
| `tools/` | measurement harness (`sweep.py`), UHD receiver (`uhd_rx.py`), IQ conversion, pass model, charts and checks |
| `scripts/` | setup, build, run and every experiment |
| `viz/` | the pass simulator page and its template |
| `docs/` | the diagram and chart above |
| `results/` | sweep CSVs and charts |
| `notes/` | weekly write-ups |

## Setup (Ubuntu 24.04, including WSL2)

```bash
sudo apt-get install -y build-essential ccache cmake ninja-build git libboost-all-dev libusb-1.0-0-dev \
  libncurses-dev python3-mako python3-ruamel.yaml python3-numpy python3-requests python3-setuptools \
  pybind11-dev python3-pybind11 libgrpc++-dev libprotobuf-dev protobuf-compiler protobuf-compiler-grpc \
  python3-grpcio python3-protobuf python3-gevent python3-pyudev python3-pyroute2 python3-netaddr \
  libsystemd-dev pkg-config gr-satellites gnuradio python3-sgp4 python3-skyfield
git clone <this repo> ~/groundstation        # the scripts assume this location
bash ~/groundstation/scripts/setup_uhd.sh    # clone UHD v4.11.0.0, apply patches, build (about 30 min)
bash ~/groundstation/scripts/build_emu.sh    # channel emulator
sudo sysctl -w net.core.rmem_max=67108864 net.core.wmem_max=67108864   # resets on reboot
```

## Reproduce

```bash
bash scripts/run_sim.sh &  bash scripts/week1_check.sh     # UHD finds the emulated E320, benchmark_rate
bash scripts/get_recordings.sh ao73.wav au02.wav gomx_1.wav ty_2.wav
bash scripts/week2_file_decode.sh && bash scripts/week2_all.sh 30   # live decode, all satellites
bash scripts/week3_sweeps.sh && bash scripts/week3_plots.sh         # about 35 min
bash scripts/week4_decode_check.sh 20 && bash scripts/week4_sweeps.sh && bash scripts/week4_plots.sh
```

## Limits

- The recordings come from the gr-satellites author's test set ([daniestevez/satellite-recordings](https://github.com/daniestevez/satellite-recordings)). They are demodulated 48 kHz audio converted back to complex baseband here (FM re-modulation for FSK, a Hilbert transform for BPSK). Every decoded frame matches the original byte for byte.
- All measurements are from WSL2, where Windows schedules the virtual machine. CPU figures are noisy and core placement cannot be controlled.
- The simulator has one stream endpoint, so it cannot do two RX channels at once.

## Licence

GPL-3.0-or-later (see `LICENSE`). The simulator changes are derived from UHD (GPL-3.0), and `chdr_gen` links against libuhd.
