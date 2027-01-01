#!/usr/bin/env bash
set -euo pipefail

dir="${1:-data/load}"
mkdir -p "$dir"

while true; do
  sleep $((60 - $(date +%s) % 60))
  file="$dir/$(date -u +%F).csv"
  [ -e "$file" ] || echo "time,cpu_seconds,steal_seconds,available_mb,swap_used_mb,disk_free_mb" > "$file"
  cpu=$(awk '/^cpu /{printf "%.2f,%.2f", ($2 + $3 + $4 + $7 + $8) / 100, $9 / 100}' /proc/stat)
  memory=$(awk '/^MemAvailable/{a = $2} /^SwapTotal/{t = $2} /^SwapFree/{f = $2}
    END{printf "%d,%d", a / 1024, (t - f) / 1024}' /proc/meminfo)
  disk=$(df -Pm / | awk 'NR == 2{print $4}')
  echo "$(date -u +%FT%TZ),$cpu,$memory,$disk" >> "$file"
done
