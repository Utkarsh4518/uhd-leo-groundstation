# Week 7: real-time C++ LEO channel emulator

Date: 2026-12-10. `emu/chanemu.cpp` + `emu/fastnoise.cpp` (C++17, `-O3 -march=native`, AVX2), built with `scripts/build_emu.sh`. Validation: `tools/chanemu_tests.py`. Benchmarks: `scripts/week7_bench.sh`, `scripts/week7_bench_opt.sh`. Pass decode: `scripts/week7_pass_demo.sh`.

## What it does
Complex baseband IQ (cf32) in, the channel of a real satellite pass applied sample by sample, IQ out. The pass comes from week 6's per-second profiles (`results/week6/*.csv`):

| Effect | Implementation |
|---|---|
| Propagation delay (2–11 ms) | ring buffer + 4-tap cubic Lagrange fractional delay; the delay is held per block (drift within a 4096-sample block at 480 kSps: ~1e-4 samples) so the filter runs vectorised over contiguous memory; a mirrored ring means a block's reads never wrap |
| Doppler (±9.7 kHz, ≤ 87 Hz/s) | NCO mixer; the frequency is held per block (≤ 0.04 Hz change within a block); 8 independent rotator lanes advanced by e^{j8ω}, re-seeded from exact sin/cos every block (no drift) |
| Path loss | signal scaled by −(FSPL(t) − FSPL_min) |
| Noise | complex AWGN at a fixed level, so the SNR follows the pass; 8 xoshiro128+ streams + Box–Muller using glibc's 8-wide `logf`/`sinf`/`cosf` (libmvec) |
| RFI | CW or pulsed CW at an offset and interference-to-noise ratio (INR) |

Switches for A/B: `--mixer simd|sincos`, `--delay-mode block|exact`, `--noise simd|scalar`.

## Validation: 12/12 tests against known answers
| Test | Result |
|---|---|
| Doppler +5 kHz on a tone | spectrum peak at 4999.97 Hz |
| SIMD rotator vs exact sin/cos | max difference 3.3e-6 over 262k samples; amplitude drift 3.0e-6 |
| Doppler following the whole AO-73 pass (60× compressed) | matches the profile at every block centre (−3429…+3439 Hz) |
| Fractional delay of 1234.37 samples, tones at 1/10/48 kHz | 1234.3700 / 1234.3700 / 1234.3697: matches an ideal float64 cubic interpolator (whose error at 48 kHz is −0.00034) |
| Path-loss gain at AOS | −12.99 dB, as the profile predicts |
| AWGN at SNR 10 dB | 10.00 dB |
| Noise, SIMD and scalar generators | Gaussian (excess kurtosis +0.0014 / 0.0000) and white (lag-1 correlation 0.0006 / 0.0018) |
| CW RFI at +25 kHz, INR 10 dB | 25000.03 Hz, INR 10.01 dB |

Two tests first failed because of **bugs in the tests**, proven before fixing them: the RFI test counted the test input as noise (exactly 3 dB), and the delay test accumulated a 61k-sample dot product in float32, which faked a 0.01-sample error (the same measurement in float64 shows the emulator is exact).

## Performance: 7.9× faster, real time at the E320's 61.44 Msps
Full channel (all five effects, GOMX-1 pass), 40 M samples, median of 3 runs, one core, WSL2:

| Step | 480 kSps: Msps | 61.44 Msps: Msps (× real time) | delay | Doppler | gain | noise | RFI (ns/sample at 480 kSps) |
|---|---|---|---|---|---|---|---|
| baseline: per-sample sincos, per-sample delay, scalar noise | 18.6 | 19.5 (0.32×) | 22.50 | 12.53 | 0.65 | 14.60 | 0.68 |
| + SIMD Doppler mixer | 25.1 | 26.8 (0.44×) | 21.35 | **0.38** | 0.64 | 14.04 | 0.64 |
| + block-constant vectorised delay | 50.5 | 54.3 (0.88×) | **1.21** | 0.37 | 0.63 | 14.18 | 0.63 |
| + 8-lane vector noise | **146.9 (7.9×)** | **143.4 (2.33×)** | 1.14 | 0.34 | 0.59 | **1.61** | 0.57 |

- **CPU per Msps:** 0.68% of a core (480 kSps) to 0.70% (61.44 Msps). The decode chain's 480 kSps costs ~0.3% of a core; the E320's 61.44 Msps costs ~43%.
- The SIMD rotator alone is 33× faster than per-sample sin/cos (12.5 → 0.38 ns/sample), but only gave 1.4× overall until the delay and noise stages were fixed too. **Amdahl's law in practice.**
- **Added latency** (480 kSps): mostly buffering, set by the block size. Processing per block is small:

| Block | Buffering latency | Processing p50 / p99 per block | Throughput |
|---|---|---|---|
| 256 | 0.53 ms | 11 / 20 µs | 21.5 Msps |
| 1024 | 2.13 ms | 42 / 81 µs | 22.9 Msps |
| 4096 | 8.53 ms | 142 / 225 µs | 27.5 Msps |
| 16384 | 34.1 ms | 652 / 904 µs | 24.6 Msps |

(Block sweep measured before the delay/noise optimisations; latency is buffering-dominated either way.)

## A real recording through the emulated pass
At every 30 s of the pass, the recording (one telemetry frame) went through the channel as it would be at that moment: delay, Doppler sweeping during the clip, path-loss gain, and noise set so the SNR follows the week-6 link budget (C/N0 → SNR over 480 kHz). Then `gr_satellites` decoded it from file.

| Satellite (modulation, band) | Pass Doppler | Decoded **with** Doppler | Decoded **without** Doppler | Decoder's Doppler tolerance |
|---|---|---|---|---|
| AO-73 (BPSK 1200, VHF), link-budget SNR | ±3.4 kHz | **3 / 24** (only \|f\| ≤ 1.83 kHz) | **24 / 24** | ~±1.8 kHz (corrected in week 8: −2.3…+1.4 kHz, see below) |
| GOMX-1 (AFSK 4800 over FM, UHF), SNR 30 dB | ±9.7 kHz | **10 / 29** (only \|f\| ≤ 7.83 kHz) | **28 / 29** | ~±7.8 kHz |
| GOMX-1, link-budget SNR | ±9.7 kHz | 1 / 29 | 0 / 29 | (SNR-limited) |

- **AO-73 is Doppler-limited:** its Eb/N0 is 29–42 dB the whole pass, yet it decodes only near closest approach. Removing Doppler (perfect correction) restores every point. The ±1.8 kHz tolerance is the BPSK demodulator's carrier-acquisition range.

> **Correction (week 8):** the AO-73 IQ used here had its carrier at **−899 Hz**, not 0 Hz: the week-2 audio→IQ conversion assumed the audio carrier at 1500 Hz, but it is at ~600 Hz (measured by squaring the BPSK signal, `tools/carrier_check.py`). The Doppler-limited conclusion stands (week 8 repeats it with the corrected IQ). The tolerance is better stated as a **window of about −2.3 to +1.4 kHz** around the carrier, measured directly with constant offsets in [week 8](week8.md). The decoder's window is lopsided, not ±1.8 kHz.
- **The FM/AFSK path tolerates ~4× more offset** (~±7.8 kHz: the FM channel filter is wide and a constant offset only adds a DC term after the discriminator). But GOMX-1's UHF Doppler is ±9.7 kHz, so the pass edges still fail.
- **GOMX-1 at the assumed link budget is SNR-limited:** C/N0 ≈ 60 dB-Hz at closest approach, ~16 dB in a ~25 kHz FM bandwidth, near FM threshold. This reflects the assumed parameters (300 mW, 12 dBi Yagi, 600 K), not GOMX-1's real link.

**So a real ground station for these satellites needs Doppler correction**: tune the receiver to the TLE-predicted Doppler. Week 8 measures that: decode success vs residual Doppler (e.g. from TLE age) and vs RFI level.

## Caveats
- One frame per clip: each point is a single pass/fail trial, so tolerance edges are ±1 point (30 s of pass).
- The noise SNR is defined over the full 480 kHz; the link-budget conversion is C/N0 − 10·log10(480 kHz).
- Benchmarks on WSL2 (noise ±5%); single-threaded by design (a channel is one ordered stream).
