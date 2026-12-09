# Weeks 1–2: toolchain and live decode through an emulated USRP

Date: 2026-12-07. Laptop: i7-14650HX, WSL2 Ubuntu 24.04.4, UHD 4.11.0.0 (built from source, RelWithDebInfo), gr-satellites 5.5.0 / GNU Radio 3.10.9.

## Milestone A: result
Chain: satellite recording → complex baseband IQ (480 kSps) → MPM simulator (emulated E320) → CHDR over UDP → UHD 4.11 → `tools/uhd_rx.py` (FIR + ÷10 to 48 kSps) → UDP → `gr_satellites --iq`.

30 s live run per satellite (`scripts/week2_all.sh 30`):

| Satellite | Modulation | Frames decoded | Identical to WAV decode | UHD overflows |
|---|---|---|---|---|
| AO-73 (FUNcube-1) | DBPSK 1200, AO-40 FEC | 5 | 5/5 | 0 |
| AU02 | AFSK 4800 | 10 | 10/10 | 0 |
| GOMX-1 | AFSK 4800 | 8 | 8/8 | 0 |
| TY-2 | FSK 9600, AX100 | 45 | 45/45 | 0 |

The UHD stream ran at 479.x kSps of the requested 480 kSps (startup included).

## Simulator bugs fixed (UHD 4.11.0.0 MPM simulator)
Patch: `patches/0001-mpm-sim-uhd-4.11-rfnoc2.patch`
1. **Startup crash:** `PeriphManagerBase` always creates a sysfs `FpgaManager`, and a desktop has none (IndexError). Fix: a stand-in FPGA manager that always reports "operating".
2. **Protocol version:** the simulator reported RFNoC 1.0, and the 4.11 host requires 2.0. Fix: report 0x200 (packets are built by the host's own `uhd.chdr` bindings, so they already use the 2.0 format).
3. **Control ops:** no BLOCK_READ/BLOCK_WRITE, and write ACKs echoed data (2.0 requires none, plus read replies of exactly `req_size` words). Fix: rewrote the control handler to follow `ctrlport_endpoint.cpp`.
4. **Rate ¼ of requested:** the packet-size register holds bytes (1484 = 4 × spp 371), and pacing treated it as samples. Fix: pace by bytes/4. Result: benchmark_rate went from 2.50 M to 10.00 M samples in 10 s at 1 Msps, 0 drops.

## Measurements and findings
- **I/Q order** checked end to end with a +50 kHz tone. Packing [Q, I] gave −50 kHz (mirrored spectrum); [I, Q] gives +50 kHz.
- **Audio → IQ conversion** (`tools/audio_to_iq.py`): frames from the IQ files are byte-identical to the WAV decodes for all 4 satellites. TY-2 needed a deviation sweep: 1500–2400 Hz → 0 frames, 4800 → 1, 7200 → 3 of 3.
- **UDP hand-off at 480 kSps lost 85% of datagrams** (kernel `RcvbufErrors` +13,952 of 16,440). gr_satellites keeps up on average (1.4–6.3× real time, startup included), but its default 208 KB socket buffer holds only ~54 ms. Fix: host-side DDC (FIR + ÷10) before UDP. Alternative for week 3: raise `net.core.rmem_max`/`rmem_default`.
- **gr_satellites UDP input binds IPv6 by default**: it needs `--udp_ipv4_only` for IPv4 senders.
- **BPSK re-acquisition:** AO-73's 5.2 s frame fills its 5.6 s clip. After ≥1 s of pure noise the demodulator cannot re-lock before the next frame (offline, 3 copies: 0/0.2 s gap → 3/3, 1–3 s → 1/3), so the simulator loop uses a 0.2 s gap for AO-73.

## Reproduce
```
source ~/groundstation/scripts/env.sh
bash ~/groundstation/scripts/week2_file_decode.sh     # file decodes + per-satellite sim configs
bash ~/groundstation/scripts/week2_all.sh 30          # live chain, all satellites
```
