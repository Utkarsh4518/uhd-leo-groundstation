#!/usr/bin/env bash
# Start the simulated USRP (MPM daemon in simulator mode). Leave it running;
# talk to it from another shell with: --args "type=e3xx,addr=127.0.0.1"
# Usage: bash ~/groundstation/scripts/run_sim.sh [config.ini]
set -euo pipefail
source "$(dirname "$0")/env.sh"
CONFIG="${1:-$GS_ROOT/config/sim_e320.ini}"
# Configs may write paths as $GS_ROOT/...; expand it into a private copy.
if grep -q '\$GS_ROOT' "$CONFIG"; then
  expanded="$(mktemp --suffix=.ini)"
  sed "s#\\\$GS_ROOT#$GS_ROOT#g" "$CONFIG" >"$expanded"
  CONFIG="$expanded"
fi
exec python3 "$GS_PREFIX/bin/usrp_hwd.py" --no-logbuf --default-args "config=$CONFIG"
