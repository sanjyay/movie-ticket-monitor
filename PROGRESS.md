# Implementation progress

The application has been implemented and verified against the reference site.
BookMyShow and District remain disabled. Production installation and actual
push delivery remain unverified.

| Phase | Completed and checked |
| --- | --- |
| Foundation | Python 3.12.14 in `.venv`, pinned dependencies, typed settings and models, seat geometry and ranking. The initial 14 tests passed. Sandbox-enabled Chromium 158.0.8127.18 launched on Arch with the Playwright Ubuntu 24.04 fallback build. |
| Persistence and browser | SQLite WAL, migrations v1 and v2, profile locking, session setup, and a loopback browser. Tested rollback, locking, integrity errors, schema upgrade, persistence across restart, dynamic listings, empty, sold-out, access restriction, challenge, and unknown markup. |
| Monitoring and ntfy | Ordered filters, serial polling, independent provider deadlines and pauses, and the durable outbox. Verified retries, delivery recovery, deduplication, expiry, secret redaction, and cooldown behavior with mocked HTTP. The isolated second provider in the fixture suite tests scheduling only. |
| Seats and checkout | Tested sandboxed headed Chromium under Xvfb, exact seat groups, aisle and restriction handling, dry-run ranking, verified simulated checkout, explicit hold and expiry, changed prices, stale seats, selection mismatch, ambiguous checkout, and restart latch recovery. No live checkout capability is enabled. |
| Operations | Tested the normal CLI dry-run and delay guards, Unix socket permissions and command validation, independent heartbeat while paused, graceful service exit, Chromium disconnect recovery, cancelled audio, and consistent SQLite backup and restore. |
| Ubuntu packaging | Installer, separate units, virtual desktop, private VNC, diagnostics, and lifecycle instructions. Shell syntax passed. Arch unit verification reported the expected unavailable installed Python path and missing x11vnc. It did not verify production startup. |

## Final local validation

- `xvfb-run -a .venv/bin/python -m pytest -q` passed **44 tests**.
- `.venv/bin/ruff check .` and `.venv/bin/ruff format --check .` passed.
- `.venv/bin/mypy` passed across 22 source files.
- `bash -n` passed for all deployment and operations shell scripts.
- `git diff --check` passed. Representative environment, profile, database,
  backup, socket, and virtual environment paths are ignored. Staged files
  were reviewed for credentials and generated runtime data.
- `systemd-analyze verify deployment/systemd/*.service` reported missing
  `/opt/movie-ticket-monitor/current/.venv/bin/python` and `/usr/bin/x11vnc`
  on Arch. The deployment scripts were not executed.

The main implementation spans the Python entry points, adapter, scheduler,
state, worker and service modules, browser fixtures and tests, Ubuntu
packaging, and documentation. See the [repository map](docs/architecture.md)
and [decisions](DECISIONS.md).

## Remaining external validation

1. Establish a permitted unattended access route for each provider. Verify
   listing scopes, IDs, cadence, prices, authentication, availability and
   restricted states with sanitized samples. Validate the providers independently.
   [Adapter handoff](docs/adapter-development.md)
2. On authorized Ubuntu 24.04 or 26.04, test install and rerun, sandboxing under the
   service account, display readiness, localhost VNC, systemd stop and restart,
   reboot, backup restore, and health checks. [Deployment handoff](docs/DEPLOYMENT.md)
3. With the approved private topic configured, run one labelled test push and
   record server acceptance and phone receipt separately.
4. Keep live reservation work disabled until the provider permits it and the
   user explicitly approves it. Choose a distribution license if desired.

The next deployment session can first review the committed release, then
validate the loopback flow on an authorized Ubuntu host.

## Ubuntu 26.04.1 server preflight

Commit `3e0fc7d` was tested over SSH on x86_64 with Python 3.14.4. All 30
tracked Python files and the deployment shell scripts passed syntax checks.
System Python lacked `ensurepip` and pip. A temporary unprivileged uv
environment installed all 21 pinned packages and passed dependency checks,
Ruff lint and format checks, and mypy. With a short pytest base path for Unix
sockets, the non-browser subset passed 28 tests. This included the paused
service, control socket, and SQLite backup and restore tests.

Playwright downloaded Chromium 158.0.8127.18. Its headless launch with
sandboxing enabled failed with `No usable sandbox!`. The server reported
`apparmor_restrict_unprivileged_userns=1`, and an unprivileged user namespace
probe failed with `Operation not permitted`. The browser fixture tests
therefore remain unverified on this server. Xvfb and x11vnc were absent.
The temporary checkout, packages, and browsers were removed after testing.

The initial 24.04-only installer was not used for this preflight. A scoped
sandbox configuration was tested separately, as recorded below.

### Proposed 26.04 sandbox and display test

The server's AppArmor parser accepted the following profiles in compile-only
mode. Both paths are exact and would be under a dedicated, root-owned test
directory. The directory did not exist during preflight.

```apparmor
abi <abi/4.0>,
include <tunables/global>

profile movie-ticket-validation-chrome /opt/movie-ticket-monitor-validation/chromium-1254/chrome-linux64/chrome flags=(unconfined) {
  userns,
}

profile movie-ticket-validation-headless /opt/movie-ticket-monitor-validation/chromium_headless_shell-1254/chrome-headless-shell-linux64/chrome-headless-shell flags=(unconfined) {
  userns,
}
```

A read-only APT simulation for `python3-venv xvfb xauth libatomic1` with
`--no-upgrade --no-install-recommends` reported 12 new packages, 0 upgrades,
and 0 removals. With administrator approval, install those test prerequisites,
stage the pinned browser binaries in the root-owned directory, and load the two
test profiles. Run the full loopback tests as the unprivileged SSH user with
headed Chromium under Xvfb. Remove the temporary profiles and browser files
afterward. The new APT packages would remain installed pending a separate
removal decision. The test requires no systemd units, VNC listener, live booking,
or ntfy push.

### Ubuntu 26.04.1 fixture result and installer update

The owner installed the approved test prerequisites and ran the temporary
validation script. On Ubuntu 26.04.1 x86_64 with Python 3.14.4, sandboxed
Chromium 158.0.8127.18 launched, all **44 tests passed in 38.56 seconds** under
Xvfb, and Ruff and mypy passed. A read-only follow-up confirmed both temporary
directories were removed, the server-wide namespace restriction remained on,
and no monitor units were installed. Direct inspection of loaded AppArmor
profiles requires administrator access.

The repository installer now recognizes Ubuntu 26.04 alongside 24.04.
`deployment/apparmor.sh` scopes namespace access to the exact root-owned
Chromium paths and checks sandboxed creation as the service user before
selecting the release. `deployment/uninstall.sh` removes the app rules.
Documentation explains policy persistence and rollback. Shell syntax checks
passed. On the target server, the actual helper's x86-64 and ARM64 policy text
compiled without kernel loading. Checks rejected wildcard paths, temporary and
mismatched release paths, and a symlinked browser path. This is syntax and path
validation only for ARM64.

Next, review and separately authorize an installation on Ubuntu 26.04.
Installer execution, sandboxed startup under the real service account,
private VNC, systemd restart, and reboot remain unverified.

### Installed service verification on Ubuntu 26.04.1

Commit `e823788` was installed on the target Ubuntu server. The installer
verified sandboxed Chromium as the dedicated service user. The systemd units
passed verification. The verifier printed warnings from existing XFS and
CasaOS units and continued.

The headed monitor successfully polled a sold-out loopback fixture under
systemd before and after a restart. The control socket reported two successful
polls, zero failures, and no notification or checkout events. VNC listened
only at `127.0.0.1:5900`. A follow-up over SSH confirmed the installed release
and all three units loaded, inactive, and disabled, with no listener left on
the VNC, display, or fixture ports.

The monitor remains stopped because the fixture server was removed and the
live provider adapters are disabled. Boot startup, a VNC client session through
the SSH tunnel, and a real ntfy push are still unverified. The remaining gate
for live alerts is a provider-approved read-only access route.

### District one-time lookup

Added `district_lookup.py` and two mocked connector tests. The command uses
District's public guest OAuth registration and MCP connector with a fixed
read allowlist for city resolution, discovery, and showtimes. It stops on
rejection or rate limiting, keeps the guest token in memory, and revokes it
on exit. It is separate from the background monitor and checkout.

Verified a live, read-only lookup for O.M: Operation Mole in Chennai. District
returned showtimes, INR price ranges, and reported seats left. The exact title
was found through the movie feed after District's keyword search returned
other titles. No reservation or notification was made. The full local suite
passed all **46 tests** under Xvfb. Ruff lint and formatting and mypy passed.

The Ubuntu server checkout was updated to `75bbe2c`. A second live
read-only lookup through its already installed Python environment returned
Chennai showtimes, prices, and seat counts. The systemd monitor stayed
inactive and disabled.

The District CLI now accepts `DD-MM-YYYY` and ISO dates and prints showtimes
in 12-hour India time. Shows crossing midnight include their actual date.
The three District tests, Ruff, and mypy passed.

The District CLI now combines screen format, earliest IST start, and minimum
reported seat filters. The four District tests, Ruff, and mypy passed.

District date edge cases now reject past dates and refuse to display a
response for a date other than the one requested. The time filter gives
a clear 24-hour input error. All nine District tests, Ruff, and mypy passed.

### District scheduling and private notifications

Prepared the scheduled District adapter. Configuration requires an approved
client ID and minimum interval, a single film/date, and authenticated HTTPS
ntfy. The adapter uses the exact requested date and passes reported total
seats to the existing filters and SQLite outbox. It observes the polling
floor even after errors. Fixture tests passed for minimum seats, sold-out
recovery, unchanged results after restart, date substitution, and a 429
deadline with mocked ntfy delivery. No live District polling was started.

The local suite passed **55 tests**, with Ruff and mypy passing. The Ubuntu
server now runs the pinned ntfy v2.38.1 container on loopback port 8786.
Anonymous read/write was denied, the phone login could only read, and the
publisher token could only write. The same checks passed after restarting the
container. The existing Tailscale HTTPS service on port 443 stayed in place.

Next run `scripts/deploy/setup_private_ntfy.sh --connect` in the server's
interactive SSH terminal to add the tailnet-only port 8443 route, populate
the protected monitor configuration, and send a labeled HTTPS test. A
phone subscription is required to confirm delivery. The District developer
reply is needed before enabling live monitoring. Once that is configured,
install the updated monitor release, verify its live startup and restart,
and schedule a reboot test separately.

### Tap-to-open District alerts

The observed District showtime response had no public URL for an individual
screening. The public Chennai Dune movie page with the selected date returned
HTTP 200. A scheduled District alert can now store that kind of URL with the
outbox event, and sends it in ntfy's Click header. The alert includes the
specific cinema, date, IST start time, format, and seats reported. The v3
migration retains existing v2 events. The full suite passed **65 tests**;
Ruff and mypy also passed. A labeled link test can run without starting the
monitor. Live scheduled access and opening the alert on the phone remain
separate checks.

On Ubuntu, the labeled District link test was accepted by private ntfy
with HTTP 200. The authenticated recipient feed contained the exact public
Dune link with `fromdate=2026-12-16`. The scheduled monitor remained inactive
and disabled. Tapping the notification on the phone is still to be confirmed.

The owner confirmed the ntfy tap opened the District listings on the phone.
Follow-up checks found no documented unattended polling interval on District's
developer site. The Ubuntu monitor remains inactive and disabled, and the
private ntfy HTTPS health endpoint returned healthy.

Prepared an optional second District watch. Verified from a live, one-time
District lookup that Avengers: Doomsday (`176735`) returned 39 English
screenings for Chennai on 17-12-2026. The scheduled adapter now alternates
the two watches on one polling deadline, including across restarts. Its English
filter was tested with a mixed-language fixture. The 12 focused tests, Ruff,
and mypy passed. Interactive sudo is still needed for activation.

### Live two-film activation

Ubuntu is running release `d9e405a` with the monitor enabled at boot.
The 120-second shared interval alternates Dune: Part Three (December 16,
IMAX from 7 PM IST) and Avengers: Doomsday (December 17, English). Both
require at least two reported seats. The initial polls queued three Dune
alerts and one Avengers alert. ntfy accepted all four with HTTP 200 and
stored links to the correct District listings. The next poll for each movie
found unchanged results and queued zero repeat alerts. No service restart
or reboot was performed during this live validation.

### Confirming that District booking is open

Reproduced an incorrect alert for the English Avengers screening at INOX The
Marina Mall OMR on December 17 at 4:50 PM IST. The listing reported 462 seats.
District's read-only seat-map operation returned HTTP 412 with
`SHOW_CLOSED_ERR`. The same operation returned a usable seat map for a Dune
screening. Both movie listings carried the same `pre_booking` status, so
the monitor now confirms the individual screening before queuing an alert.
The SQLite migration expires unconfirmed pending District ticket alerts.

Changed the District adapter and connector, monitor, show model, SQLite
migration, and their tests. All 70 tests passed in local Xvfb with fixture
pages and mocked services. Ruff lint and format checks and mypy passed.
Ubuntu still needs the release installed, followed by checks of service
health, migration, and live poll results with the existing two-film setup.

BookMyShow's Chennai movie and showtime links are documented in
[the adapter guide](docs/adapter-development.md). Its movie-shows sitemap
returned HTTP 403, and its public integration help did not provide a showtime
API. A supported route for background checks is still needed before enabling
BookMyShow notifications.

## Repository onboarding and portability

- Rewrote `README.md` around a credential-free demo, native Linux and Windows,
  Docker Compose, and first phone alerts. Added the existing specification and
  updated agent handoff to version control.
- Updated `browser_manager.py`, `state_store.py`, `config.py`, `service.py`,
  and CLI entry points for native Windows. Linux live controls remain Linux-only.
- Added Telegram Bot API support in `notifier.py`, a private chat ID helper
  in `scripts/`, and updated `.env.example`. One destination is selected per
  instance and ntfy remains the default.
- Added a sandboxed headless Docker setup and GitHub Actions jobs for native
  Linux, native Windows, and Docker. The image uses a named volume and no
  published ports.
- Linux Python 3.12 validation passed all 76 tests, including the headless and
  Xvfb browser fixtures. The standalone demo returned the example listing and
  ranked seats. Ruff lint, Ruff format, mypy, and Docker Compose config checks
  passed. No privileged changes or production deployment were performed.
- Windows and the Docker image are covered by GitHub Actions. The development
  account cannot access the local Docker daemon. Telegram delivery is verified
  with mocks. Configure the chosen destination and use `main.py --test-alert`
  to verify receipt on an actual phone.
- The first GitHub Actions run built the Docker image and passed both the
  config check and container demo. A Linux browser fixture hit its one-second
  timeout and the matrix canceled Windows. The browser fixture timeout is now
  five seconds and the matrix runs both platforms independently.
- GitHub Actions passed on implementation commit `b1c29ab`. Ubuntu passed
  all 76 tests and the standalone demo. Windows passed 72 tests and the demo,
  with four Linux-only tests skipped. The Docker job built the image and passed
  configuration validation and the fixture demo with Chromium sandboxed.
  [GitHub Actions run](https://github.com/sanjyay/movie-ticket-monitor/actions/runs/48937756407).

## GitHub Actions hosting option

- Added `main.py --check-and-notify` for a read-only check with bounded
  notification delivery. It reuses the existing SQLite queue and respects
  polling deadlines, backoff, pause state, and provider restrictions.
- Added `.github/workflows/monitor.yml` with manual test alerts, one-shot
  District checks, and opt-in five-minute scheduling. The workflow restores
  private R2 state and uses conditional snapshot writes. Updated the README,
  agent notes, specification, work plan, and [hosting guide](docs/GITHUB_ACTIONS.md).
- Added a fixture regression test for duplicate suppression across runs.
  Linux Python 3.12 passed all 77 tests. Ruff lint, Ruff format, mypy,
  actionlint, and a mocked R2 restore and conditional upload smoke check passed.
- Live Cloudflare and Telegram credentials were not configured. The next step
  is to set the repository secrets, run the manual test-alert, and initialize
  the private state after obtaining the provider's approval. The local or
  Docker option can use 30-second polling within provider limits.

## Project license

- Added the MIT License and linked it from the README. The vendored Playwright
  license remains in `docker/LICENSE.playwright`.
- Validated the staged diff with `git diff --cached --check`. This phase changed
  licensing and documentation only.
