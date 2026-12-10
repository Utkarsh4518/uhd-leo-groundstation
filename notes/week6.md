# Week 6: LEO pass model

Date: 2026-12-10. Ground station: TUHH Hamburg (53.4615° N, 9.9695° E, 10 m). Tools: `tools/leo_pass.py` (model), `tools/leo_pass_check.py` (independent cross-check), `tools/plot_pass.py` (charts). Run everything: `bash scripts/week6_passes.sh 2026-12-10T00:00:00Z && bash scripts/week6_plots.sh`.

## Inputs
- **Orbital elements:** current TLEs from CelesTrak's GP service (`scripts/fetch_tle.sh`, saved in `config/tle/` with the fetch time). Of the four satellites in our recordings, **AO-73 (FUNcube-1, NORAD 39444)** and **GOMX-1 (39430)** are still in orbit (epochs 2026-12-09/10). **AU02 and TY-2 have re-entered**: CelesTrak has no current data for them.
- **Downlinks** (from gr-satellites' SatYAML): AO-73 145.935 MHz (VHF, DBPSK 1200); GOMX-1 437.250 MHz (UHF, 4800 baud).

## Method
- **Propagation:** SGP4 (`python3-sgp4`) gives position/velocity in the TEME frame. They are rotated to Earth-fixed (ECEF) with Greenwich mean sidereal time (IAU-82), with the `ω × r` term for velocity. The station is on the WGS-84 ellipsoid.
- **Per sample (1 s):** range, range rate (velocity along the line of sight), elevation/azimuth (ENU frame). Then one-way delay = range / c, **Doppler = −f · range rate / c**, Doppler rate by central differences.
- **Pass selection:** coarse 20 s scan of the next 24 h for elevation > 0; the highest pass is resampled at 1 s.
- **Link budget:** free-space path loss 20·log10(4πdf/c); C/N0 = EIRP − FSPL − losses + G/T + 228.6; Eb/N0 = C/N0 − 10·log10(bit rate). **All parameters are assumptions** (`LINK` in `leo_pass.py`, overridable with `--link key=value`): satellite 300 mW into 0 dBi, ground 12 dBi Yagi, 3 dB polarisation/pointing loss, 0.5 dB atmosphere (worse at low elevation), 600 K system noise (VHF/UHF are sky-noise limited), BPSK at 1e-5 BER needs 9.6 dB. Replace them with your course link-budget model.

## Results: highest pass on 10 Dec 2026
| | AO-73 (145.935 MHz) | GOMX-1 (437.250 MHz) |
|---|---|---|
| Passes in 24 h | 7 | 9 |
| AOS – LOS (UTC) | 14:20:48 – 14:32:40 (712 s) | 04:27:11 – 04:41:40 (869 s) |
| Max elevation | 64.8° | 61.4° |
| Range | 591 – 2712 km | 851 – 3182 km |
| **One-way delay** | **1.97 – 9.05 ms** | **2.84 – 10.61 ms** |
| **Doppler shift** | **−3.43 … +3.44 kHz** | **−9.73 … +9.73 kHz** |
| **Max Doppler rate** | **44.8 Hz/s** | **86.6 Hz/s** |
| Free-space path loss | 131.2 – 144.4 dB | 143.9 – 155.3 dB |
| Eb/N0 (assumed budget) | 28.5 – 42.2 dB | 11.5 – 23.4 dB |
| Positive margin | whole pass | whole pass |

![Doppler](../results/week6/plots/doppler.svg)
![Doppler rate](../results/week6/plots/doppler_rate.svg)
![Delay](../results/week6/plots/delay.svg)
![Eb/N0](../results/week6/plots/ebn0.svg)

**Sanity checks:** ±3.4 kHz at 146 MHz is ~7 km/s along the line of sight, as expected in low Earth orbit. Doppler scales with the carrier, so GOMX-1 at 3.0× the frequency shows 2.8× the shift; the rest comes from its higher orbit and different pass geometry. GOMX-1's peak Eb/N0 is 18.7 dB lower (23.4 vs 42.2 dB): 12.7 dB more path loss at closest approach (9.5 dB from 3× the frequency, the rest from its longer minimum range, 851 vs 591 km) and 6.0 dB from 4× the bit rate.

## Cross-check (Skyfield, independent frame conversion)
| | AO-73 | GOMX-1 |
|---|---|---|
| max range difference | 11.9 m | 13.1 m |
| max elevation difference | 0.0022° | 0.0015° |
| max Doppler difference | 0.05 Hz | 0.12 Hz |
| Doppler vs −f/c · d(range)/dt (internal) | 0.08 Hz | 0.24 Hz |

The ~12 m range difference is what ignoring polar motion and the equation of the equinoxes should cost; it is irrelevant for Doppler (≤ 0.12 Hz of ±9.7 kHz).

## What week 7's emulator must handle
- **Doppler:** up to ±9.7 kHz (UHF), changing at up to 87 Hz/s, fastest at closest approach. This sets the oscillator's frequency range and update rate. At 480 kSps the shift is well inside the band, but the decoders' frequency tolerance is the open question for week 8.
- **Delay:** 2–11 ms, drifting by up to ~23 µs per second (range rate / c), i.e. a slowly changing fractional delay, about 11 samples/s at 480 kSps.
- **Path loss:** ~11–13 dB of variation over a pass, mapped onto signal level (or SNR) in the emulator.
- The emulator will replay these per-second profiles (`results/week6/*.csv`) onto the recordings.

## Caveats
- One pass per satellite (the highest of the day); low passes have smaller Doppler but faster SNR changes at the edges.
- The link budget's absolute numbers rest on assumed parameters; the *shapes* (FSPL vs range, Doppler, delay) do not.
- TLE accuracy degrades by ~1 km/day from epoch; these TLEs are less than a day old for this pass.
