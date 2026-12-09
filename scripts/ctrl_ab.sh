#!/usr/bin/env bash
# A/B the control-endpoint idle poll: stock (sleep_for 1 ns) vs sleeping T us
# between empty polls (UHD_CTRL_POLL_SLEEP_US). Two interleaved rounds.
set -uo pipefail
for round in 1 2; do
  for t in stock 100 500 2000; do
    if [ "$t" = stock ]; then unset UHD_CTRL_POLL_SLEEP_US; tag="stock_r$round"
    else export UHD_CTRL_POLL_SLEEP_US=$t; tag="sleep${t}us_r$round"; fi
    printf "%-16s " "$tag"
    bash "$HOME/groundstation/scripts/ctrl_cost.sh" "$tag"
  done
done
