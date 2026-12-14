#!/usr/bin/env bash
# Fetch current TLEs from CelesTrak's GP service into config/tle/<NORAD>.tle.
# Usage: fetch_tle.sh NORAD [NORAD ...]
set -uo pipefail
DIR="${TLE_DIR:-$HOME/groundstation/config/tle}"; mkdir -p "$DIR"   # TLE_DIR=... to keep older sets
for id in "$@"; do
  out="$DIR/$id.tle"
  body=$(curl -sS --max-time 20 "https://celestrak.org/NORAD/elements/gp.php?CATNR=$id&FORMAT=TLE")
  if echo "$body" | grep -q "^1 "; then
    { echo "# fetched $(date -u +%Y-%m-%dT%H:%M:%SZ) from celestrak.org gp.php?CATNR=$id"; echo "$body" | tr -d '\r'; } >"$out"
    echo "$id: $(echo "$body" | head -n 1 | sed 's/ *$//')  epoch $(echo "$body" | sed -n 2p | cut -c19-32)"
  else
    echo "$id: no TLE ($(echo "$body" | head -c 80))"
  fi
done
