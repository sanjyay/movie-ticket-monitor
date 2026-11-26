# Ubuntu 24.04 and 26.04 deployment handoff

The installer accepts Ubuntu 24.04 and 26.04 LTS. On Ubuntu 26.04.1 x86_64,
44 fixture tests passed with sandboxed Chromium under Xvfb. On the target
server, commit `e823788` passed installation, headed fixture polling, systemd
restart, control socket, and localhost-only VNC listener checks. Boot startup
and a VNC client session through the SSH tunnel remain unverified. BookMyShow is disabled. District's scheduled mode requires approved access. The steps below can validate the service with a loopback simulator
without checking live inventory. Production installation, host changes, live
provider testing, and test pushes require the appropriate authorization.

## Inspect the release

Clone the private repository using your authorized GitHub identity. Review
the exact commit from a clean checkout.

```sh
git clone git@github.com:sanjyay/movie-ticket-monitor.git
cd movie-ticket-monitor
git checkout --detach <reviewed-commit>
git status --short
git rev-parse HEAD
cat /etc/os-release
uname -m
```

The installer uses the distribution Python (3.12 on Ubuntu 24.04 and 3.14
on Ubuntu 26.04). It installs Playwright's system dependencies, AppArmor,
Xvfb, Xauthority tools, Openbox, and x11vnc, and creates the
unprivileged `movie-ticket` account. It installs systemd units and runs
`daemon-reload`. The commit is archived into a root-owned release with its own
virtual environment and browser binaries. Runtime data, browser profiles, and
existing configuration persist across installs. Units are installed without
activation.

## Install and configure after authorization

```sh
sudo bash deployment/install.sh --install-ubuntu "$(git rev-parse HEAD)"
sudoedit /etc/movie-ticket-monitor/.env
sudo systemd-analyze verify /etc/systemd/system/movie-ticket-{display,remote-desktop,monitor}.service
```

Set the target and your preferences in `/etc/movie-ticket-monitor/.env`.
For initial validation keep the reference target, read-only mode, and the
reserved example ntfy URL. Use `HEADLESS=false` to verify the display.
Set a real private topic and token only when ready to send alerts.
The root-owned env file has mode 0640 and is readable by the dedicated service
group. Keep group membership limited. The installer sets these runtime paths.

| Purpose | Path |
| --- | --- |
| Active release | `/opt/movie-ticket-monitor/current` |
| Browser profile | `/var/lib/movie-ticket-monitor/browser_profile` |
| State database | `/var/lib/movie-ticket-monitor/state.db` |
| Logs | `/var/log/movie-ticket-monitor` |
| Control socket | `/run/movie-ticket-monitor/control.sock` |
| Xauthority | `/run/movie-ticket-display/Xauthority` |

For the reference test, start this loopback fixture server in a separate SSH
terminal. Its working directory can be the checkout.

```sh
python3 -m http.server 8765 --bind 127.0.0.1 --directory tests/fixtures
```

Prepare a private desktop and verify the browser in the dedicated user account.

```sh
sudo systemctl start movie-ticket-display.service
sudo -u movie-ticket x11vnc -storepasswd /var/lib/movie-ticket-monitor/vnc.pass
sudo chmod 0600 /var/lib/movie-ticket-monitor/vnc.pass
sudo systemctl start movie-ticket-remote-desktop.service
sudo ss -ltnp '( sport = :5900 )'
```

Confirm VNC binds only to IPv4 or IPv6 loopback and that no X11 or Chromium
debugging TCP port is exposed. Use the SSH tunnel below before opening the
session. The installer checks that the browser executables and their parent
directories are root-owned and protected from unprivileged writes. It then loads
two AppArmor rules granting namespace access to those exact paths and verifies
sandboxed headless Chromium as `movie-ticket` before switching the active
release. It saves the rules in `/etc/apparmor.d/movie-ticket-monitor` for reboot.
If that startup check fails, the installer restores the prior policy or unloads
the new test policy. Inspect the exact executable and any kernel-journal denial
before trying again. The server-wide namespace restriction remains in effect.
[Chromium AppArmor guidance](https://chromium.googlesource.com/chromium/src/+/main/docs/security/apparmor-userns-restrictions.md).


## Session and foreground checks

Set a shell function on the server for consistent ownership and paths.

```sh
movie_python() {
    sudo -u movie-ticket env \
        HOME=/var/lib/movie-ticket-monitor \
        XAUTHORITY=/run/movie-ticket-display/Xauthority \
        PLAYWRIGHT_BROWSERS_PATH=/opt/movie-ticket-monitor/current/.venv/browsers \
        /opt/movie-ticket-monitor/current/.venv/bin/python "$@"
}
cd /opt/movie-ticket-monitor/current
movie_python main.py --env-file /etc/movie-ticket-monitor/.env --check-config
movie_python main.py --env-file /etc/movie-ticket-monitor/.env --dry-run
movie_python session_init.py --env-file /etc/movie-ticket-monitor/.env
```

Keep the monitor stopped during session initialization. On the reference
fixture, open and close the browser through VNC. When a permitted provider
adapter is available, sign in and complete any required verification there
manually. Close the initialization browser cleanly and repeat the check to
confirm the profile persists. A diagnostic poll sets the next eligible poll
time. Wait for that deadline before a second diagnostic or service check.

When authorized to issue one labelled push, point the configuration at the
private topic, subscribe on the phone, and run:

```sh
movie_python main.py --env-file /etc/movie-ticket-monitor/.env --test-alert
```

Record HTTP acceptance and phone receipt separately. Then validate the service
with the fixture and approved notification configuration. Starting monitoring
can generate availability alerts on its configured topic.

```sh
sudo systemctl start movie-ticket-monitor.service
sudo systemctl status movie-ticket-monitor.service
sudo journalctl -u movie-ticket-monitor.service -n 50 --no-pager
movie_python main.py --env-file /etc/movie-ticket-monitor/.env --status
movie_python main.py --env-file /etc/movie-ticket-monitor/.env --health
movie_python main.py --env-file /etc/movie-ticket-monitor/.env --metrics
movie_python control.py --env-file /etc/movie-ticket-monitor/.env pause
movie_python control.py --env-file /etc/movie-ticket-monitor/.env resume
sudo systemctl restart movie-ticket-monitor.service
```

The fixture HTTP server runs only while that terminal is open. For a reboot
test with the simulator, establish an authorized persistent loopback fixture
server or start the fixture server after boot and verify recovery. Enable the
actual service for reboot only once its dependencies and configured provider
have been verified.

```sh
sudo systemctl enable movie-ticket-monitor.service
# Optional remote access after validating its authorization and loopback binding.
sudo systemctl enable movie-ticket-remote-desktop.service
sudo systemctl disable --now movie-ticket-monitor.service movie-ticket-remote-desktop.service
sudo systemctl stop movie-ticket-display.service
```

The monitor starts the display as a dependency. Restart dependent units if a
display failure takes them down. Recheck that paused and unresolved states
survive changes and no checkout starts automatically after a restart. Use
`scripts/health_check.sh` as the service user for a bounded external probe.
Treat a fresh heartbeat separately from a fresh successful provider poll.

## Private access over Tailscale

Install Tailscale through its documented package repository and enroll the
server and authorized client devices. Restrict SSH through your tailnet policy.
Use an authenticated OpenSSH connection over Tailscale with TCP forwarding
enabled for the authorized account. No router forwarding is necessary.
[Tailscale Linux setup](https://tailscale.com/docs/install/linux) and
[SSH over Tailscale](https://tailscale.com/docs/reference/ssh-over-tailscale).

On Linux and Windows, use OpenSSH and a VNC viewer. Replace the example SSH
destination with the server's tailnet hostname and your account.

```sh
ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:15900:127.0.0.1:5900 user@tailnet-server
```

Connect the viewer to `127.0.0.1:15900` and enter the VNC password. On Android
or iOS, connect Tailscale, then use an SSH client that supports local port
forwarding and a VNC viewer, or a VNC client with an integrated SSH tunnel.
Use the same endpoints and check that the tunnel remains active when changing
apps. Disconnect the viewer to leave Chromium open. If a future permitted
checkout requires manual intervention, use the original browser through this
desktop. Verify and complete payment yourself, then review and resume the
monitor in the owner control CLI.

## Private ntfy over Tailscale

On the Ubuntu server, the setup helper uses a pinned Docker image and an
authenticated ntfy topic named `movie-ticket-alerts`. The container listens on
`127.0.0.1:8786`. Tailscale Serve adds TLS on port 8443 without replacing the
existing port 443 route. Run these separately as the regular SSH user:

```sh
bash scripts/deploy/setup_private_ntfy.sh --bootstrap
bash scripts/deploy/setup_private_ntfy.sh --connect
```

Bootstrapping checks anonymous denial and tests the publisher and read-only
phone account separately. Connecting requires interactive sudo for the proxy
and the protected monitor configuration. It checks the same permissions over
HTTPS and sends one labeled test with the installed monitor. The password is
available privately in
`~/.local/share/movie-ticket-ntfy/phone-password`. On the phone, join the same
tailnet, subscribe to `movie-ticket-alerts` at the HTTPS server URL printed by
the helper, and add the `movie-phone` login. Confirm the alert appears on the
phone. A successful HTTP response only verifies that ntfy accepted it. iOS
background delivery with a self-hosted server may need the ntfy upstream
configuration. See the [ntfy iOS notes](https://docs.ntfy.sh/known-issues/).

To disable this endpoint, remove only the port 8443 Serve route with
`sudo tailscale serve --https=8443 off`, and stop `movie-ticket-ntfy` with
Docker. The private state directory stays in place.

## Back up, restore, update, and roll back

Run database backups as the service owner. This command uses the SQLite backup
API while the service may be running.

```sh
sudo -u movie-ticket mkdir -m 0700 -p /var/lib/movie-ticket-monitor/backups
sudo -u movie-ticket bash deployment/backup.sh \
    /var/lib/movie-ticket-monitor/state.db \
    "/var/lib/movie-ticket-monitor/backups/state-$(date -u +%Y%m%dT%H%M%SZ).db"
```

Back up `/etc/movie-ticket-monitor/.env`, deployed unit overrides, and the
release commit to encrypted, access-controlled storage. Back up the optional
browser profile only after stopping the monitor and closing all session setup
browsers. Treat archived profiles and VNC credentials as secrets.

Stop the monitor and close session initialization before a restore. Back up the
current database first. The restore tool refuses to replace a database with
an unresolved checkout. The restored service starts paused and does not
replay old pending alerts. Verify the current browser and provider state
manually before resuming.

```sh
sudo systemctl stop movie-ticket-monitor.service
sudo -u movie-ticket bash deployment/restore.sh \
    /var/lib/movie-ticket-monitor/backups/<verified-backup>.db \
    /var/lib/movie-ticket-monitor/state.db \
    --profile /var/lib/movie-ticket-monitor/browser_profile
```

To update, validate pinned dependencies and fixtures on development, record the
prior release and schema versions, back up configuration and state, stop all
three services, then run the installer for the reviewed new commit. To roll
back, use the reviewed installer that supports your Ubuntu version with the
recorded prior commit. That installer restores the corresponding browser paths
in the AppArmor rules. Restore matching
state if the prior version cannot read the new schema. Test foreground checks
before returning to service. Uninstall the units with
`sudo bash deployment/uninstall.sh --remove-units`. The script removes the units and this monitor’s AppArmor rules. It preserves
code, configuration, browser profiles, state, and logs.

## Diagnose and record the Ubuntu result

Record the commit, Ubuntu release and architecture, Python and Chromium
versions, fixture results, sandboxed startup under the service user, private
display and VNC binding, controls, stop and restart, reboot, backup restore,
and notification result. If there is a failure, isolate the layer in this
order:

1. Run `scripts/diagnostics.sh` from the installed release as the service
   account. Check the absolute paths and access to the profile, SQLite
   directory, and environment file.
2. Inspect journals for the three units. Confirm that `xdpyinfo` succeeds using
   the same display and Xauthority as the monitor.
3. Run a fixture dry run with the service stopped. If health is degraded,
   inspect provider outcomes and notification failure counts before changing
   polling settings.
4. Check for lock ownership before attempting another browser or restore.
   Leave an unresolved checkout latched until the browser is reviewed.
5. Redact operational output before sharing. Do not share tokens, browser
   storage, private topic URLs, or profile files.

Record live provider results separately. This guide does not establish read
access, seat maps, checkout support, or real push delivery.
