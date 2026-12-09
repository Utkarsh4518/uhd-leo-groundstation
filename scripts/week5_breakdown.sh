#!/usr/bin/env bash
# Receive-thread breakdown for every week-5 profile, plus how many flow-control
# status (STRS) packets UHD sent per data packet (from chdr_gen's own stats).
cd "$HOME/groundstation/results/week5"
python3 "$HOME/groundstation/tools/rx_breakdown.py" b1_stock_r1 b1_stock_r2 b8_stock_r1 b8_stock_r2 \
  b1_tuned_r1 b1_tuned_r2 b8_tuned_r1 b8_tuned_r2
echo
for d in b1_stock_r1 b8_stock_r1 b1_tuned_r1 b8_tuned_r1; do
  sed 's/\x1b\[[0-9;]*m//g' "$d/sim.log" | grep -o 'chdr_gen stats: .*' | sed 's/chdr_gen stats: //' \
    | python3 -c "import json,sys; g=json.loads(sys.stdin.read()); print(f'$d: {g[\"packets\"]} data packets, {g[\"strs\"]} STRS -> one STRS per {g[\"packets\"]/g[\"strs\"]:.2f} packets')"
done
