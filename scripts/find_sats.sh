#!/usr/bin/env bash
# Show the gr_satellites SatYAML entries (name, NORAD, modulation, baud) for the
# satellites in our recording set.
set -euo pipefail
gr_satellites --version 2>&1 | head -1
Y=$(python3 -c 'import satellites, os; print(os.path.join(os.path.dirname(satellites.__file__), "satyaml"))' 2>/dev/null || true)
[ -d "$Y" ] || Y=$(dirname "$(find / -name 'FUNcube-1.yml' -path '*satyaml*' 2>/dev/null | head -1)")
echo "satyaml dir: $Y"
for pat in FUNcube-1 AU02 GOMX-1 TY-2 TY2 'TY 2'; do
  for f in $(grep -l -i "^name: *$pat\$" "$Y"/*.yml 2>/dev/null || true); do
    echo "== $f"
    grep -E "^name:|^norad:|modulation:|baudrate:|deviation:|framing:|af_carrier:" "$f" | head -12
  done
done
