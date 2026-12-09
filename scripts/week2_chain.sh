#!/usr/bin/env bash
# Week 2, Milestone A: live chain
#   recording -> MPM simulator (emulated E320) -> CHDR/UDP -> UHD 4.11
#   -> tools/uhd_rx.py -> UDP (cf32) -> gr_satellites --udp --udp_raw --iq
# The simulator must already be running with data/iq/<key>.ini:
#   bash ~/groundstation/scripts/run_sim.sh ~/groundstation/data/iq/<key>.ini
# Usage: week2_chain.sh <key> [seconds]
set -uo pipefail
source "$(dirname "$0")/env.sh"
source "$(dirname "$0")/sats.sh"
key="$1"; secs="${2:-20}"
sat=""
for entry in "${SATS[@]}"; do
  IFS="|" read -r k s _ <<<"$entry"; [ "$k" = "$key" ] && sat="$s"
done
[ -n "$sat" ] || { echo "unknown key $key"; exit 1; }
LOG="$HOME/groundstation/logs/week2"; mkdir -p "$LOG"
out="$LOG/${key}_chain.txt"
PORT=7355
# UHD streams at IQ_RATE; uhd_rx.py low-passes and decimates by UDP_DECIM
# before UDP. At the full 480 kSps, 85% of datagrams were dropped by the
# kernel (RcvbufErrors) in gr_satellites' default 208 KB socket buffer.
UDP_DECIM=10
UDP_RATE=$((IQ_RATE / UDP_DECIM))

# --udp_ipv4_only: by default gr_satellites binds an IPv6 socket, which does
# not receive our IPv4 datagrams to 127.0.0.1 (silently: 0 frames).
# stdbuf -oL: with stdout redirected to a file, decoded frames sit in a
# buffer that is lost when the decoder is stopped.
stdbuf -oL -eL gr_satellites "$sat" --udp --udp_raw --udp_ipv4_only --iq --samp_rate "$UDP_RATE" --udp_port "$PORT" --hexdump >"$out" 2>&1 &
grpid=$!
sleep 3   # let the flowgraph bind its UDP port
python3 "$HOME/groundstation/tools/uhd_rx.py" --rate "$IQ_RATE" --duration "$secs" --udp "127.0.0.1:$PORT" --udp-decim "$UDP_DECIM" 2>&1 | grep "\[uhd_rx\]"
sleep 2
kill -INT "$grpid" 2>/dev/null
for _ in 1 2 3 4 5; do kill -0 "$grpid" 2>/dev/null || break; sleep 1; done
kill "$grpid" 2>/dev/null; wait "$grpid" 2>/dev/null
echo "$key ($sat): $(grep -c "pdu length" "$out" || true) frames decoded through the emulated USRP in ${secs} s  [log: $out]"
