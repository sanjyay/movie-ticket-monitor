#!/usr/bin/env bash
# Sourced by the installer. Render only exact Playwright executable paths.
render_chromium_policy() {
    local chrome=$1 headless=$2 prefix
    prefix='/opt/movie-ticket-monitor/releases/[0-9a-f]{40}/\.venv/browsers'
    if [[ ! $chrome =~ ^$prefix/chromium-[0-9]+/chrome-linux(64|-arm64)/chrome$ ||
          ! $headless =~ ^$prefix/chromium_headless_shell-[0-9]+/chrome-headless-shell-linux(64|-arm64)/chrome-headless-shell$ ||
          ${chrome%/chromium-*} != "${headless%/chromium_headless_shell-*}" ]]; then
        echo 'Unexpected Playwright browser paths. Review the sandbox policy for this build.' >&2
        return 2
    fi
    cat <<POLICY
abi <abi/4.0>,
include <tunables/global>

profile movie-ticket-monitor-chrome $chrome flags=(unconfined) {
  userns,
}

profile movie-ticket-monitor-headless $headless flags=(unconfined) {
  userns,
}
POLICY
}

check_root_owned_browser() {
    local path=$1 metadata owner mode
    [[ -x $path && -f $path ]] || return 1
    while [[ $path != / ]]; do
        [[ ! -L $path ]] || return 1
        metadata=$(stat -c '%u %a' -- "$path") || return 1
        read -r owner mode <<< "$metadata"
        [[ $owner == 0 ]] && (( (8#$mode & 022) == 0 )) || return 1
        path=${path%/*}
        [[ -n $path ]] || path=/
    done
}

install_chromium_policy() (
    set -euo pipefail
    local release=$1 owner=$2 temporary
    local browsers="$1/.venv/browsers"
    local target=/etc/apparmor.d/movie-ticket-monitor
    local -a chrome headless
    shopt -s nullglob
    chrome=("$browsers"/chromium-*/chrome-linux*/chrome)
    headless=("$browsers"/chromium_headless_shell-*/chrome-headless-shell-linux*/chrome-headless-shell)
    if (( ${#chrome[@]} != 1 || ${#headless[@]} != 1 )) ||
       ! check_root_owned_browser "${chrome[0]}" ||
       ! check_root_owned_browser "${headless[0]}"; then
        echo 'Chromium paths must be unique and protected from writes by unprivileged users.' >&2
        exit 1
    fi
    temporary=$(mktemp /etc/apparmor.d/.movie-ticket-monitor.XXXXXXXX)
    trap 'rm -f -- "$temporary"' EXIT
    render_chromium_policy "${chrome[0]}" "${headless[0]}" > "$temporary"
    chmod 0644 "$temporary"
    apparmor_parser -Q -K "$temporary"
    apparmor_parser -r -K "$temporary"
    echo 'Checking that Chromium can start with its sandbox as the service user.'
    if ! runuser -u "$owner" -- env HOME=/var/lib/movie-ticket-monitor \
        PLAYWRIGHT_BROWSERS_PATH="$browsers" \
        "$release/.venv/bin/python" - <<'PYTHON'
from playwright.sync_api import sync_playwright

with sync_playwright() as playwright:
    browser = playwright.chromium.launch(chromium_sandbox=True, timeout=15_000)
    browser.close()
PYTHON
    then
        if [[ -f $target ]]; then
            apparmor_parser -r -K "$target"
        else
            apparmor_parser -R -K "$temporary"
        fi
        echo 'Sandboxed Chromium failed to start. The release was not activated.' >&2
        exit 1
    fi
    mv -Tf -- "$temporary" "$target"
)
