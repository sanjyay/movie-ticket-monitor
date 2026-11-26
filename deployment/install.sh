#!/usr/bin/env bash
set -euo pipefail
umask 022

if [[ ${1:-} != --install-ubuntu || $# != 2 || ! $2 =~ ^[a-f0-9]{40}$ ]]; then
    echo 'Usage: sudo bash deployment/install.sh --install-ubuntu <reviewed-full-commit>' >&2
    exit 2
fi
. /etc/os-release
if [[ $ID != ubuntu || ( $VERSION_ID != 24.04 && $VERSION_ID != 26.04 ) || $EUID != 0 ]]; then
    echo 'This installer requires Ubuntu 24.04 or 26.04 and explicit administrator access.' >&2
    exit 2
fi

commit=$2
source_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
source "$source_dir/deployment/apparmor.sh"
root=/opt/movie-ticket-monitor
release="$root/releases/$commit"
owner=movie-ticket
caller=${SUDO_USER:-root}
runuser -u "$caller" -- git -C "$source_dir" cat-file -e "$commit^{commit}"
exec 9>/run/lock/movie-ticket-monitor-install.lock
flock -n 9 || { echo 'Another installer or uninstaller is running.' >&2; exit 1; }
if systemctl is-active --quiet movie-ticket-monitor.service ||
   systemctl is-active --quiet movie-ticket-display.service ||
   systemctl is-active --quiet movie-ticket-remote-desktop.service; then
    echo 'Stop all three movie monitor units before installing or switching releases.' >&2
    exit 1
fi

echo 'Installing Ubuntu dependencies, creating the service account, and preparing the reviewed release.'
apt-get update
apt-get install -y python3 python3-venv xvfb xauth x11-utils openbox x11vnc git apparmor libatomic1
if ! id "$owner" >/dev/null 2>&1; then
    useradd --system --user-group --home-dir /var/lib/movie-ticket-monitor --shell /usr/sbin/nologin "$owner"
fi
install -d -o "$owner" -g "$owner" -m 0700 /var/lib/movie-ticket-monitor /var/log/movie-ticket-monitor
install -d -o root -g "$owner" -m 0750 /etc/movie-ticket-monitor
install -d -o root -g root -m 0755 "$root" "$root/releases"
if [[ ! -f $release/.installed ]]; then
    if [[ -e $release ]]; then
        echo "An incomplete release exists at $release. Inspect and move it before retrying." >&2
        exit 1
    fi
    install -d -m 0755 "$release"
    runuser -u "$caller" -- git -C "$source_dir" archive "$commit" | tar --no-same-owner -xf - -C "$release"
    python3 -m venv "$release/.venv"
    "$release/.venv/bin/python" -m pip install -r "$release/requirements.txt"
    "$release/.venv/bin/python" -m playwright install-deps chromium
    PLAYWRIGHT_BROWSERS_PATH="$release/.venv/browsers" "$release/.venv/bin/python" -m playwright install chromium
    touch "$release/.installed"
fi
# Load the exact paths for the selected release, including when rolling back.
install_chromium_policy "$release" "$owner"
if [[ ! -e /etc/movie-ticket-monitor/.env ]]; then
    sed \
        -e 's|^BROWSER_PROFILE_PATH=.*|BROWSER_PROFILE_PATH=/var/lib/movie-ticket-monitor/browser_profile|' \
        -e 's|^STATE_DB_PATH=.*|STATE_DB_PATH=/var/lib/movie-ticket-monitor/state.db|' \
        -e 's|^CONTROL_SOCKET_PATH=.*|CONTROL_SOCKET_PATH=/run/movie-ticket-monitor/control.sock|' \
        -e 's|^LOG_DIRECTORY=.*|LOG_DIRECTORY=/var/log/movie-ticket-monitor|' \
        -e 's|^ARTIFACT_DIRECTORY=.*|ARTIFACT_DIRECTORY=/var/lib/movie-ticket-monitor/artifacts|' \
        "$release/.env.example" |
        install -o root -g "$owner" -m 0640 /dev/stdin /etc/movie-ticket-monitor/.env
fi
for unit in "$release"/deployment/systemd/*.service; do
    install -o root -g root -m 0644 "$unit" /etc/systemd/system/
done
tmp_link="$root/.current.$$"
trap 'rm -f -- "$tmp_link"' EXIT
ln -s -- "$release" "$tmp_link"
mv -Tf -- "$tmp_link" "$root/current"
systemctl daemon-reload
echo "Installed $commit. Configure and validate the service before starting or enabling it."
