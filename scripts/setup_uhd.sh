#!/usr/bin/env bash
# Fresh checkout: clone UHD 4.11.0.0, apply this project's patches (0001: MPM
# simulator fixes; 0002: UHD host, control-endpoint poll experiment, off unless
# UHD_CTRL_POLL_SLEEP_US is set), then build UHD + simulator + C++ generator.
# Needs the apt packages listed in README.md (Setup).
set -euo pipefail
GS="$(cd "$(dirname "$0")/.." && pwd)"
if [ ! -d "$GS/uhd" ]; then
  git clone --depth 1 --branch v4.11.0.0 https://github.com/EttusResearch/uhd.git "$GS/uhd"
fi
cd "$GS/uhd"
for p in "$GS"/patches/*.patch; do
  if git apply --check "$p" 2>/dev/null; then
    git apply "$p"
    echo "applied $(basename "$p")"
  else
    echo "skipped $(basename "$p") (already applied, or UHD tree differs)"
  fi
done
bash "$GS/scripts/build_uhd.sh"
bash "$GS/scripts/build_gen.sh"
