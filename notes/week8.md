# Week 8: decode success vs Doppler and interference, against the link budget (Milestone C)

Date: 2026-12-14. Everything runs through the week-7 channel emulator (`emu/chanemu`) and `gr_satellites` 5.5 on the converted recordings (480 kSps complex baseband). Harness: `tools/decode_sweep.py`. It varies one parameter, runs N noisy trials per value (different emulator noise seeds), runs 8 decodes in parallel, and counts a trial as a success only if a decoded frame is **byte-identical** to the frame decoded from the original recording. Each recording holds one frame (AO-73: 5.6 s, GOMX-1: 3 s).

Scripts: `scripts/week8_characterise.sh` (E1), `scripts/week8_ao73_redo.sh` (E1/E2/E4 for AO-73 after the carrier fix, GOMX-1 fine offsets), `scripts/week8_offset_rfi.sh` (E2/E4 GOMX-1), `scripts/week8_tle_age.sh` (E3), `scripts/week8_pass_compare.sh` (E5), `tools/plot_week8.py` (charts).

## A mistake found and fixed first: the AO-73 carrier was at −899 Hz
AO-73's first offset sweep came out lopsided, so I measured where the carrier sits in the IQ by squaring the BPSK signal: **−899 Hz**. The week-2 conversion assumed the audio recording's carrier at the usual 1500 Hz; it is actually at **~600 Hz**. Decoding from file had still worked because the demodulator absorbed the offset. Fixed at the source (`scripts/sats.sh`: `--f-carrier 600`); the regenerated IQ has its carrier at **+1.1 Hz**. All AO-73 numbers below are on the corrected IQ. The first runs are kept in `results/week8/ao73_carrier-899hz/`. **The offset had cost ~2 dB of threshold** (90% point 7.6 → 5.6 dB) and made interference look 3 dB worse than it is. Week 7's notes carry a correction.

## E1: required Eb/N0 (constant channel)
![Decode vs Eb/N0](../results/week8/plots/e1_ebn0.svg)

| Decoder | 50% correct frames | 90% correct frames |
|---|---|---|
| AO-73: DBPSK 1200 + AO-40 FEC | **4.7 dB** | **5.6 dB** |
| GOMX-1: AFSK 4800 over FM | **23.6 dB** | **26.4 dB** |

AFSK carried on FM needs **~21 dB more Eb/N0** than coded BPSK. This explains week 7: GOMX-1's assumed link budget peaks at 23.4 dB, exactly its 50% point.

## E2: frequency-offset tolerance (ample SNR)
![Decode vs frequency offset](../results/week8/plots/e2_offset.svg)

- **AO-73: decodes from −2250 to +1250 Hz** (≥ 50%; −1750 to +1250 Hz at ≥ 90%), 250 Hz steps, 6 trials. The window is **lopsided**: centred ~0.5 kHz below the carrier. It is the same in absolute frequency with the old (−899 Hz) IQ, so it belongs to gr_satellites' AO-73 decoder, not the conversion.
- **GOMX-1: decodes to about ±7 kHz** (coarse sweep: 4–5/6 at ±7 kHz, 0/6 from ±8 kHz), **with reproducible dips near ±4–4.5 kHz** (fine sweep, 12 trials: −4.5 kHz 0/12, −4 kHz 3/12, +4 kHz 5/12, +4.5 kHz 4/12, but 12/12 at ±5 to ±6 kHz). The symmetry points at the AFSK demodulator chain; not investigated further.

## E3: how old can the TLE be? (real elements, not a model)
The TLEs used for the 10 Dec passes (epochs 9–10 Dec) vs today's (14 Dec), evaluated over the same passes:

| | AO-73 | GOMX-1 |
|---|---|---|
| Epoch difference | 3.9 days (pass is 3.2 days from the new epoch) | 3.9 days (4.0 days) |
| Max position error along the pass | 2.0 km | 0.16 km |
| Equivalent along-track timing error | 0.27 s | 0.01 s |
| **Max residual Doppler after correction** | **12.1 Hz** | **1.4 Hz** |
| Residual after fitting a time shift only | 0.4 Hz rms | 0.5 Hz rms |

The error is almost purely along-track timing; AO-73 (lower, more drag) drifts more. **Against tolerances of ~1–2 kHz (AO-73) and ~7 kHz (GOMX-1), Doppler correction with a 4-day-old TLE leaves 100× to 5000× margin.**

## E4: interference (CW tone) vs the link budget
INR is in-band: tone power vs noise in a bandwidth equal to the bit rate (the link-budget convention). Runs at the 90% threshold + 6 dB (AO-73: Eb/N0 13.6 dB, i.e. 8.0 dB above its corrected 5.6 dB threshold; GOMX-1: 32.4 dB). The link-budget prediction treats the tone as extra Gaussian noise: Eb/(N0 + I0).

![Decode vs interference](../results/week8/plots/e4_rfi.svg)

| | Tone in-band | Prediction ("interference = noise") | Tone far out of band |
|---|---|---|---|
| AO-73 (BPSK) | 6/6 to +5 dB, 5/6 at +7.5, 0/6 from +10 dB | 90% to +7.3 dB, 50% at +8.3 dB | no effect to +20 dB |
| GOMX-1 (FM) | 5–6/6 to +15 dB, 3/6 at +17.5, 0/6 at +20 dB | same rule: ~+5 to +8 dB | no effect to +20 dB |

- **BPSK matches the noise-equivalent prediction within ~1 dB.** (With the misplaced carrier it looked 3 dB worse; that was an artifact.)
- **FM resists ~10 dB more than predicted:** the FM capture effect. A link budget that treats a CW interferer as noise is accurate for coherent BPSK and pessimistic for FM.

## E5: does the link budget predict what a real pass decodes?
For every 15 s of the 10 Dec passes, the prediction is P = P_snr(Eb/N0 from the week-6 link budget) × P_offset(Doppler seen by the decoder), using the measured curves of E1 and E2. The measurement runs the recording through the emulated channel at that point of the pass (delay, Doppler, path loss, noise) and decodes it. Doppler is either **raw** (no correction) or **TLE**-corrected with the 4-day-old elements (residual from E3). GOMX-1 gets +6 dB margin (a better antenna), because at the assumed budget it is below its threshold for the whole pass.

| Pass | Predicted decodes | Measured | Point-by-point agreement | Brier score |
|---|---|---|---|---|
| AO-73, raw | 6.9 / 48 | **7 / 48** | **100%** | 0.007 |
| AO-73, TLE-corrected | 48.0 / 48 | **48 / 48** | **100%** | 0.000 |
| GOMX-1 +6 dB, raw | 13.1 / 58 | 10 / 58 | 90% | 0.087 |
| GOMX-1 +6 dB, TLE-corrected | 25.2 / 58 | 23 / 58 | 86% | 0.100 |

![AO-73 pass](../results/week8/plots/pass_ao73.svg)
![GOMX-1 pass](../results/week8/plots/pass_gomx_1.svg)

- **AO-73 is predicted exactly**: without correction only the 7 points near closest approach decode (Doppler within its window); with a 4-day-old TLE, all 48.
- **GOMX-1 is predicted within 2–3 decodes**, the hard case: both its SNR and its Doppler tolerance are in their transition regions over the pass. TLE correction more than doubles its decodes (10 → 23); the rest of the pass is SNR-limited, which only antenna gain or a better waveform fixes.

## Conclusions (course-ready)
1. **Doppler correction is mandatory** for both satellites (raw passes decode only 15–17% of points) **and easy**: a TLE a few days old is accurate to ~1–12 Hz.
2. **The link budget plus measured decoder curves predicts pass outcomes:** 100% point agreement for AO-73, within 2–3 decodes for GOMX-1.
3. **"Interference = noise" holds for coherent BPSK (±1 dB) but underestimates FM by ~10 dB** (capture effect).
4. **Waveform matters more than anything else here:** coded BPSK needs ~21 dB less Eb/N0 than AFSK over FM.

## Caveats
- The recordings are demodulated audio converted to complex baseband (week 2); real RF captures would include effects the conversion cannot (e.g. receiver phase noise, fading).
- 6–12 trials per point: success rates have ±15–40% binomial uncertainty at single points; the conclusions rest on the shapes and thresholds, not on single points.
- The link budget's absolute numbers rest on assumed parameters (week 6); the predict-vs-measure comparison uses the same assumptions on both sides, so it tests the *method*, not the parameters.
- Interference is a single CW tone; real RFI (pulsed radar, broadband) will differ.
