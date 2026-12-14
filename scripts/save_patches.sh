#!/usr/bin/env bash
# Write this project's UHD changes as two patches (simulator vs UHD host).
set -euo pipefail
cd "$HOME/groundstation/uhd"
git diff -- mpm/ >"$HOME/groundstation/patches/0001-mpm-sim-uhd-4.11-rfnoc2.patch"
git diff -- host/ >"$HOME/groundstation/patches/0002-uhd-host-ctrl-endpoint-poll-sleep.patch"
git diff --stat -- mpm/ | tail -n 1
git diff --stat -- host/ | tail -n 1
