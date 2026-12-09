#!/usr/bin/env bash
# With the simulator honouring UHD's requested flow-control status frequency
# (patched), compare against the old hard-coded 10 KB (GS_SIM_STOCK_FC_FREQ=1).
# Batch 1, stock control poll, 61.44 Msps, 2 interleaved rounds.
set -uo pipefail
cd "$HOME/groundstation"
unset UHD_CTRL_POLL_SLEEP_US PROFILE_DEV_ARGS
for round in 1 2; do
  for fc in sim10k uhd; do
    if [ "$fc" = sim10k ]; then export GS_SIM_STOCK_FC_FREQ=1; else unset GS_SIM_STOCK_FC_FREQ; fi
    tag="fcfreq_${fc}_r${round}"
    printf "%-20s " "$tag"
    bash scripts/profile_rx.sh 1 fc32 61.44e6 "$tag" 2>/dev/null | tail -n 1
    bash scripts/flame.sh "results/week5/$tag" "UHD RX 61.44 Msps, STRS frequency: $fc" >/dev/null
    sed 's/\x1b\[[0-9;]*m//g' "results/week5/$tag/sim.log" | grep -o 'STRC INIT: .*' | head -n 1 | sed 's/^/    /'
    sed 's/\x1b\[[0-9;]*m//g' "results/week5/$tag/sim.log" | grep -o 'chdr_gen stats: .*' \
      | python3 -c "import json,sys; g=json.loads(sys.stdin.read().split(': ',1)[1]); print(f'    one STRS per {g[\"packets\"]/max(g[\"strs\"],1):.1f} packets')"
  done
done
python3 tools/rx_breakdown.py results/week5/fcfreq_*_r* | cut -c1-25,186-
echo FCFIX_DONE
