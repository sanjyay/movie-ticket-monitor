# Movie ticket monitor implementation plan

## Goal and current state

Deliver a read-only monitor that checks BookMyShow and District for Chennai showtimes, applies your preferences, and sends reliable ntfy alerts. One service will check both providers in turn. Each provider will have its own polling schedule, retry deadline, and pause state. The first working milestone will run end to end against local Chromium fixtures, including notification retries and restart recovery. Seat ranking and optional checkout assistance follow that milestone.

I read AGENTS.md and all 32 sections of SPECIFICATION.md. The checkout contains starter documentation and configuration placeholders. It has no application, test suite, or dependency manifest. Arch has Python 3.14.10, SQLite, uv, and cached Playwright Chromium binaries. Python 3.12 and a project virtual environment are absent. Browser startup and application tests are unverified. Playwright lists Ubuntu 24.04 as supported and omits Arch from its supported Linux distributions, so browser startup with sandboxing enabled is an early validation step. Playwright system requirements · Chromium launch options

## Provider evidence and release gates

- BookMyShow. The Chennai home page leads to a city movie catalogue. That establishes a discovery route. Show-level inventory, stable identifiers, session behavior, and permission for scheduled access still need evidence. Review the applicable terms and route restrictions before enabling the adapter. Chennai home · Movie catalogue · Terms · Robots rules
- District. The national movie page links to a Chennai catalogue. Its developer site also documents a showtime capability for its personal-use connector. That is a lead for finding a supported access route. Availability of unattended access and its rate limits remain unverified. Chennai catalogue · Terms · District developer documentation
- Validate and enable each provider independently. Require a permitted access route, a bounded movie or venue scope, and evidence for available, sold-out, pre-sale, empty, and restricted states. Record the permitted cadence and what the adapter can read. Build selectors only from observed markup. A provider can ship with showtime alerts while its seat-map or checkout capability remains disabled. The production service will require no AI, Codex, or OpenAI API.

## Module boundaries and data contracts

- Configuration and models. Load typed settings from dotenv with environment overrides. Keep TARGET_URL for single-target use with an explicit adapter. Add BOOKMYSHOW_URL and DISTRICT_URL for the combined service and reject mixed configuration forms. Share preference filters and clamp polling to each adapter’s verified limits. Use timezone-aware timestamps and decimal prices with explicit currency. Blank preference lists mean unrestricted. Apply dates to the show’s actual local calendar date, including after midnight. Rank by configured movie, date, venue, and format order, then showtime, verified price, seat quality when known, and stable ID. A show with unknown price can be listed as unverified but cannot trigger a price-qualified alert or checkout.
- Browser and adapters. browser_manager.py owns one sandboxed persistent Chromium profile under an OS lock. The monitor uses separate provider tabs and performs all synchronous Playwright calls on one thread. BookingSiteAdapter returns a confirmed listing with provider-scoped show IDs, availability, and optional prices. Navigation details remain in memory. Authentication, verification, access restrictions, network failures, and unknown markup produce distinct typed outcomes. Treat disappearance as unavailable only when the adapter confirms the listing is complete for that scope. Keep seat-map reads and checkout actions behind separate capabilities so a listing poll cannot select seats.
- Monitor and SQLite. monitor.py schedules one provider operation at a time. It persists per-provider retry deadlines and intervention states, honors both forms of Retry-After, and applies bounded jittered backoff to recoverable failures. A provider that returns 403, requires sign-in, or shows a verification challenge pauses until explicit resume and revalidation. A successful poll commits observations and any new notification events in one transaction. Use versioned migrations, UTC timestamps, WAL, busy timeouts, and retention that preserves active safety state.
- Notifications. notifier.py drains the SQLite queue independently of browser polling. Use HTTPS, optional Bearer auth, explicit timeouts, and no redirects. Retry transient failures up to three times by default, honoring ntfy’s own retry deadline. Suppress unchanged availability across restarts and apply cooldowns to repeat alerts for the same provider and show. Expire pending show alerts when that show starts or is confirmed unavailable. Recover eligible unsent events after restart. If ntfy accepted a request before the connection failed, a retry can produce a duplicate. An HTTP success confirms server acceptance. ntfy publishing · ntfy rate limits
- Seats and checkout. seat_picker.py ranks exact-size blocks using full auditorium geometry and adapter-confirmed adjacency. Unknown geometry cannot qualify a group. Checkout requires an explicit opt-in, a permitted and validated adapter, an authenticated headed session, and private browser access. Record one unresolved attempt service-wide before any seat action. Verify exact seat IDs, count, and price before proceeding. At checkout, stop automated booking actions and retain the original browser for manual payment. Report a hold or expiry only with explicit platform evidence. An uncertain result or restart requires manual review before either provider can initiate another checkout.

## Implementation phases and acceptance criteria

| Phase | Depends on | Acceptance criteria |
|---|---|---|
| 1. Foundation | Plan approval | Save this plan as PLAN.md and initialize PROGRESS.md and DECISIONS.md. Establish Python 3.12 in .venv, pin runtime and development dependencies separately, and implement configuration, models, exceptions, and --check-config. Test invalid settings, midnight windows, checkout incompatibilities, and safe error output. Verify Playwright Chromium can launch locally with sandboxing enabled. |
| 2. Persistence and reference browser | 1 | Add SQLite migrations, state transitions, profile locking, manual session initialization, and a loopback-only reference adapter. Tests prove rollback, locking, restart persistence, and correct classification of dynamic, empty, sold-out, sign-in, challenge, and changed-markup fixtures. |
| 3. Read-only monitor and ntfy | 2 | Deliver serial polling, deterministic filtering, pause and resume, durable alerts, and --once, --dry-run, and --test-alert. The diagnostic poll commands send no alerts and honor persisted safety guards. An end-to-end browser test proves a matching show produces a mocked push, repeated polling and restart suppress duplicates, failed delivery recovers, and a rate limit or pause on one provider leaves the other eligible to poll. |
| 4. Live read-only adapters and seat ranking | 3, plus each provider’s gate | Validate BookMyShow and District independently using sanitized evidence and permitted read-only smoke tests. Verify exact-size blocks, aisles, restricted and unavailable seats, irregular geometry, unknown adjacency, prices, and ties. Extend --dry-run to rank seats where opening a map is itself verified read-only. |
| 5. Optional checkout and operations | 3 for operations, 4 for checkout | Exercise simulated checkout and crash recovery before considering live assistance. Test stale seats, partial selection, price changes, ambiguous outcomes, and duplicate prevention. Complete owner-only Unix socket control, status and metrics, independent heartbeat, bounded shutdown, rotating logs, sustained-failure and recovery alerts, and optional cancellable desktop alarms. Verify paused states remain responsive. |
| 6. Ubuntu packaging and handoff | 3 for the read-only service, 5 for the full release | Package an idempotent Ubuntu 24.04 installer, separate systemd units, Xvfb, Openbox, and localhost-only VNC through SSH over Tailscale. Preserve configuration and browser profiles across installs. Add consistent SQLite backup, restore, rollback, and data-preserving uninstall. Document exact setup, health checks, and mobile remote-access steps. Leave service activation to the separately authorized deployment. |

## Validation and handoff

- Arch development. After every phase, run the relevant pytest tests plus ruff check ., ruff format --check ., and mypy from .venv. Before handoff, run the full suite with disposable profiles and databases, loopback fixtures, blocked external browser requests, and mocked ntfy. Review staged files for secrets, commit each completed phase separately, and record actual commands, results, decisions, and remaining work. Keep the supplied untracked instructions and specification untouched.
- Website and notification verification. Report fixture coverage, each provider’s live validation, and real notification delivery separately. Use --test-alert for an explicitly requested test push to the configured topic. Prefer an authenticated private topic and keep tokens, checkout URLs, session identifiers, and payment data out of logs and alerts. Keep screenshots and tracing off by default.
- Ubuntu release gate. On Arch, validate shell syntax and review unit configuration without running Ubuntu installation scripts. On Ubuntu, verify the reviewed GitHub commit under the dedicated service account, including Chromium sandboxing, display readiness, private VNC binding, stop and restart, reboot startup, and backup restore. Record actual results before calling deployment verified. This planning pass made no repository changes and ran no application tests.

## Implementation checkpoint

The locally testable implementation is complete through the deployment handoff.
The browser tests exercise headed Chromium and the entire fixture flow, including
simulated checkout and mocked delivery. The installer and units were reviewed
on Arch. Ubuntu execution, the live ntfy check, and the BookMyShow and District
access gates still need separate evidence and authorization where applicable.
See [PROGRESS.md](PROGRESS.md) for actual commands and results, and
[DECISIONS.md](DECISIONS.md) for the implementation trade-offs.

Ubuntu 24.04 remains the reference target. Ubuntu 26.04 fixture validation
passed with exact executable AppArmor rules, and the installer now accepts
both releases. The production acceptance gate still requires an authorized
install and systemd validation on the target host.

District's official guest connector supports a separate, manually invoked
showtime lookup. This delivers live reads while the background polling decision
remains unresolved. The command does not run as part of either provider adapter.

The District scheduling path is ready for provider confirmation. It uses a
pre-approved client ID and cadence, checks one movie/date, and reaches the
existing retry, SQLite, and ntfy pipeline without opening a browser.

District alerts can open a configured public movie page, with the verified
date and exact cinema/time in the message. Use this fallback unless District
provides a stable public URL for an individual screening.

Before a District ticket alert, confirm that the exact screening has an
open booking window and meets the seat count using the read-only seat map.
Limit these checks per cycle and rotate through matching shows. For
BookMyShow, record official showtime links and verify a supported automated
source before enabling the adapter.

## Repository onboarding and portability

- Provide a credential-free fixture demo and beginner setup for Linux, Windows,
  and Docker Compose.
- Keep Linux live control and Ubuntu deployment in their existing paths. Use
  Windows file locking and timezone data for native foreground runs.
- Keep ntfy as the default. Add Telegram bot setup and delivery through the
  existing queue, and test API acceptance and rate limits with mocks.
- Validate Linux and Windows in GitHub Actions and run a Docker build and
  fixture smoke test separately. Verify real phone delivery after configuring
  the chosen destination.

## Optional hosted checks

Use the existing polling and delivery queue for one-shot checks. Restore and
save private SQLite snapshots between GitHub Actions runs. Document setup,
manual notification testing, and the separate 30-second continuous mode.
