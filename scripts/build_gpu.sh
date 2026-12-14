#!/usr/bin/env bash
# Build the GPU experiments (needs scripts/install_cuda_wsl.sh first).
# sm_120 = RTX 50 series (Blackwell); needs CUDA >= 12.8.
set -euo pipefail
source "$(dirname "$0")/env.sh"
/usr/local/cuda/bin/nvcc -O3 -std=c++17 -arch=sm_120 -lineinfo "$GS_ROOT/gpu/gpudsp.cu" \
  -o "$GS_PREFIX/bin/gpudsp" -lcufft
echo "installed: $GS_PREFIX/bin/gpudsp"
