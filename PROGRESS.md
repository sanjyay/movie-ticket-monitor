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
2. On authorized Ubuntu 24.04, test install and rerun, sandboxing under the
   service account, display readiness, localhost VNC, systemd stop and restart,
   reboot, backup restore, and health checks. [Deployment handoff](docs/DEPLOYMENT.md)
3. With the approved private topic configured, run one labelled test push and
   record server acceptance and phone receipt separately.
4. Keep live reservation work disabled until the provider permits it and the
   user explicitly approves it. Choose a distribution license if desired.

The next deployment session can first review the committed release, then
validate the loopback flow on an authorized Ubuntu host.
