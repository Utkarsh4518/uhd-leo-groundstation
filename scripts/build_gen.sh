#!/usr/bin/env bash
# Build + install the C++ CHDR generator into ~/groundstation/prefix/bin.
set -euo pipefail
source "$(dirname "$0")/env.sh"
cmake -S "$GS_ROOT/gen" -B "$GS_ROOT/build/gen" -G Ninja \
  -DCMAKE_INSTALL_PREFIX="$GS_PREFIX" -DCMAKE_PREFIX_PATH="$GS_PREFIX" >/dev/null
cmake --build "$GS_ROOT/build/gen"
cmake --install "$GS_ROOT/build/gen" >/dev/null
echo "installed: $(command -v chdr_gen)"
