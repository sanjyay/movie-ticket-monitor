# Movie ticket monitor

A self-hosted Python service for checking showtime availability and sending ntfy
alerts. The current release runs end to end with a loopback booking simulator.
District showtimes are available through a separate on-demand guest lookup.
Background checks for BookMyShow and District remain disabled. See the [provider integration requirements](docs/adapter-development.md).

```mermaid
flowchart LR
    Site["Local booking fixture"] --> Browser["Sandboxed Chromium"]
    Browser --> Monitor["Adapter and scheduler"]
    Monitor --> DB[("SQLite state and outbox")]
    DB --> Worker["Notification worker"]
    Worker --> Ntfy["Private ntfy topic"]
    Control["Owner-only Unix socket"] --> Monitor
    Desktop["Private VNC over SSH"] --> Browser
```

## Run locally

Use Python 3.12 or newer on the development machine. Install dependencies and
Chromium in the project virtual environment. Playwright uses an Ubuntu fallback
build on Arch. Browser launch was tested separately from production packaging.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt -r requirements-dev.txt
export PLAYWRIGHT_BROWSERS_PATH="$PWD/.venv/browsers"
.venv/bin/python -m playwright install chromium
xvfb-run -a .venv/bin/python -m pytest
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/mypy
```

The headed checkout cases require Xvfb or a private test display. Run tests with
disposable browser profiles and databases. The tests use local HTML, and mock
ntfy. Ubuntu-specific package installation lives under `deployment/`.

To try it locally, copy [.env.example](.env.example) to `.env` with mode 0600,
set `HEADLESS=true`, then use two terminals from the project directory.

```sh
.venv/bin/python -m http.server 8765 --bind 127.0.0.1 --directory tests/fixtures
```

```sh
export PLAYWRIGHT_BROWSERS_PATH="$PWD/.venv/browsers"
.venv/bin/python main.py --check-config
.venv/bin/python main.py --dry-run
```

The dry run reports the example show and the best seat groups. It sends no alert
and respects persisted pauses and retry deadlines. The currently allowed fixture
target is a literal loopback address. Its browser requests stay on that origin.
`--once` checks listings without reading seat maps. Consecutive diagnostic
commands honor the configured minimum polling delay. Closing the fixture
server leaves state in the ignored local runtime directories.

## Look up a District movie

Check an exact film title in Chennai using District's guest connector. This
prints the cinema, showtime, price range, and reported seats left.

```sh
.venv/bin/python district_lookup.py --movie 'Exact movie title'
```

Use `--date DD-MM-YYYY` for a specific India date, `--city` to change the city,
or `--movie-id` instead of the title if District has more than one match. The
command uses the existing Python environment and needs no phone number, OTP,
browser, or AI service. It runs once, leaves the monitor service settings
alone, and performs no booking. [District developer documentation](https://studio.district.in/mcp/).

## Configure and operate

- The environment overrides dotenv values. Set `MOVIE_FILTERS`,
  `VENUE_FILTERS`, `FORMAT_FILTERS`, and `SHOW_DATE_FILTERS` as ordered
  comma-separated preferences. Matching ignores case and extra whitespace.
  An empty list allows any value. Dates refer to the actual calendar date at
  the venue, including in a window that crosses midnight.
- Set `MAX_TICKET_PRICE` and `TICKET_CURRENCY` to require a verified price
  per seat. `SEAT_COUNT`, row ratio, scoring weights, and restricted-seat
  policy control seat ranking. Seat maps must confirm physical adjacency.
- Keep `MONITOR_ONLY=true` for read-only operation. Checkout is available
  only in the simulator with `MONITOR_ONLY=false`,
  `ENABLE_CHECKOUT_ASSISTANCE=true`, `HEADLESS=false`, a private HTTPS
  `REMOTE_ACCESS_URL`, and `STOP_AFTER_CHECKOUT=true`. There is no payment
  interaction. `MAX_SELECTION_RETRIES` bounds read-only revalidation.
- Set `NTFY_TOPIC_URL` to your private HTTPS topic and set
  `NTFY_ACCESS_TOKEN` to a restricted publishing token. Configure your phone
  to subscribe with its own authorized credentials. Check notification
  permissions, background activity, and urgent alert settings. Run
  `.venv/bin/python main.py --test-alert` to send one real labelled push.
  HTTP acceptance and phone delivery are separate checks. [ntfy publishing guide](https://docs.ntfy.sh/publish/).
- `.venv/bin/python main.py` starts the service. Use `--status`, `--health`
  and `--metrics` to inspect it. `python control.py` supports `status`,
  `pause [provider]`, `resume [provider]`, `acknowledge`, `reload-config`,
  `review-checkout`, `abort-checkout`, and `stop`. Use the same venv and
  config file for the service and its controls.

See the [Ubuntu handoff](docs/DEPLOYMENT.md) for installation, session
initialization, Tailscale and mobile access, systemd commands, backup, and
rollback. See [architecture and operations](docs/architecture.md) for retry,
recovery, and control semantics, and [progress](PROGRESS.md) for actual results.

This is a private repository. A distribution license has not been selected.
