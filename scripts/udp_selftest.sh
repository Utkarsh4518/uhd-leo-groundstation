#!/usr/bin/env bash
# Debug: feed a known-good IQ file to gr_satellites over UDP (no UHD involved).
# Usage: udp_selftest.sh <key> <satellite> [extra gr_satellites args]
set -uo pipefail
key="$1"; sat="$2"; shift 2
out=/tmp/udp_selftest_$key.txt
stdbuf -oL -eL gr_satellites "$sat" --udp --udp_raw --iq --samp_rate 480e3 --hexdump "$@" >"$out" 2>&1 &
pid=$!
sleep 3
udp_stats() { awk '/^Udp: [0-9]/{print "InDatagrams="$2, "RcvbufErrors="$6}' /proc/net/snmp; }
echo "before: $(udp_stats)"
python3 "$HOME/groundstation/tools/udp_send_file.py" "$HOME/groundstation/data/iq/$key.cf32" --repeat 3
sleep 2
echo "after:  $(udp_stats)"
ss -uanp 2>/dev/null | grep 7355
kill -INT $pid; for _ in 1 2 3 4 5; do kill -0 $pid 2>/dev/null || break; sleep 1; done; kill $pid 2>/dev/null
echo "frames: $(grep -c 'pdu length' "$out")"
grep -v -E '^[0-9a-f]{4}: ' "$out" | head -8
