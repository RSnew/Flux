#!/usr/bin/env bash
set -euo pipefail

PID_TO_CHECK="${1:-${RESOURCE_PID:-$$}}"
DISK_PATHS=("/Volumes/Mac" "/System/Volumes/Data")

echo "resource_budget_check_v1"
echo "timestamp_utc=$(date -u '+%Y-%m-%dT%H:%M:%SZ')"

echo
echo "[disk]"
for path in "${DISK_PATHS[@]}"; do
  echo "path=${path}"
  if [[ -e "${path}" ]]; then
    df -H "${path}" | awk 'NR == 1 || NR == 2 {print}'
  else
    echo "status=missing"
  fi
done

echo
echo "[rss]"
echo "pid=${PID_TO_CHECK}"
if ps -o pid=,rss=,comm= -p "${PID_TO_CHECK}" >/dev/null 2>&1; then
  ps -o pid=,rss=,comm= -p "${PID_TO_CHECK}" | awk '
    NR == 1 {
      rss_kib = $2
      printf "rss_kib=%s\n", rss_kib
      printf "rss_mib=%.3f\n", rss_kib / 1024
      $1=""; $2="";
      sub(/^ +/, "");
      printf "command=%s\n", $0
    }
  '
else
  echo "status=pid_unavailable"
fi

echo
echo "[memory pressure]"
if command -v memory_pressure >/dev/null 2>&1; then
  memory_pressure -Q 2>/dev/null | awk 'NF {print; found=1} END {if (!found) print "status=empty"}'
elif command -v vm_stat >/dev/null 2>&1; then
  echo "status=memory_pressure_unavailable"
  vm_stat | awk 'NR <= 8 {print}'
else
  echo "status=unavailable"
fi

echo
echo "[swap usage]"
if command -v sysctl >/dev/null 2>&1 && sysctl -n vm.swapusage >/dev/null 2>&1; then
  sysctl -n vm.swapusage
elif [[ -r /proc/swaps ]]; then
  cat /proc/swaps
else
  echo "status=unavailable"
fi

echo
echo "[page cache]"
if command -v vm_stat >/dev/null 2>&1; then
  vm_stat | awk '
    /Pages inactive/ {print}
    /Pages speculative/ {print}
    /Pages purgeable/ {print}
    /File-backed pages/ {print}
    /Pages occupied by compressor/ {print}
  '
elif [[ -r /proc/meminfo ]]; then
  awk '/^Cached:|^Buffers:|^SwapCached:|^Active\\(file\\):|^Inactive\\(file\\):/ {print}' /proc/meminfo
else
  echo "status=unavailable"
fi
