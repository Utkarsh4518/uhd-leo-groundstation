#!/usr/bin/env bash
# Turn a profile_rx.sh run into a flame graph + hot-function list.
# Usage: flame.sh <results/week5/TAG dir> "<title>" [top]
set -euo pipefail
DIR="$1"; TITLE="$2"; TOP="${3:-22}"
PERF="$(ls -d /usr/lib/linux-tools/*/perf | sort -V | tail -n 1)"
"$PERF" script -i "$DIR/perf.data" 2>/dev/null \
  | python3 "$HOME/groundstation/tools/flamegraph.py" --svg "$DIR/flame.svg" \
      --folded "$DIR/stacks.folded" --title "$TITLE" --top "$TOP" | tee "$DIR/hot.txt"
