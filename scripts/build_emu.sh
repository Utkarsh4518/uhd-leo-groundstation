#!/usr/bin/env bash
# Build + install the channel emulator into ~/groundstation/prefix/bin.
set -euo pipefail
source "$(dirname "$0")/env.sh"
cmake -S "$GS_ROOT/emu" -B "$GS_ROOT/build/emu" -G Ninja -DCMAKE_INSTALL_PREFIX="$GS_PREFIX" >/dev/null
cmake --build "$GS_ROOT/build/emu"
cmake --install "$GS_ROOT/build/emu" >/dev/null
echo "installed: $(command -v chanemu)"
