#!/usr/bin/env bash
# Run a GPU benchmark in a quiet window of llm-service-provider's local lane, which holds every GPU on this rig.
#
# usage: ./lanes-window.sh [--idle MIN] [--poll S] -- ./run.sh ...
#
# Waits until no helper request has reached the lane for MIN minutes (default 30; `llmctl idle`), stops the
# backend, runs the command, and starts the backend again however the command ends (also on Ctrl-C). A helper
# that comes back meanwhile gets 503 until then. When the backend is not running at the start, it is left alone.
#
# The command runs in its own session: a signal to this script (Ctrl-C, `kill`, or `timeout`, which signals the whole
# process group) is passed on to the command, which gets LANES_GRACE seconds (default 120) to end before SIGKILL; the
# backend is started only after the command is gone (its llama-server held the GPUs for ~50 s), from a session of its
# own so the same group signal cannot kill the restart. On 2026-12-31 a `timeout` on this script killed its restart
# and the lane stayed down five hours.
# LLMCTL overrides the llmctl path (tests).
set -uo pipefail
LLMCTL=${LLMCTL:-$HOME/GIT/llm-service-provider/bin/llmctl}
GRACE=${LANES_GRACE:-120}
IDLE=30 POLL=60
while [ $# -gt 0 ]; do
    case "$1" in
        --idle) IDLE=$2; shift 2 ;;
        --poll) POLL=$2; shift 2 ;;
        --) shift; break ;;
        *) break ;;
    esac
done
[ $# -gt 0 ] || { echo "usage: $0 [--idle MIN] [--poll S] -- command..." >&2; exit 2; }

running() {
    local u
    for u in $("$LLMCTL" units); do systemctl is-active --quiet "$u.service" && return 0; done
    return 1
}

restart() {
    trap '' TERM INT HUP
    setsid "$LLMCTL" start </dev/null || echo "[lanes] restart FAILED: run $LLMCTL start (power limits? clocks?)" >&2
}

end_command() {
    local i
    kill -TERM -- "-$CHILD" 2>/dev/null
    for ((i = 0; i < GRACE; i++)); do kill -0 "$CHILD" 2>/dev/null || return 0; sleep 1; done
    echo "[lanes] command still running after ${GRACE}s: SIGKILL" >&2
    kill -KILL -- "-$CHILD" 2>/dev/null
    wait "$CHILD" 2>/dev/null
}

on_signal() {
    trap '' TERM INT HUP
    echo "[lanes] $1: ending the command, then starting the backend" >&2
    end_command
    restart
    exit "$2"
}

if ! running; then
    echo "[lanes] backend not running; running the command without touching it"
    exec "$@"
fi
until "$LLMCTL" idle "$IDLE"; do sleep "$POLL"; done
"$LLMCTL" stop || { echo "[lanes] could not stop the backend" >&2; exit 1; }
echo "[lanes] backend stopped for: $*"
setsid "$@" <&0 &
CHILD=$!
trap 'on_signal SIGTERM 143' TERM
trap 'on_signal SIGINT 130' INT
trap 'on_signal SIGHUP 129' HUP
wait "$CHILD"
rc=$?
restart
exit "$rc"
