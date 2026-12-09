#!/usr/bin/env bash
# Does UHD's flow-control status rate cost receive CPU? UHD reports every
# ceil(num_recv_frames / 32) packets (packet-based FC, mpmd_mb_iface.cpp), so
# num_recv_frames sets it: default (~7 packets) vs 512 (16), 1024 (32), 2048 (64).
# Batch 1, stock control poll, 2 interleaved rounds, 61.44 Msps.
set -uo pipefail
cd "$HOME/groundstation"
unset UHD_CTRL_POLL_SLEEP_US
for round in 1 2; do
  for nf in default 512 1024 2048; do
    if [ "$nf" = default ]; then unset PROFILE_DEV_ARGS
    else export PROFILE_DEV_ARGS="num_recv_frames=$nf"; fi
    tag="fc_nf${nf}_r${round}"
    printf "%-18s " "$tag"
    bash scripts/profile_rx.sh 1 fc32 61.44e6 "$tag" 2>/dev/null | tail -n 1
    bash scripts/flame.sh "results/week5/$tag" "UHD RX 61.44 Msps, num_recv_frames=$nf" >/dev/null
    sed 's/\x1b\[[0-9;]*m//g' "results/week5/$tag/sim.log" | grep -o 'chdr_gen stats: .*' \
      | python3 -c "import json,sys; g=json.loads(sys.stdin.read().split(': ',1)[1]); print(f'    one STRS per {g[\"packets\"]/max(g[\"strs\"],1):.1f} packets')"
  done
done
echo FCFREQ_DONE
