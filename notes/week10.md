# Week 10: GPU offload of the Doppler mixer and an RFI detector

Date: 2026-12-14. RTX 5050 Laptop GPU (Blackwell, compute 12.0, 8 GB), Windows driver 610.88, CUDA 13.3 toolkit inside WSL2 (NVIDIA's WSL repository; no Linux driver). Code: `gpu/gpudsp.cu`. Build: `bash scripts/build_gpu.sh` (`nvcc -arch=sm_120`).

## Pipeline
Per chunk: host → device, Doppler mix, batched 4096-point cuFFT, per-frame RFI detector (flag if the strongest bin exceeds k × the frame's mean power), mixed samples and detections → host. Two chunk buffers on two CUDA streams.

- **NCO phase is a 64-bit integer** (a fraction of a turn that wraps by itself), so there is no drift and no floating-point phase reduction; `sincospif` takes the top 32 bits.
- **Host memory modes:** `pageable` (malloc), `pinned` (`cudaMallocHost`), `mapped` (`cudaHostAlloc` mapped: kernels read and write host RAM over PCIe, no explicit copies).

## Validation: 7/7 (`tools/gpu_tests.py`)
| Test | Result |
|---|---|
| GPU mixer at +5 kHz and −9731 Hz vs exact float64 | max error 2.4e-7 / 2.7e-7 (the CPU emulator's recurrence: 4.7e-6 / 2.2e-5) |
| False-alarm rate on pure noise, k = 7 / 9 / 11 | 0.609 / 0.114 / 0.0153, theory 1−(1−e^−k)^N = 0.607 / 0.119 / 0.0170 |
| Tone at +25 kHz and −100 kHz | flagged in every frame, frequency within one bin |

## Results (`scripts/week10_bench.sh`, `week10_extra.sh`; median of 3, 268 M samples per run)
![Throughput vs chunk size](../results/week10/plots/throughput.svg)

| Chunk (samples) | time at 61.44 Msps | pageable | pinned | mapped |
|---|---|---|---|---|
| 4,096 | 67 µs | **29 Msps** | **45 Msps** | 139 Msps |
| 16,384 | 0.27 ms | 90 | 166 | 395 |
| 65,536 | 1.07 ms | 242 | 517 | 937 |
| 262,144 | 4.3 ms | 438 | 1,016 | 1,416 |
| 1,048,576 | 17 ms | 510 | 1,294 | 1,617 |
| 4,194,304 | 68 ms | 498 | 1,288 | 1,468 |

- **At small chunks only zero-copy keeps up with 61.44 Msps.** At 4096 samples, pageable (29) and pinned (45) fall behind: per-chunk launch and copy latency dominates. From 16,384 samples (0.27 ms of signal) all three keep up.
- **Copies are the pipeline.** At 1 M samples, pinned: H2D 0.33 ms + D2H 0.36 ms (25 / 23 GB/s) against 0.09 ms of computing, so copies are **89%** of the chunk. Copy cost **0.66 ns/sample** pinned and 1.66 ns/sample pageable, i.e. **4% and 10% of wall time at 61.44 Msps**.
- **Mapped moves the cost into the kernel:** no copies, but the mixer slows from 0.045 to 0.63 ms (14×) because every sample crosses PCIe inside the kernel. It still wins overall. At 4 M samples pinned nearly catches up.
- **Double buffering did not help:** 1 vs 2 buffers at 1 M samples gave pinned +4%, mapped −2%, pageable −9%. Copies and kernels are not overlapping in this setup. The cause is not established (WSL2's GPU scheduling is a candidate); native Linux is the test.
- **FP64 costs 2.7× on the mixer** (0.045 → 0.123 ms per 1 M samples, −14% end to end). Less than the 1/64 FP64 rate suggests, because the kernel is mostly memory-bound.

## Is the GPU worth it?
Host CPU time, ns per sample (at 1 M-sample chunks):

| Work | CPU does it itself | CPU drives the GPU (pageable / pinned / mapped) |
|---|---|---|
| Doppler mix only | **0.34** (week 7, AVX2) | 1.87 / 0.74 / 0.60 |
| FFT detector | 6.5 (scipy.fft, one core; up to ~150 Msps) | included above |
| Mix + detect at 61.44 Msps | ~42% of a core | ~11% / 4.5% / 3.7% of a core |

- **For the mixer alone, no:** feeding the GPU costs more CPU than mixing on the CPU.
- **For mix + FFT detection, yes:** about 10× less host CPU with pinned or mapped memory, at the price of chunking latency.

## Caveats
- WSL2 numbers; PCIe bandwidth, launch latency and stream overlap may differ on native Linux.
- The CPU detector reference is `scipy.fft` (one thread), not a hand-tuned FFTW pipeline.
- The benchmark feeds a fixed buffer; a real receiver adds the step that fills it (UHD writing straight into pinned memory would avoid an extra copy).
- Small-chunk "GB/s" figures are latency-dominated, not bandwidth.
