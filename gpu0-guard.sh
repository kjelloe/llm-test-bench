#!/usr/bin/env bash
# gpu0-guard.sh PID — while PID (a benchmark on a 3090) runs, check Windows' NVIDIA driver log every 60 s; on a new error on the
# NVIDIA GPU (\Device\Video12 is the driver's name for all of them; the event's GPUID tells which: 100 = the lane's 4090) stop PID's
# process group and say so. Since 2026-12-17 every 4090 error
# (nvlddmkm 13 FECS / 153 TDR) came while a 3090 worked, and the lane's engine aborted after them (2026-12-20 outage).
set -uo pipefail
P=$1; START=$(date '+%Y-%m-%dT%H:%M:%S'); DEV=${GPU0_DEVICE:-'\Device\Video12'}
count() {
    timeout 60 powershell.exe -NoProfile -Command "@(Get-WinEvent -FilterHashtable @{LogName='System'; ProviderName='nvlddmkm'; StartTime=[datetime]'$START'} -ErrorAction SilentlyContinue | Where-Object { \$_.Properties[0].Value -eq '$DEV' }).Count" 2>/dev/null | tr -dc '0-9'
}
echo "$(date '+%F %T') gpu0-guard: watching pid $P for 4090 driver errors since $START"
while kill -0 "$P" 2>/dev/null; do
    sleep 60
    n=$(count); [ -z "$n" ] && continue
    if [ "$n" -gt 0 ]; then
        echo "$(date '+%F %T') gpu0-guard: $n NVIDIA driver error(s) on the 4090 since $START: stopping pid $P's group"
        kill -- -"$(ps -o pgid= -p "$P" | tr -d ' ')" 2>/dev/null || kill "$P"
        exit 3
    fi
done
echo "$(date '+%F %T') gpu0-guard: pid $P ended, no 4090 driver errors"
