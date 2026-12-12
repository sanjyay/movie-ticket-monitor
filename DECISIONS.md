# Implementation decisions

- The loopback simulator uses an explicit fixture contract. BookMyShow and District
  remain disabled until there is verified evidence and permission for each route.
- Python 3.12 is the common baseline. Production has no AI dependencies.
- Price limits apply to each ticket in the configured currency. Unknown prices do
  not qualify against a ceiling. Adjacency must come directly from the adapter.
- One service thread owns Playwright. The socket, heartbeat, and notification
  worker use their own SQLite connections so a provider delay leaves them
  responsive. Both providers share one checkout latch.
- Show observations and their alerts use a transactional SQLite outbox.
  The worker honors persisted deadlines and bounds retries and queue size.
  A lost HTTP acknowledgement can result in a duplicate push.
- All checkout mutations are simulated. An uncertain action keeps the browser
  and checkout latch for the owner. The review and abort controls document an
  owner's action in the browser and leave monitoring paused.
- Production uses immutable Git commit releases. Configuration and runtime state
  live outside the checkout. Backup uses SQLite's backup API. Restore is
  offline, refuses an unresolved checkout, and starts the service paused.
- License selection needs the repository owner's decision. The documentation
  identifies the repository as private and grants no distribution license.

- On Ubuntu 24.04 and 26.04, AppArmor grants user namespace access to the exact
  headless and headed Chromium executables in the selected root-owned release.
  The installer tests sandboxed startup before switching releases and uses
  the same two profile names for a rollback. The system-wide namespace policy
  stays in effect.

- The District lookup is separate from the service. It uses the provider's
  public guest flow to make one requested lookup, allows only known read
  operations, and handles OAuth tokens in memory. The daemon stays disabled
  for live District access until unattended polling terms are established.

- Scheduled District uses the approved connector client and minimum interval,
  with one film and one date per configuration. It does not create guest
  client registrations. A substituted date fails the poll and a missing
  listing does not assert a sellout.
- Private notifications use a pinned ntfy container bound to loopback and a
  separate tailnet HTTPS port. Publisher and phone accounts have separate,
  narrow topic ACLs.

- District notifications carry a validated public movie page and the confirmed
  date. The outbox keeps the URL with its original show, even across a restart
  or a configuration change. Session, checkout and payment URLs are excluded.

- District listing counts are used to find candidates. The read-only seat map
  confirms that booking is open for the exact screening and that enough seats
  can be booked. The monitor checks up to four candidates per lookup cycle.
  SQLite schema v4 expires pending District ticket alerts from earlier
  releases so they need fresh confirmation before delivery.

## Portable runtime and notification destination

- Windows uses OS file locking and folder ACLs. The foreground service can be
  stopped with Ctrl+C and inspected through the SQLite-backed CLI. Linux retains
  the owner-verified Unix control socket and native deployment tools.
- The Docker image uses an unprivileged Linux user, sandboxed Chromium with
  Playwright's seccomp profile, a named state volume, and no published ports.
  Compose forces headless and read-only operation.
- ntfy remains the default. Telegram is a selectable alternative with a fixed
  Bot API endpoint and the same durable retry queue. Selecting one destination
  keeps delivery and retry state consistent with existing databases. Pending
  events follow the destination configured when they are sent.

## Scheduled checks on GitHub

GitHub Actions starts a temporary runner for each check, so it stores SQLite
snapshots in a private Cloudflare R2 bucket. Conditional writes guard against
overwriting a newer snapshot. The workflow serializes jobs and preserves the
provider deadlines in that database. The hosted schedule uses five minutes.
Continuous local and Docker runs can use 30 seconds when provider policy permits.
