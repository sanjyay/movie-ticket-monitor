# Project: Self-Hosted Movie Ticket Availability Monitor and Checkout Assistant

## Platform and notification support

Ubuntu 24.04 with systemd remains the reference server deployment. Provide a
native foreground monitor for Windows with status, health, metrics, and a
clean Ctrl+C shutdown. Linux-specific live controls and deployment tooling
remain Linux-only. Provide headless read-only Docker Compose on Linux and
Windows through Linux containers.

Support Telegram Bot API delivery as an alternative to the existing ntfy
default. Select one delivery destination per process and use the existing
durable alert queue. Provide beginner setup and a labeled test alert for both.

Offer a read-only one-shot alert command for GitHub-hosted scheduled runs.
Keep the workflow opt-in and save SQLite state in private persistent storage
between runs. Preserve provider polling limits and intervention states. Use
GitHub's five-minute minimum schedule and offer 30-second polling through
the persistent service when allowed by the provider.

## 1. Role and objective

Act as a senior Python software engineer, Linux systems engineer, and browser automation specialist.

Build a complete, modular, reliable, security-conscious Python application that continuously monitors movie ticket availability, identifies preferred showtimes, ranks contiguous available seats, optionally assists with seat selection and checkout where permitted by the booking platform, and immediately sends push notifications through ntfy.

The application will be deployed on a dedicated Ubuntu home server operating 24/7.

It must behave like a long-running production service rather than a temporary browser automation script.

The primary objectives are:

- Continuous unattended availability monitoring.
- Fast and reliable availability notifications.
- Intelligent contiguous seat selection.
- Persistent authenticated browser sessions.
- Remote manual intervention and payment.
- Automatic recovery from recoverable failures.
- Secure remote access through Tailscale.
- Comprehensive logging and operational visibility.
- Reproducible installation and deployment.
- Maintainable, extensively tested source code.

Never automatically enter payment credentials, submit payment, bypass verification challenges, circumvent platform restrictions, or create multiple simultaneous reservations.

Respect the booking platform's terms, permitted automation capabilities, access restrictions, and request limits. Default to read-only monitoring until the site adapter is validated and permitted checkout assistance is explicitly enabled.

## 2. Implementation workflow

Before writing code:

1. Inspect the existing repository and development environment.
2. Identify existing implementations that can be reused.
3. Inspect the configured target website structure where accessible and permitted.
4. Determine how showtimes, availability, seat maps, authentication states, and checkout screens are represented.
5. Establish the application architecture and adapter contract.
6. Identify assumptions, platform limitations, and integration risks.
7. Implement the project incrementally.
8. Run tests after each major implementation phase.
9. Perform a final security, reliability, and maintainability review.

Do not stop after generating an architecture plan or repository scaffolding.

Do not fabricate selectors, successful test results, reservation confirmations, or live website compatibility.

If the target website is unavailable, implement a fully functional reference adapter against realistic local HTML fixtures and clearly identify the remaining site-specific integration work. Disable live checkout assistance until the real adapter has been validated.

## 3. Technology stack

Use:

- Python 3.12 or newer.
- Playwright synchronous API.
- Chromium installed through Playwright.
- requests for HTTP notifications.
- python-dotenv for configuration.
- SQLite through Python's standard library.
- pytest for automated testing.
- systemd for service supervision.
- Xvfb for a virtual graphical display.
- A lightweight window manager for remote browser interaction.
- Tailscale for private remote access.
- ntfy for push notifications.

Prefer Python standard library functionality wherever practical.

Do not introduce Redis, Celery, Kubernetes, PostgreSQL, FastAPI, or other infrastructure unless a clearly demonstrated requirement justifies it.

Keep runtime and development dependencies separate.

## 4. Repository structure

Create a repository resembling:

```text
movie-ticket-monitor/
├── main.py
├── config.py
├── models.py
├── exceptions.py
├── session_init.py
├── browser_manager.py
├── monitor.py
├── seat_picker.py
├── notifier.py
├── state_store.py
├── health.py
├── control.py
├── logging_config.py
│
├── adapters/
│   ├── __init__.py
│   ├── base.py
│   ├── site_selectors.py
│   ├── reference_adapter.py
│   └── target_site.py
│
├── deployment/
│   ├── systemd/
│   │   ├── movie-ticket-monitor.service
│   │   ├── movie-ticket-display.service
│   │   └── movie-ticket-remote-desktop.service
│   ├── install.sh
│   ├── uninstall.sh
│   ├── backup.sh
│   └── restore.sh
│
├── scripts/
│   ├── health_check.sh
│   └── diagnostics.sh
│
├── tests/
│   ├── fixtures/
│   │   ├── showtimes.html
│   │   ├── seat_map.html
│   │   ├── checkout.html
│   │   ├── login_prompt.html
│   │   ├── captcha.html
│   │   └── sold_out.html
│   ├── test_config.py
│   ├── test_seat_picker.py
│   ├── test_monitor.py
│   ├── test_adapter.py
│   ├── test_browser_manager.py
│   ├── test_notifier.py
│   ├── test_state_store.py
│   ├── test_health.py
│   ├── test_control.py
│   └── test_integration.py
│
├── docs/
│   ├── architecture.md
│   ├── deployment.md
│   ├── adapter-development.md
│   ├── troubleshooting.md
│   └── security.md
│
├── requirements.txt
├── requirements-dev.txt
├── pyproject.toml
├── .env.example
├── .gitignore
├── LICENSE
└── README.md
```

Generated runtime directories must not be committed.

Use configurable absolute runtime paths for production deployment rather than relying on the current working directory.

Never name a Python module `selectors.py`, because this conflicts with Python's standard library.

## 5. Configuration management

Implement strongly validated configuration in `config.py`.

Load environment variables through python-dotenv and expose typed configuration objects.

Support the following variables and defaults:

```dotenv
# Target preferences
TARGET_URL=
MOVIE_FILTERS=
VENUE_FILTERS=
FORMAT_FILTERS=IMAX 3D,IMAX 2D,4DX,2D
SHOW_DATE_FILTERS=
TIME_WINDOW_START=18:00
TIME_WINDOW_END=23:30
TIMEZONE=Asia/Kolkata

# Seat preferences
SEAT_COUNT=2
PREFERRED_ROW_RATIO=0.75
HORIZONTAL_WEIGHT=0.65
VERTICAL_WEIGHT=0.35
MAX_TICKET_PRICE=
EXCLUDE_RESTRICTED_SEATS=true

# Monitoring
POLL_INTERVAL_MIN=30
POLL_INTERVAL_MAX=60
BACKOFF_INITIAL=30
BACKOFF_MAX=900
MAX_CONSECUTIVE_ERRORS=5
NAVIGATION_TIMEOUT=30
MAX_SELECTION_RETRIES=2

# Operating modes
MONITOR_ONLY=true
ENABLE_CHECKOUT_ASSISTANCE=false
STOP_AFTER_CHECKOUT=true
PAUSE_ON_ACCESS_RESTRICTION=true

# Browser
HEADLESS=false
BROWSER_PROFILE_PATH=./browser_profile
BROWSER_VIEWPORT_WIDTH=1920
BROWSER_VIEWPORT_HEIGHT=1080
BROWSER_LOCALE=en-IN
DISPLAY=:99

# Notifications
NTFY_TOPIC_URL=
NTFY_ACCESS_TOKEN=
NOTIFICATION_RETRIES=3
NOTIFICATION_TIMEOUT=10
ALERT_COOLDOWN_SECONDS=300
INCLUDE_CHECKOUT_LINK=false
REMOTE_ACCESS_URL=

# Optional desktop notifications
ENABLE_LOCAL_ALARM=false
ALARM_SOUND_PATH=

# Persistence
STATE_DB_PATH=./data/state.db
LOG_DIRECTORY=./logs
LOG_LEVEL=INFO
LOG_MAX_BYTES=10485760
LOG_BACKUP_COUNT=5
EVENT_RETENTION_DAYS=30

# Health monitoring
HEARTBEAT_INTERVAL=60
STALE_HEARTBEAT_THRESHOLD=180
ENABLE_RECOVERY_ALERTS=true
HEALTH_REPORT_INTERVAL_HOURS=24

# Diagnostics
ENABLE_ERROR_SCREENSHOTS=false
ARTIFACT_DIRECTORY=./artifacts
```

These are example defaults. Production deployment must substitute appropriate absolute paths.

Validation must cover:

- Required URLs and supported URL schemes.
- HTTPS notification endpoints.
- Valid timezones, dates, and time ranges.
- Time windows that cross midnight.
- Positive seat counts.
- Non-negative ticket price limits.
- Polling interval bounds.
- Seat preference ratios between zero and one.
- Scoring weights that sum to one.
- Writable runtime directories.
- Valid browser modes.
- Mutually compatible operating modes.
- Existing alarm files when local audio is enabled.
- Required configuration for checkout assistance.

Treat unspecified preferences as unrestricted filters.

Treat configured preference lists as ordered priorities unless otherwise documented.

Fail immediately with actionable error messages when configuration is invalid.

Do not log tokens, secrets, cookies, sensitive URLs, or payment-related information.

## 6. Browser and session management

Implement `browser_manager.py` and `session_init.py`.

Use:

```python
playwright.chromium.launch_persistent_context(
    user_data_dir=profile_path,
    headless=False,
    viewport={"width": 1920, "height": 1080},
    locale="en-IN",
)
```

Apply the actual configured values instead of hardcoding them.

Requirements:

- Persist authentication across application restarts.
- Reuse the same Chromium profile.
- Prevent concurrent access to the profile through an OS-level lock.
- Support headed Chromium on an Xvfb virtual display.
- Optionally support headless read-only monitoring when compatible with the site.
- Require an accessible headed browser for workflows needing manual interaction.
- Detect browser crashes, closed pages, and disconnected contexts.
- Recover from recoverable browser failures.
- Use bounded navigation and operation timeouts.
- Keep all synchronous Playwright operations on their owning thread.
- Do not expose Chromium debugging ports publicly.
- Do not disable Chromium's sandbox as a routine deployment workaround.

The session initialization workflow must allow the user to:

1. Stop the monitoring service.
2. Launch Chromium using the production browser profile.
3. Connect through the private remote desktop.
4. Manually authenticate with the booking website.
5. Complete verification if required.
6. Close the initialization browser cleanly.
7. Start the monitoring service with the persisted session.

Never programmatically collect or store login passwords, OTPs, card details, or payment credentials.

## 7. Website adapter architecture

Define a typed `BookingSiteAdapter` interface using `typing.Protocol` or an abstract base class.

The adapter must expose operations for:

- Loading the showtime listing.
- Waiting for dynamic content.
- Detecting authentication state.
- Detecting verification challenges.
- Extracting movie listings.
- Extracting showtimes.
- Determining availability.
- Opening an available seat map.
- Extracting auditorium geometry.
- Identifying seat availability and restrictions.
- Selecting or deselecting a seat where permitted.
- Verifying selected seats.
- Detecting checkout readiness.
- Detecting confirmed reservation state.
- Extracting reservation expiry when explicitly provided.
- Detecting booking completion.
- Recovering to the monitoring page.

Keep all website-specific selectors and parsing logic inside the adapter layer.

Support different seat-map representations where their geometry and availability can be reliably extracted through permitted interfaces:

- HTML elements.
- SVG elements.
- Dynamic JavaScript-rendered components.
- Structured seat data exposed by the page.
- Canvas-backed interfaces when reliable supported metadata is available.

Use Playwright locators and explicit state-based waits instead of brittle absolute XPath expressions or arbitrary sleeps for page readiness.

Clearly differentiate:

- Valid page with no available shows.
- Loading page.
- Sold-out inventory.
- Expired session.
- Changed website structure.
- Parsing failure.
- Access restriction.
- Verification challenge.
- Network failure.

Unknown states must not silently be classified as unavailable inventory.

When the adapter cannot establish the page state confidently, fail safely and emit useful diagnostics.

## 8. Typed data models

Implement immutable or appropriately structured dataclasses and enums for:

- Movie.
- Venue.
- ShowTime.
- Seat.
- SeatBlock.
- Auditorium.
- CheckoutInfo.
- NotificationEvent.
- MonitorState.
- HealthStatus.

Seat models must contain:

- Stable seat identifier.
- Displayed seat label.
- Row identifier.
- Row position.
- Horizontal coordinate.
- Vertical coordinate.
- Availability state.
- Aisle or adjacency information.
- Seat category.
- Price when available.
- Restriction status.

Showtime models must contain:

- Movie title.
- Venue.
- Screen format.
- Timezone-aware showtime.
- Availability state.
- Stable showtime identifier.
- Navigation information.
- Price information when available.

Use typed exceptions for configuration, authentication, rate limiting, browser failures, parsing failures, seat-selection failures, and notification failures.

## 9. Continuous monitoring engine

Implement `monitor.py` as a resilient, interruptible monitoring loop.

Requirements:

- Monitor continuously while the service is running.
- Reuse the authenticated browser.
- Reload or query the configured showtime view using supported browser interactions.
- Apply randomized polling within configured bounds.
- Use only polling rates permitted by the platform.
- Avoid unnecessary requests and parallel polling.
- Record successful observations and failures.
- Rank matching showtimes deterministically.
- Handle sold-out and not-yet-open inventory.
- Detect expired or completed showtimes.
- Prevent repeated notifications for unchanged availability.
- Recover from temporary connectivity loss.
- Maintain explicit application state transitions.

Apply filters for:

- Movie title.
- Venue.
- Screen format.
- Preferred dates.
- Showtime window.
- Ticket price when available.

Normalize strings consistently using Unicode normalization, whitespace handling, and case-insensitive comparisons.

Define and document the ordering between movie, date, venue, format, showtime, price, and seat quality preferences.

Do not depend on the order in which the website happens to return results.

If a configured price limit cannot be verified, do not proceed with checkout assistance.

## 10. Polling, rate limits, and failure recovery

Use interruptible waits rather than long blocking sleep calls.

Implement bounded exponential backoff with jitter for recoverable failures.

For HTTP 429:

- Respect the Retry-After header, including both numeric seconds and HTTP-date formats.
- Do not resume earlier than the server's specified retry time.
- Persist the next permitted request time where appropriate.

For HTTP 403:

- Determine whether the browser displays an expired session, verification challenge, or access restriction.
- Pause automated interaction.
- Notify the user.
- Do not repeatedly retry access-denied requests.

For HTTP 5xx, DNS failures, temporary network failures, and navigation timeouts:

- Apply bounded retry and backoff.
- Escalate persistent failures through health notifications.

Reset retry counters only after a confirmed successful operation.

Do not use proxy rotation, fingerprint spoofing, CAPTCHA solving, stealth plugins, or other access-control circumvention techniques.

Randomized polling must distribute request load, not simulate human behaviour to evade detection.

## 11. Persistent application state machine

Implement explicit states such as:

```text
INITIALIZING
SESSION_REQUIRED
MONITORING
AVAILABILITY_DETECTED
SEAT_MAP_LOADING
SEATS_RANKED
SELECTING_SEATS
CHECKOUT_READY
RESERVATION_CONFIRMED
AWAITING_USER
VERIFICATION_REQUIRED
RATE_LIMITED
RECOVERING
PAUSED
COMPLETED
ERROR
SHUTTING_DOWN
```

Define valid transitions between states.

Persist important transitions in SQLite.

Manual-intervention states must survive application restarts.

A service restart must never automatically:

- Repeat an unresolved reservation attempt.
- Select additional seats in an existing checkout.
- Submit payment.
- Assume that a reservation has expired.
- Assume a booking was completed.
- Resume interaction after a verification challenge without user authorization.

After restarting during an ambiguous checkout state, require manual review before resuming automated interactions.

## 12. Seat-selection algorithm

Implement `seat_picker.py` as a pure Python module independent of Playwright.

The algorithm must:

1. Group seats by physical row.
2. Sort seats according to their physical coordinates.
3. Identify explicit contiguous seat segments.
4. Exclude unavailable and restricted seats.
5. Generate all valid blocks of exactly SEAT_COUNT seats.
6. Calculate normalized horizontal and vertical positions.
7. Rank candidates using configurable scoring weights.
8. Return candidates in deterministic order.

Use the default scoring function:

```text
horizontal_score = 1 - 2 * abs(block_center_x - 0.5)
vertical_score = 1 - abs(row_position - preferred_row_ratio)

total_score =
    horizontal_weight * horizontal_score
    + vertical_weight * vertical_score
```

Normalize positions to the range zero to one.

Use complete auditorium geometry, including unavailable seats, when establishing the auditorium center and row positions.

The default row ratio is 0.75, representing a position approximately three-quarters of the way from the screen toward the back.

Account for:

- Physical aisle gaps.
- Missing seats.
- Consecutive seat numbers separated by aisles.
- Partially booked rows.
- Irregular row lengths.
- Reversed row ordering.
- Curved seat layouts.
- Restricted seats.
- Wheelchair-accessible seating.
- Different seat categories.
- Single-seat and group requests.
- Empty auditoriums.
- Unknown or incomplete seat geometry.

Do not treat consecutively numbered seats as physically adjacent unless the adapter confirms adjacency.

For equal scores, prefer:

1. Smaller distance from the horizontal center.
2. Smaller distance from the preferred row position.
3. Lower total price when reliably available.
4. Stable row and seat identifiers.

Document the algorithm's time and space complexity.

If physical adjacency cannot be established, report uncertainty rather than guessing.

## 13. Seat selection and checkout assistance

Keep checkout assistance disabled by default.

Only enable it when:

- The booking platform permits the interaction.
- The target adapter has been validated.
- The user explicitly enables the feature.
- The browser is authenticated.
- The required seat geometry is reliable.
- Remote manual browser access is available.

When enabled:

1. Open the highest-ranked matching showtime.
2. Extract the current auditorium state.
3. Calculate valid seat candidates.
4. Revalidate the preferred candidate.
5. Perform permitted seat-selection interactions.
6. Verify each selection against the resulting UI state.
7. Confirm the exact selected seat identifiers and total count.
8. Verify the configured price limit when applicable.
9. Proceed to checkout using the supported booking flow.
10. Verify the checkout screen.
11. Stop automated booking interaction.
12. Dispatch notifications.

Use application-state waits to avoid acting on stale UI.

If a seat becomes unavailable during selection, safely clear only the selections made by the current attempt where possible.

If the resulting selection or reservation state is uncertain, pause for manual review.

Never create multiple simultaneous reservations, blindly retry a checkout action, or repeatedly hold and release ticket inventory.

Only report seats as held when the booking platform explicitly confirms a reservation.

Otherwise report that checkout is ready.

Never fabricate a reservation expiry time.

After reaching checkout, retain the original authenticated browser and allow the user to complete payment manually.

## 14. ntfy notification system

Implement `notifier.py` with independent remote and local notification channels.

Remote push delivery is the primary notification mechanism for the Ubuntu server.

Support ntfy HTTP POST notifications with appropriate headers:

```text
Title: Movie Tickets Available
Priority: urgent
Tags: ticket,rotating_light
```

Use distinct notification types for:

- Matching showtimes available.
- Preferred contiguous seats available.
- Checkout ready.
- Confirmed reservation.
- Reservation expiry warning.
- Session expired.
- CAPTCHA or verification required.
- Monitoring service failure.
- Monitoring service recovered.
- Test notification.
- Optional periodic health report.

Use the title `Tickets Held - Complete Payment` only when the website explicitly confirms that tickets are reserved.

Notifications should contain useful information:

```text
Movie: Example Movie
Venue: Example IMAX Cinema
Format: IMAX 3D
Showtime: 19:30 IST
Seats: H10, H11
Total price: If confirmed
Reservation expiry: If confirmed

Action required:
Connect to the server's private browser session.
```

Support `Click` and `Actions` headers only for safe, explicitly configured URLs.

Do not transmit sensitive checkout URLs or session identifiers by default.

Use the configured private remote-access destination where appropriate.

Support optional Bearer token authentication.

Implement:

- Three bounded delivery attempts by default.
- Explicit connection and read timeouts.
- Retry handling for transient errors.
- Retry-After support.
- Persistent notification event tracking.
- Duplicate suppression and cooldowns.
- Separate urgent intervention notifications.
- Clear reporting of permanent delivery failures.
- Persistent recovery of eligible unsent notification events.

Use at-least-once delivery semantics where appropriate. Document that duplicate push messages can occur when a request succeeds remotely but its acknowledgement is lost.

Do not claim that successful HTTP delivery guarantees that the user's phone displayed or played the notification.

Document mobile notification permissions, battery restrictions, urgent notification settings, and authenticated ntfy topic setup.

## 15. Optional local desktop notifications

Local desktop notifications and audio alarms must be disabled by default because the production server may not have an interactive desktop or audio device.

When enabled:

- Use notify-send for Linux desktop notifications.
- Detect supported audio players using shutil.which().
- Support pw-play, paplay, aplay, and ffplay where available.
- Select a player compatible with the configured audio file.
- Use managed subprocesses.
- Use a background thread and threading.Event for cancellation.
- Prevent orphaned audio processes.
- Allow independent acknowledgement.

Failure of local desktop notification or audio playback must never prevent remote ntfy delivery or terminate the monitoring service.

## 16. Remote browser access

The Ubuntu server must support manual interaction with the original browser session.

Implement and document a reference deployment using:

- Xvfb.
- A lightweight window manager.
- A VNC-compatible remote desktop server.
- Tailscale.
- SSH tunnelling or an explicitly secured tailnet-only connection.

Prefer a remote desktop listener bound to localhost with access through an authenticated SSH tunnel over Tailscale.

Do not expose VNC, Chromium debugging interfaces, or administrative control ports directly to the public internet.

Document remote access from Linux, Windows, Android, and iOS using suitable clients.

Include instructions for:

- Connecting to the persistent virtual desktop.
- Completing initial website authentication.
- Resolving CAPTCHA or verification challenges manually.
- Viewing the original checkout page.
- Completing payment manually.
- Disconnecting without closing Chromium.
- Resuming monitoring when appropriate.

The browser must remain accessible during checkout and manual-intervention states.

Do not assume that opening a checkout URL on another device transfers the authenticated session.

If remote desktop infrastructure is unavailable, keep checkout assistance disabled and allow read-only monitoring.

## 17. Non-interactive service control

A background systemd service must never depend on `input()` or terminal-based confirmation.

Implement `control.py` using a local, permission-restricted Unix domain socket or another simple, authenticated local IPC mechanism.

Support commands including:

```text
status
pause
resume
acknowledge
reload-config
review-checkout
abort-checkout
stop
```

Requirements:

- Commands must be validated.
- Sensitive control operations must be restricted to the service owner or explicitly authorized administrators.
- Resume must revalidate the current browser and authentication state.
- Acknowledging an alert must not close the browser.
- Acknowledging an alert must not automatically resume automation.
- Configuration reload must not disrupt an unresolved checkout.
- Abort-checkout must require explicit confirmation when a reservation might exist.
- Status must remain available while monitoring is paused.

Allow remote control through authenticated SSH over Tailscale.

Do not build an unnecessary web dashboard or public HTTP control endpoint.

## 18. SQLite persistence

Implement `state_store.py` using SQLite.

Use SQLite to persist:

- Monitoring observations.
- Application state transitions.
- Stable showtime identifiers.
- Relevant availability changes.
- Seat ranking summaries.
- Checkout attempts.
- Notification events.
- Notification delivery results.
- Recoverable failures.
- Service heartbeat.
- Relevant backoff deadlines.

Use appropriate tables such as:

```text
service_state
monitoring_observations
availability_events
checkout_attempts
notification_events
error_events
```

Requirements:

- Parameterized SQL queries.
- Transactional state updates.
- Appropriate indexes.
- UTC timestamps for storage.
- Configured local timezone for display.
- SQLite WAL mode where appropriate.
- Busy timeouts.
- Thread-safe connection ownership.
- Schema versioning and migrations.
- Configurable retention.
- Bounded database growth.
- Crash recovery.
- Database integrity checks.
- Safe backups through SQLite's supported backup mechanisms.

Do not store browser cookies, access tokens, payment details, full checkout URLs, or sensitive user information.

Collect only the minimum operational data needed.

Persist enough information to prevent duplicate actions following a restart.

Do not automatically erase unresolved checkout state.

## 19. Logging and observability

Implement `logging_config.py`.

Support console logging, systemd journal integration, and rotating file logs.

Include:

- Timestamps.
- Log severity.
- Module name.
- Application state.
- Operation outcome.
- Useful error context.
- Correlation identifiers for monitoring and notification events.

Redact sensitive information.

Track operational metrics such as:

- Service uptime.
- Successful polling cycles.
- Failed polling cycles.
- Polling latency.
- Consecutive failures.
- Availability events detected.
- Notification delivery success rate.
- Last successful monitoring cycle.
- Browser restart count.
- Current application state.

Do not require Prometheus or Grafana for the initial implementation.

Provide a simple CLI metrics report and machine-readable status output.

Make the data suitable for future operational dashboards without introducing unnecessary infrastructure.

## 20. Health monitoring

Implement `health.py`.

Maintain a periodic heartbeat independent of availability changes.

Distinguish between:

- Healthy and monitoring.
- Healthy but rate-limited.
- Healthy but awaiting manual intervention.
- Healthy at checkout.
- Degraded due to notification failures.
- Degraded due to repeated monitoring failures.
- Unhealthy or unresponsive.

A deliberately paused service must not be treated as a crashed service.

Expose health status through CLI commands and meaningful process exit codes.

Implement a bounded external health-check mechanism suitable for systemd timer integration.

Send alerts for sustained failures and successful recovery, with cooldowns to prevent notification storms.

Document that a service running on the same server cannot reliably notify the user when the entire server loses power or internet connectivity.

Provide an optional external dead-man's-switch integration or document how one can be configured.

Do not claim monitoring success solely because the Python process is running.

## 21. Ubuntu deployment

Target Ubuntu 24.04 LTS as the initial reference deployment.

Document compatibility with other supported Ubuntu releases separately.

Implement an idempotent installation script.

Use a dedicated unprivileged service account.

Use production paths such as:

```text
/opt/movie-ticket-monitor/
/etc/movie-ticket-monitor/.env
/var/lib/movie-ticket-monitor/
/var/log/movie-ticket-monitor/
/run/movie-ticket-monitor/
```

Store the Chromium profile, SQLite database, and persistent application state under the application data directory.

Create a Python virtual environment.

Install Chromium and required Playwright operating-system dependencies.

Install and configure the virtual display and remote desktop components.

Ensure Playwright browser binaries are accessible to the dedicated service account.

The installation script must:

- Validate the operating system and required privileges.
- Avoid destructive changes.
- Preserve existing configuration and data.
- Avoid overwriting an existing authenticated browser profile.
- Set appropriate permissions.
- Clearly report errors.
- Avoid silently enabling public network listeners.
- Avoid starting live monitoring before configuration and session initialization are complete.

Do not execute unreviewed remote installation scripts.

Do not make unrelated operating-system changes.

Document every privileged installation operation.

## 22. systemd supervision

Provide separate systemd units for:

- Virtual display.
- Remote desktop.
- Monitoring service.

Configure proper service dependencies and startup ordering.

Ensure the virtual display is actually ready before launching Chromium.

The monitoring service should use appropriate settings such as:

```ini
[Service]
Type=simple
Restart=on-failure
RestartSec=10
TimeoutStopSec=30
UMask=0077
```

Adapt these settings to the verified implementation.

Implement:

- Automatic startup after server reboot when configured.
- Graceful SIGTERM and SIGINT handling.
- Bounded restart behaviour.
- Restart rate limits.
- Dependency ordering.
- Appropriate working directories.
- Explicit environment configuration.
- Dedicated service user.
- Writable state and log directories.
- Secure runtime socket ownership.

Use systemd hardening where compatible with Chromium's sandbox and required graphical resources.

Do not enable hardening options blindly if they break browser operation.

Do not configure a watchdog unless the application implements and tests the required watchdog protocol.

Provide exact commands for enabling, starting, stopping, restarting, inspecting, and disabling the services.

## 23. Graceful shutdown and recovery

Handle SIGINT and SIGTERM.

On normal shutdown:

- Stop scheduling new monitoring operations.
- Cancel interruptible waits.
- Stop or drain notification workers within bounded deadlines.
- Persist the final application state.
- Release database connections.
- Stop audio playback processes.
- Close owned browser resources cleanly.
- Release profile locks.
- Remove stale runtime socket files.

If checkout is unresolved, record the state before shutting down and warn that closing Chromium may affect the reservation.

Do not claim that an in-memory checkout survives browser or server failure.

After restarting:

- Recover durable state.
- Detect whether the previous shutdown was abnormal.
- Respect persisted manual-intervention states.
- Respect active backoff deadlines.
- Revalidate browser and website state.
- Prevent duplicate checkout attempts.
- Recover eligible unsent notification events.
- Resume monitoring only when safe.

## 24. CLI interface

Implement the following commands or equivalent documented subcommands:

```bash
python main.py
python main.py --check-config
python main.py --test-alert
python main.py --dry-run
python main.py --once
python main.py --status
python main.py --health
python main.py --metrics

python session_init.py

python control.py status
python control.py pause
python control.py resume
python control.py acknowledge
python control.py reload-config
python control.py review-checkout
python control.py abort-checkout
python control.py stop
```

Requirements:

- --check-config validates settings without opening a browser.
- --test-alert sends a real, clearly labelled test push notification.
- --test-alert optionally activates the configured local alarm.
- --test-alert reports the actual HTTP delivery result.
- --dry-run performs read-only inspection and seat ranking without selecting seats or creating reservations.
- --once performs one read-only monitoring cycle.
- --status reports the current service state.
- --health returns meaningful health information and exit codes.
- --metrics displays operational metrics.

Support JSON output for status, health, and metrics where practical.

If the production service is running, diagnostic commands must communicate with it or refuse operations that would open the same browser profile concurrently.

## 25. Security requirements

Follow least-privilege principles.

Protect:

- Persistent browser profiles.
- Environment files.
- ntfy authentication tokens.
- SQLite state.
- Remote desktop credentials.
- Runtime control sockets.
- Diagnostic artifacts.
- Backup files.

Use restrictive filesystem permissions, typically 0700 for sensitive directories and 0600 for secrets.

Never run the monitoring application as root.

Use authenticated ntfy topics whenever possible.

Do not treat a difficult-to-guess public topic as equivalent to an authenticated private topic.

Use TLS certificate verification for HTTP requests.

Do not expose remote desktop, browser debugging interfaces, or local control mechanisms publicly.

Disable sensitive screenshots and Playwright tracing by default.

Never capture payment information in diagnostic artifacts.

Add appropriate .gitignore entries:

```gitignore
.env
.env.*
!.env.example
.venv/
browser_profile/
data/
logs/
artifacts/
backups/
runtime/
__pycache__/
.pytest_cache/
.ruff_cache/
.mypy_cache/
*.pyc
*.db
*.db-wal
*.db-shm
*.sqlite
*.sqlite3
```

Review the final repository for accidental credential exposure.

## 26. Backup and maintenance

Provide documented backup and restore procedures.

Back up:

- Configuration.
- SQLite state.
- Required deployment settings.

Treat browser profiles as sensitive credentials.

Make browser-profile backup optional and require secure handling.

Do not copy a live Chromium profile as an ordinary consistent backup while the browser is writing to it.

Do not copy a live SQLite database without using an appropriate consistent backup method.

Provide:

- Database integrity checks.
- Retention management.
- Log rotation.
- Diagnostic information.
- Safe update procedures.
- Dependency update guidance.
- Rollback instructions.
- Configuration migration procedures.

Uninstall scripts must preserve user data unless deletion is explicitly requested and confirmed.

## 27. Testing requirements

Use pytest with comprehensive deterministic tests.

### Configuration tests

Cover:

- Missing variables.
- Invalid URLs.
- Invalid dates and timezones.
- Midnight-crossing time windows.
- Invalid polling bounds.
- Invalid scoring weights.
- Invalid browser modes.
- Incompatible checkout settings.
- Invalid price limits.

### Seat algorithm tests

Cover:

- Contiguous seat blocks.
- Aisle breaks.
- Missing seat numbers.
- Unavailable seats.
- Partially booked rows.
- Irregular row lengths.
- Reversed row ordering.
- Center-seat preference.
- Preferred row ratio.
- Exact score ties.
- Restricted seats.
- Unknown adjacency.
- Different group sizes.
- Empty auditoriums.
- No valid seat blocks.
- Price constraints.

### Monitoring tests

Cover:

- Matching and non-matching showtimes.
- Sold-out listings.
- Dynamically rendered content.
- Expired authentication.
- Verification challenges.
- Changed selectors.
- HTTP 429.
- Retry-After handling.
- HTTP 403 pause behaviour.
- HTTP 5xx.
- DNS and navigation failures.
- Browser crashes.
- Pause and resume.
- Restart during backoff.
- Persistent manual-intervention state.

### Checkout lifecycle tests

Cover:

- Successful seat ranking.
- Seat availability changing before selection.
- Partial selection failure.
- Selection count mismatch.
- Unexpected price changes.
- Checkout verification.
- Explicit reservation confirmation.
- Missing reservation confirmation.
- Restart during checkout.
- Duplicate checkout prevention.
- Reservation expiry.
- Dry-run mode performing no reservation mutations.

### Notification tests

Cover:

- Successful delivery.
- Transient delivery failures.
- Permanent failures.
- Retry exhaustion.
- Duplicate suppression.
- Cooldown handling.
- Persisted unsent notifications.
- Missing local notification utilities.
- Audio process cancellation.
- Secret redaction.

### Persistence and service tests

Cover:

- Database initialization.
- Schema migration.
- Transaction rollback.
- Restart recovery.
- Database locking.
- Retention cleanup.
- Corrupted or unavailable state storage.
- Profile locking.
- Graceful shutdown.
- Stale heartbeats.
- Healthy paused states.
- Control socket authorization.
- Invalid control commands.

### Browser integration tests

Use local HTML fixtures or a local test server.

Test the complete flow:

```text
Load listing
    → Detect availability
    → Filter showtime
    → Parse seat map
    → Rank contiguous seats
    → Perform simulated seat selection
    → Verify simulated checkout
    → Dispatch mocked notification
    → Persist state
    → Await manual intervention
```

Mock external notification requests.

Use deterministic clocks, injected random generators, and controlled failure scenarios where practical.

Tests must never require production credentials, consume real ticket inventory, initiate live payments, or send real notifications.

Keep real notification verification isolated to --test-alert.

## 28. Code quality

Require:

- Complete type hints for public interfaces and core logic.
- Small, focused functions.
- Meaningful names.
- Clear module boundaries.
- Typed domain models.
- Actionable exceptions.
- Docstrings for non-obvious behaviour.
- Explicit resource ownership.
- Deterministic ranking.
- Minimal dependencies.
- Dependency injection where useful for testing.

Use Ruff for linting and formatting and mypy for static type checking.

Keep these in development dependencies.

Avoid:

- Bare except statements.
- Silently swallowed exceptions.
- Global mutable state.
- Unbounded retry loops.
- Unbounded queues.
- Arbitrary page-loading sleeps.
- Blocking terminal prompts in service mode.
- Hardcoded credentials.
- Duplicate implementation logic.
- Unnecessary abstraction layers.
- Placeholder TODOs in implemented core logic.

A site-specific integration limitation must be represented explicitly rather than disguised as working functionality.

## 29. Documentation

Create a professional README containing:

- Project overview.
- Architecture diagram.
- Main capabilities.
- Security boundaries.
- Supported operating modes.
- Ubuntu installation instructions.
- Development installation instructions.
- Chromium installation.
- Environment configuration.
- ntfy setup.
- Tailscale setup.
- Private remote desktop access.
- Session initialization.
- Test notification verification.
- Dry-run validation.
- Live monitoring.
- Optional checkout assistance.
- systemd service management.
- Remote manual intervention.
- Status and health commands.
- Logs and troubleshooting.
- Backup and restore.
- Website adapter customization.
- Known limitations.
- License.

Include reproducible setup and verification commands.

Provide Mermaid architecture, application state, and notification lifecycle diagrams.

Explain the reasoning behind important architecture decisions.

Do not publish real session identifiers, credentials, private hostnames, notification endpoints, or payment screenshots.

## 30. Implementation phases

Complete the project in the following order.

### Phase 1 — Foundation

Implement configuration, domain models, exceptions, seat-ranking algorithm, and unit tests.

### Phase 2 — Persistence

Implement SQLite storage, migrations, state transitions, event tracking, and recovery semantics.

### Phase 3 — Browser integration

Implement persistent browser management, adapter interface, reference adapter, and local browser integration tests.

### Phase 4 — Monitoring

Implement showtime filtering, scheduling, backoff, failure recovery, and manual-intervention states.

### Phase 5 — Checkout assistance

Implement verified seat-selection and checkout lifecycle against local fixtures and any permitted validated target adapter.

### Phase 6 — Notifications

Implement ntfy delivery, retries, persistent event tracking, optional desktop alerts, and test-alert functionality.

### Phase 7 — Service operations

Implement remote control, health reporting, metrics, graceful shutdown, and recovery.

### Phase 8 — Deployment

Implement Ubuntu installation scripts, systemd units, virtual display, secure remote desktop instructions, and maintenance tooling.

### Phase 9 — Final validation

Run automated tests, linting, formatting checks, type checks, deployment configuration checks, and a final security review.

Use the actual test results to fix discovered defects.

## 31. Acceptance criteria

The project is complete when:

1. The application runs as a persistent Ubuntu service.
2. Browser authentication persists across normal restarts.
3. Browser profile concurrency is prevented.
4. Monitoring operates without an attached terminal.
5. Showtime filtering behaves deterministically.
6. Contiguous seat ranking is correct and independently tested.
7. Read-only monitoring is safe by default.
8. Checkout assistance is explicitly enabled and appropriately restricted.
9. No automated payment interaction occurs.
10. Manual verification and access restrictions pause automation.
11. Remote browser access is private and documented.
12. ntfy push delivery has been implemented and can be verified independently.
13. Notification failure does not corrupt monitoring state.
14. Application state persists across service restarts.
15. Duplicate checkout attempts are prevented.
16. Logging and database growth are bounded.
17. Service health is observable.
18. Shutdown cleans up owned resources.
19. Deployment does not expose unnecessary public ports.
20. Secrets cannot accidentally enter version control.
21. All implemented unit and local integration tests pass.
22. Linting and static type checks pass.
23. Installation and maintenance procedures are reproducible.
24. Known platform-specific and operational limitations are explicitly documented.

## 32. Final deliverables

At completion, provide:

- Final repository tree.
- Architecture summary.
- Important implementation decisions.
- Exact Ubuntu installation commands.
- Exact configuration instructions.
- Required service-management commands.
- Initial session setup instructions.
- Remote browser access instructions.
- ntfy verification instructions.
- Dry-run verification instructions.
- Automated test results.
- Linting and static type-checking results.
- Security review findings.
- Operational limitations.
- Outstanding website-specific integration requirements.
- Recommended next steps.

Distinguish between:

- Features actually implemented.
- Features verified against local fixtures.
- Features verified against the target website.
- Deployment behaviour actually tested.
- Assumptions that still require validation.

Do not declare successful live booking compatibility unless the relevant behaviour has been verified.

The final implementation should prioritize correctness, reliability, security, maintainability, operational transparency, and appropriate use of the booking platform over aggressive automation.
