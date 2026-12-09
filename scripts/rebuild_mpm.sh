#!/usr/bin/env bash
# Rebuild + reinstall only MPM (the simulator) after editing uhd/mpm sources.
set -euo pipefail
source "$(dirname "$0")/env.sh"
cmake --build "$GS_ROOT/build/mpm" -j "$(nproc)" | tail -2
cmake --install "$GS_ROOT/build/mpm" > /dev/null
echo "MPM reinstalled into $GS_PREFIX"
