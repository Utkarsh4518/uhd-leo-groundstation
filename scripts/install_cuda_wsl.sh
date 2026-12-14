#!/usr/bin/env bash
# Run with sudo. Installs NVIDIA's CUDA toolkit for WSL-Ubuntu (no Linux driver:
# WSL uses the Windows driver; a Linux driver inside WSL breaks GPU passthrough).
# Blackwell GPUs (RTX 50, compute 12.0) need CUDA >= 12.8; Ubuntu's own
# nvidia-cuda-toolkit is 12.0, so we use NVIDIA's WSL repository.
set -euo pipefail
REPO=https://developer.download.nvidia.com/compute/cuda/repos/wsl-ubuntu/x86_64
TMP=$(mktemp -d)
curl -fsSL -o "$TMP/cuda-keyring_1.1-1_all.deb" "$REPO/cuda-keyring_1.1-1_all.deb"
dpkg -i "$TMP/cuda-keyring_1.1-1_all.deb"
apt-get update
# newest cuda-toolkit-13-x available in the repo
PKG=$(apt-cache pkgnames cuda-toolkit-13- | grep -E '^cuda-toolkit-13-[0-9]+$' | sort -V | tail -n 1)
[ -n "$PKG" ] || { echo "no cuda-toolkit-13-x in the repo"; exit 1; }
echo "installing $PKG"
apt-get install -y "$PKG"
rm -rf "$TMP"
ls -d /usr/local/cuda*
/usr/local/cuda/bin/nvcc --version | tail -n 2
echo CUDA_READY
