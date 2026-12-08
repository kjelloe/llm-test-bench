#!/usr/bin/env bash
set -euo pipefail

_SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# ── Console logging ───────────────────────────────────────────────────────────
# Skipped when called from compare.sh (BENCH_NO_LOG=1) to avoid double-logging.
if [[ "${BENCH_NO_LOG:-0}" -eq 0 ]]; then
    _LOG_DIR="$_SCRIPT_DIR/logs"
    mkdir -p "$_LOG_DIR"
    _log_num=0
    for _f in "$_LOG_DIR"/run-[0-9]*.log; do
        [[ -f "$_f" ]] || continue
        _n="${_f##*/run-}"; _n="${_n%.log}"
        [[ "$_n" =~ ^[0-9]+$ ]] && [[ "10#$_n" -gt "$_log_num" ]] && _log_num=$(( 10#$_n )) || true
    done
    # parallel runs (hosted models) start in the same second: claim the number with noclobber, swap the symlink atomically
    while _log_num=$(( _log_num + 1 )); _LOG_FILE="$_LOG_DIR/run-$(printf '%02d' "$_log_num").log"; ! ( set -C; : > "$_LOG_FILE" ) 2>/dev/null; do :; done
    exec > >(tee "$_LOG_FILE") 2>&1
    ls -t "$_LOG_DIR"/run-[0-9]*.log 2>/dev/null | tail -n +11 | xargs -r rm -f
    ln -s "$(basename "$_LOG_FILE")" "$_LOG_DIR/.run-latest.$$" && mv -fT "$_LOG_DIR/.run-latest.$$" "$_LOG_DIR/run-latest.log"
fi

# temp files on the main disk: /tmp under WSL is a RAM disk other jobs fill (2026-12-08: a full /tmp failed every C# task)
if [[ -z "${TMPDIR:-}" ]]; then export TMPDIR="$HOME/.cache/bench-tmp"; mkdir -p "$TMPDIR"; fi

_RUN_START=$(date +%s)
echo "Started: $(date '+%Y-%m-%d %H:%M:%S')"

VENV=".venv"

if [[ ! -d "$VENV" ]]; then
  echo "Creating virtual environment..."
  python3 -m venv "$VENV"
fi

# Debian/Ubuntu's python3-venv omits pip unless python3-pip is installed at the OS level — bootstrap
# it here the same way install.sh does, instead of letting the pip call below fail confusingly.
if [[ ! -x "$VENV/bin/pip" ]]; then
  "$VENV/bin/python3" -m ensurepip --upgrade &>/dev/null || {
    echo "pip is missing from $VENV and ensurepip failed — install it and recreate the venv:" >&2
    echo "  sudo apt-get install -y python3-pip && rm -rf $VENV" >&2
    exit 1
  }
fi

source "$VENV/bin/activate"

"$VENV/bin/python3" -m pip install --quiet -r requirements.txt

# ── Strip run.sh's own flags before forwarding args to bench.py ─────────────
# --no-hwmonitor; --lock-clocks (= BENCH_LOCK_CLOCKS=auto, see the clock block below)
_NO_HWMONITOR=0
_PASSTHROUGH=()
for _arg in "$@"; do
    if [[ "$_arg" == "--no-hwmonitor" ]]; then
        _NO_HWMONITOR=1
    elif [[ "$_arg" == "--lock-clocks" ]]; then
        BENCH_LOCK_CLOCKS=auto
    else
        _PASSTHROUGH+=("$_arg")
    fi
done
set -- "${_PASSTHROUGH[@]+"${_PASSTHROUGH[@]}"}"

# --backend mlx: the model runs in an mlx-lm server elsewhere (often a Mac), so this machine's NVIDIA checks (power
# limits, clock lock, hwmonitor's GPU watchdog) say nothing about it and are skipped.
# --backend openrouter: the same, a hosted API.
_MLX=0
[[ "${BENCH_BACKEND:-}" == "mlx" || "${BENCH_BACKEND:-}" == "openrouter" ]] && _MLX=1
_prev=""
for _arg in "$@"; do
    [[ "$_arg" == "--backend=mlx" || "$_arg" == "--backend=openrouter" || ( "$_prev" == "--backend" && ( "$_arg" == "mlx" || "$_arg" == "openrouter" ) ) ]] && _MLX=1
    [[ "$_prev" == "--backend" && "$_arg" != "mlx" && "$_arg" != "openrouter" ]] && _MLX=0
    _prev="$_arg"
done

# ── GPU mode ─────────────────────────────────────────────────────────────────
# Source .gpu-mode if present (written by gpu-mode.sh).
# single-GPU mode: export CUDA_VISIBLE_DEVICES (inherited by all backends) and
# pass --single-gpu so bench.py can strip tensor_split for llama-server.
_GPU_ARGS=()
if [[ -f "$_SCRIPT_DIR/.gpu-mode" ]]; then
    # shellcheck source=/dev/null
    source "$_SCRIPT_DIR/.gpu-mode"
    if [[ "${GPU_SINGLE_INDEX:-"-1"}" != "-1" ]]; then
        export CUDA_VISIBLE_DEVICES="${GPU_SINGLE_INDEX}"
        if [[ ! " $* " =~ " --single-gpu " ]]; then
            _GPU_ARGS=(--single-gpu "${GPU_SINGLE_INDEX}")
        fi
    fi
fi

# ── Power-limit safety check (multi-GPU, 3+ cards) ───────────────────────────
# nvidia-smi power limits reset to hardware default on every reboot and are NOT
# applied automatically by this repo — see ./powerlimit.sh and hw-upgrade-july-2026.md
# (2026-08-29 incident: unexplained hard crash during sustained 3-GPU compute-bound
# testing; power limits could not be confirmed in effect at the time). Abort rather
# than risk uncapped GPUs pulling combined power the PSU wasn't sized for.
# Override MAX_PSU_WATT if your PSU differs from the 1200W this repo was built around;
# SKIP_POWER_CHECK=1 bypasses the check entirely for advanced/known-safe setups.
if [[ "$_MLX" -eq 0 && "${GPU_SINGLE_INDEX:-"-1"}" == "-1" && "${SKIP_POWER_CHECK:-0}" -ne 1 ]]; then
    python3 "$_SCRIPT_DIR/lib/power_check.py" "${MAX_PSU_WATT:-1200}" "${SYSTEM_OVERHEAD_WATT:-175}" || exit 1
fi

# ── Pre-flight: other work competing for CPU/GPU (added 2026-10-09) ─────────
# Warns about processes using >50% of a core and GPUs already holding >3 GB of VRAM (e.g. a
# stuck Unity smoke test, a leftover llama-server). BENCH_ABORT_ON_BUSY=1 aborts instead.
# In multi-GPU mode it also warns when the GPU core clocks are not locked (2026-10-12).
_LOAD_ARGS=()
[[ "$_MLX" -eq 0 && "${GPU_SINGLE_INDEX:-"-1"}" == "-1" ]] && _LOAD_ARGS=(--multi-gpu)
python3 "$_SCRIPT_DIR/lib/load_check.py" "${_LOAD_ARGS[@]+"${_LOAD_ARGS[@]}"}" || exit 1

# ── GPU core clock lock for multi-GPU runs (2026-10-14) ─────────────────────
# A layer split decodes ~7x slower on long answers when the driver downclocks idle GPUs (Known Issues in CLAUDE.md).
# BENCH_LOCK_CLOCKS: prompt (default) prints how to lock; auto (or --lock-clocks) locks now through gpuclock.sh — under
# WSL an elevated PowerShell, so a UAC prompt on the Windows desktop; off skips the check. Single-GPU runs skip it.
if [[ "$_MLX" -eq 0 && "${GPU_SINGLE_INDEX:-"-1"}" == "-1" && "${BENCH_LOCK_CLOCKS:-prompt}" != "off" ]] && command -v nvidia-smi >/dev/null \
   && [[ $(nvidia-smi -L 2>/dev/null | wc -l) -gt 1 ]] && ! "$_SCRIPT_DIR/gpuclock.sh" status >/dev/null; then
    if [[ "${BENCH_LOCK_CLOCKS:-prompt}" == "auto" ]]; then
        "$_SCRIPT_DIR/gpuclock.sh" lock || echo "[clocks] not locked; continuing (multi-GPU decode will be slow)"
    else
        echo "[clocks] multi-GPU run with unlocked GPU core clocks. Lock them now with:  ./gpuclock.sh lock"
        echo "         (or rerun with --lock-clocks / BENCH_LOCK_CLOCKS=auto; the command alone: ./gpuclock.sh lock --print)"
    fi
fi

# ── Launch bench.py in background ────────────────────────────────────────────
python3 bench.py "${_GPU_ARGS[@]+"${_GPU_ARGS[@]}"}" "$@" &
_BENCH_PID=$!

# ── Start hwmonitor in background ────────────────────────────────────────────
# Quiet mode: data lines go to log only; WARN/CRIT/OK appear on stderr.
# Skipped if --no-hwmonitor passed or hwmonitor.py not found.
_HW_PID=""
if [[ "$_NO_HWMONITOR" -eq 0 && "$_MLX" -eq 0 && -x "$_SCRIPT_DIR/hwmonitor/hwmonitor.py" ]]; then
    mkdir -p "$_SCRIPT_DIR/output"
    _HW_LOG="$_SCRIPT_DIR/output/hwmonitor-$(date '+%Y%m%d-%H%M%S').log"
    python3 "$_SCRIPT_DIR/hwmonitor/hwmonitor.py" \
        --pid "$_BENCH_PID" \
        --quiet \
        --log "$_HW_LOG" &
    _HW_PID=$!
    echo "[hwmonitor] started — log: $_HW_LOG"
fi

# ── Wait for bench.py; preserve its exit code ────────────────────────────────
wait "$_BENCH_PID" && _BENCH_EXIT=0 || _BENCH_EXIT=$?

# ── Stop hwmonitor ───────────────────────────────────────────────────────────
if [[ -n "$_HW_PID" ]]; then
    kill "$_HW_PID" 2>/dev/null || true
    wait "$_HW_PID" 2>/dev/null || true
    echo "[hwmonitor] stopped"
    if [[ -f "$_HW_LOG" ]]; then
        python3 - "$_HW_LOG" <<'PYEOF'
import sys, re
from collections import defaultdict
core = defaultdict(list)
jct  = defaultdict(list)
n = 0
with open(sys.argv[1]) as fh:
    for line in fh:
        if not re.match(r'^\d{2}:\d{2}:\d{2}', line):
            continue
        n += 1
        for m in re.finditer(r'GPU(\d+)\[[^\]]+\]\s+(\d+)°C(?:\s+jct:(\d+)°C)?', line):
            idx = m.group(1)
            core[idx].append(float(m.group(2)))
            if m.group(3):
                jct[idx].append(float(m.group(3)))
if not core:
    sys.exit(0)
parts = []
for idx in sorted(core):
    v = core[idx]
    parts.append(f'GPU{idx} core {min(v):.0f}/{sum(v)/len(v):.0f}/{max(v):.0f}°C')
    if idx in jct:
        v = jct[idx]
        parts.append(f'GPU{idx} jct {min(v):.0f}/{sum(v)/len(v):.0f}/{max(v):.0f}°C')
print(f'[hwmonitor] temps (min/avg/max, {n} samples): ' + '  '.join(parts))
PYEOF
    fi
fi

_ELAPSED=$(( $(date +%s) - _RUN_START ))
printf "Total runtime: %02d:%02d:%02d\n" $((_ELAPSED/3600)) $(((_ELAPSED%3600)/60)) $((_ELAPSED%60))

exit "$_BENCH_EXIT"
