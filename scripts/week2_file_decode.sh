#!/usr/bin/env bash
# Week 2, step 1: decode each recording straight from file, twice:
#   (a) the original 48 kHz audio WAV (baseline, real input)
#   (b) our complex-baseband IQ version at 480 kSps (--iq: gr_satellites
#       has to do the RF demodulation itself)
# and write the per-satellite simulator config used by the live chain.
set -uo pipefail
source "$(dirname "$0")/sats.sh"
mkdir -p "$IQ_DIR" "$HOME/groundstation/logs/week2"
LOG="$HOME/groundstation/logs/week2"

# gr_satellites 5.5 --hexdump prints one "pdu length = N bytes" line per frame
count_frames() { grep -c "pdu length" "$1" || true; }

printf "%-8s %-8s %10s %10s\n" key sat wav_frames iq_frames
for entry in "${SATS[@]}"; do
  IFS="|" read -r key sat conv gap <<<"$entry"
  wav="$REC_DIR/$key.wav"
  iq="$IQ_DIR/$key.cf32"

  timeout 120 gr_satellites "$sat" --wavfile "$wav" --hexdump >"$LOG/${key}_wav.txt" 2>&1
  # shellcheck disable=SC2086
  python3 "$HOME/groundstation/tools/audio_to_iq.py" "$wav" "$iq" $conv --upsample "$UPSAMPLE" >/dev/null
  timeout 300 gr_satellites "$sat" --rawfile "$iq" --iq --samp_rate "$IQ_RATE" --hexdump >"$LOG/${key}_iq.txt" 2>&1

  printf "%-8s %-8s %10s %10s\n" "$key" "$sat" "$(count_frames "$LOG/${key}_wav.txt")" "$(count_frames "$LOG/${key}_iq.txt")"

  cat >"$IQ_DIR/$key.ini" <<EOF
# Simulated E320 playing $key ($sat) as complex baseband at $IQ_RATE Sps.
[hardware]
preset = E320
serial_num = GS00001

[sample.source]
class = RecordingSource
import_path = $HOME/groundstation/sim/recording_source.py
path = $iq
gap_s = $gap

[sample.sink]
class = NullSamples
EOF
done
