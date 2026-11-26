#!/usr/bin/env bash
set -euo pipefail
umask 077
export DISPLAY=:99
export XAUTHORITY=/run/movie-ticket-display/Xauthority
if [[ ${1:-} == --wait ]]; then
    for ((i=0; i<50; i++)); do
        if timeout 1 xdpyinfo >/dev/null 2>&1; then exit 0; fi
        sleep 0.2
    done
    echo 'Private X display is unavailable.' >&2
    exit 1
fi
touch "$XAUTHORITY"
xauth -f "$XAUTHORITY" add "$DISPLAY" . "$(mcookie)"
Xvfb "$DISPLAY" -screen 0 1920x1080x24 -auth "$XAUTHORITY" -nolisten tcp &
display_pid=$!
manager_pid=''
cleanup() {
    if [[ -n $manager_pid ]]; then kill "$manager_pid" 2>/dev/null || true; fi
    kill "$display_pid" 2>/dev/null || true
    wait || true
}
trap cleanup EXIT
trap 'exit 0' TERM INT
bash "$0" --wait
openbox &
manager_pid=$!
wait -n "$display_pid" "$manager_pid" || true
exit 1
