#!/usr/bin/env bash
# Run with sudo. Lets a normal user profile with perf until the next WSL restart:
# kernel samples and symbols, plus syscall tracepoints (tracefs readable).
set -euo pipefail
sysctl -w kernel.perf_event_paranoid=-1 kernel.kptr_restrict=0
mount -o remount,mode=755 /sys/kernel/tracing
echo TRACEFS_OK
