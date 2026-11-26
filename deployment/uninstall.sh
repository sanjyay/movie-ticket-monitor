#!/usr/bin/env bash
set -euo pipefail
if [[ $EUID != 0 || ${1:-} != --remove-units || $# != 1 ]]; then
    echo 'Usage: sudo bash deployment/uninstall.sh --remove-units' >&2
    exit 2
fi
for unit in movie-ticket-monitor movie-ticket-remote-desktop movie-ticket-display; do
    if [[ -f /etc/systemd/system/$unit.service ]]; then
        systemctl disable --now "$unit.service"
        rm -- "/etc/systemd/system/$unit.service"
    fi
done
systemctl daemon-reload
echo 'Units removed. Releases, service account, configuration, logs and runtime data are preserved.'
