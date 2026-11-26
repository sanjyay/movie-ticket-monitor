#!/usr/bin/env bash
set -euo pipefail
if [[ $EUID != 0 || ${1:-} != --remove-units || $# != 1 ]]; then
    echo 'Usage: sudo bash deployment/uninstall.sh --remove-units' >&2
    exit 2
fi
exec 9>/run/lock/movie-ticket-monitor-install.lock
flock -n 9 || { echo 'Another installer or uninstaller is running.' >&2; exit 1; }
for unit in movie-ticket-monitor movie-ticket-remote-desktop movie-ticket-display; do
    if [[ -f /etc/systemd/system/$unit.service ]]; then
        systemctl disable --now "$unit.service"
        rm -- "/etc/systemd/system/$unit.service"
    fi
done
policy=/etc/apparmor.d/movie-ticket-monitor
if [[ -f $policy ]]; then
    profiles=/sys/kernel/security/apparmor/profiles
    if [[ ! -r $profiles ]]; then
        echo 'Cannot verify AppArmor profile state. Leaving the policy file in place.' >&2
        exit 1
    fi
    if grep -Eq '^movie-ticket-monitor-(chrome|headless) ' "$profiles"; then
        apparmor_parser -R -K "$policy"
    fi
    rm -- "$policy"
fi
systemctl daemon-reload
echo 'Units and Chromium sandbox rules removed. Releases, service account, configuration, logs and runtime data are preserved.'
