# Architecture and operations

The service schedules provider work serially. The synchronous Playwright driver,
browser context, and pages stay on the main thread. Chromium uses a persistent
profile with a file lock. The heartbeat, Unix socket, and notification worker
use independent SQLite connections. The notifier can retry while the browser is
waiting or paused.

```mermaid
stateDiagram-v2
    [*] --> Initializing
    Initializing --> Monitoring: confirmed listing
    Monitoring --> RateLimited: retry deadline
    Monitoring --> Recovering: network or browser error
    RateLimited --> Monitoring: deadline and successful poll
    Recovering --> Monitoring: successful poll
    Monitoring --> Paused: manual pause or access intervention
    Paused --> Monitoring: operator resume and successful poll
    Monitoring --> AwaitingUser: simulated checkout verified
    AwaitingUser --> Paused: operator confirms review
    Monitoring --> ShuttingDown
    Paused --> ShuttingDown
    AwaitingUser --> ShuttingDown
    ShuttingDown --> Stopped
```

The database records prior abnormal stops, pending notifications, and provider
deadlines. A successful poll writes observations and notification events in the
same transaction. Unknown or incomplete listings cannot confirm that a missing
show became unavailable. The scheduler honors both HTTP-date and numeric
`Retry-After` values. Authentication prompts, verification, and access denial
pause that provider. Global resume explicitly releases all provider pauses and
subjects each provider to its existing deadline and fresh listing checks.

Showtime ordering is movie, date, venue, format, time, verified price, then
provider-scoped show ID. Seat maps are read only on a dry run or as part of the
opted-in local simulator. The ranking uses complete auditorium bounds and
adapter-reported edges, including when labels are nonconsecutive. Unavailable
and restricted seats can establish bounds. Scoring prefers a centered block and
the configured depth. Ties use the center distance, row distance, verified price
in the target currency, and stable identifiers. For (n) seats and a requested
group size (k), sorting and ranking take (O(n \log n + nk)) time and up to
(O(nk)) space for the returned groups.

The checkout latch is inserted before the first selection and shared by all
providers. Each simulated click requires the exact seat ID and is followed by a
price and selection check. Changed or uncertain state keeps the latch and
browser open. A restart changes the attempt to manual review. Inspect the
original browser and resolve or clear the attempt manually before issuing
`review-checkout` or `abort-checkout`. Those commands record your confirmation
and leave the service paused. They perform no browser actions. After review,
`resume` resumes checks. The same show cannot start a second checkout while
its attempt identity is retained. Only explicit, verified evidence can produce
a hold alert or stated expiry.

```mermaid
stateDiagram-v2
    [*] --> Pending: observation committed
    Pending --> Delivered: ntfy HTTP 2xx
    Pending --> Pending: transient failure and retry deadline
    Pending --> Failed: permanent response or exhausted attempts
    Pending --> Expired: show starts, closes or reaches alert TTL
    Pending --> Dropped: queue capacity
```

An available show creates one event until it changes eligibility. Reopening
during the cooldown suppresses that repeat. A pending availability event
expires at showtime, on a confirmed change that invalidates it, or after one
day. The queue is capped at 5,000 pending events, dropping old availability
alerts first under saturation. Terminal events, history, and stale observations
are retained for the configured interval. SQLite reuses deleted pages.
Authentication safety state and unresolved checkout are not subject to retention.
Remote delivery is at least once when a response is lost. ntfy can accept an
alert whose response never reaches the sender. An in-flight send can also race
with a later change in availability.

`reload-config` reloads preferences, polling and backoff bounds, error threshold,
cooldown, retention, and health notification settings. Changes to browser
identity, target URLs, delivery or runtime paths require a service restart. Job
requests report acceptance immediately. Check the logs for reload results.
`acknowledge` cancels optional audio independently of remote delivery.

Health exit codes are 0 for healthy, deliberately paused, rate-limited, or
awaiting intervention, 1 for starting or degraded, and 2 for stale, stopped,
or unreadable state. Inspect JSON status for the actual provider outcomes. A
heartbeat confirms the process can write state. Poll timestamps and provider
failures indicate whether it has checked inventory successfully. An external
monitor is needed for loss of power or Internet access. For example, configure
an external dead-man's-switch to expect a periodic check-in from an authorized
operator-managed timer. Send a check-in only when your required provider has a
recent successful poll and the service passes the corresponding health checks.

## Repository map

```text
.
├── main.py, config.py, models.py, exceptions.py
├── browser_manager.py, session_init.py, adapters/
├── monitor.py, seat_picker.py, checkout.py, retry.py
├── state_store.py, notifier.py
├── service.py, control.py, health.py, logging_config.py
├── requirements*.in, requirements*.txt, pyproject.toml, .env.example
├── deployment/
│   ├── install.sh, display.sh, uninstall.sh
│   ├── backup.sh, restore.sh, maintenance.py
│   └── systemd/
├── scripts/
├── tests/
│   └── fixtures/
├── docs/
└── README.md, PLAN.md, PROGRESS.md, DECISIONS.md
```
