#!/usr/bin/env bash
# Build UHD (host library + utils + Python API) and MPM in simulator mode,
# installing both into ~/groundstation/prefix (no sudo needed).
# Usage: bash ~/groundstation/scripts/build_uhd.sh
set -euo pipefail
source "$(dirname "$0")/env.sh"

SRC="$GS_ROOT/uhd"
JOBS="$(nproc)"
PYDIR="lib/$(python3 -c 'import sys; print(f"python{sys.version_info.major}.{sys.version_info.minor}")')/site-packages"

echo "=== [1/2] UHD host library -> $GS_PREFIX"
# RelWithDebInfo: optimised like a release build, but keeps symbols so
# perf/flame graphs in weeks 3-5 show real function names.
cmake -S "$SRC/host" -B "$GS_ROOT/build/host" -G Ninja \
  -DCMAKE_INSTALL_PREFIX="$GS_PREFIX" \
  -DCMAKE_BUILD_TYPE=RelWithDebInfo \
  -DCMAKE_C_COMPILER_LAUNCHER=ccache -DCMAKE_CXX_COMPILER_LAUNCHER=ccache \
  -DENABLE_PYTHON_API=ON \
  -DENABLE_MANUAL=OFF -DENABLE_DOXYGEN=OFF -DENABLE_MAN_PAGES=OFF \
  -DENABLE_TESTS=OFF
cmake --build "$GS_ROOT/build/host" -j "$JOBS"
cmake --install "$GS_ROOT/build/host"

echo "=== [2/2] MPM (simulator) -> $GS_PREFIX"
cmake -S "$SRC/mpm" -B "$GS_ROOT/build/mpm" -G Ninja \
  -DCMAKE_INSTALL_PREFIX="$GS_PREFIX" \
  -DMPM_DEVICE=sim \
  -DUSRP_MPM_PYTHON_DIR="$PYDIR"
cmake --build "$GS_ROOT/build/mpm" -j "$JOBS"
cmake --install "$GS_ROOT/build/mpm"

echo "=== done"
echo "uhd_config_info: $(uhd_config_info --version 2>/dev/null || echo 'not found')"
python3 -c 'import uhd, usrp_mpm; print("python: uhd", uhd.get_version_string(), "| usrp_mpm OK")'
