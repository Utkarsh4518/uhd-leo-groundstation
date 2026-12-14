# Recording -> gr_satellites name + audio-to-IQ conversion + loop gap.
# Sourced by the week-2 scripts. Format: key|satellite|converter args|gap_s
#   gap_s: noise between loops of the recording in the simulator. AO-73 needs
#   <= 0.2 s: its 5.2 s frame fills the 5.6 s clip, and after ~1 s of pure
#   noise the BPSK demodulator cannot re-lock before the frame starts
#   (offline, 3 copies: gap 0/0.2 s -> 3 of 3 frames, 1-3 s -> 1 of 3).
SATS=(
  "ao73|AO-73|--mode ssb --f-carrier 600|0.2"   # measured (tools/carrier_check.py): 1500 left the carrier at -899 Hz
  "au02|AU02|--mode fm --deviation 5000|1.0"
  "gomx_1|GOMX-1|--mode fm --deviation 5000|1.0"
  "ty_2|TY-2|--mode fm --deviation 7200|1.0"   # swept: 1500-2400 -> 0, 4800 -> 1, 7200 -> 3 of 3 frames
)
IQ_RATE=480000      # 48 kHz x 10: the simulated E320 cannot run at 48 kSps
UPSAMPLE=10
REC_DIR="$HOME/groundstation/data/recordings"
IQ_DIR="$HOME/groundstation/data/iq"
