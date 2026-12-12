# Run the monitor from GitHub Actions

Use this option if you want GitHub to check District while your computer is
off. Each run checks once and exits. It uses the same Telegram or ntfy alerts
as the local monitor. GitHub's minimum schedule is **five minutes**, and runs
can be delayed or skipped. Use [local or always-on Docker setup](../README.md#local-or-docker-30-second-checks)
if you need 30-second polling and your provider allows it.

## 1. Test your notifications

1. Create a Telegram bot and find your chat ID using the
   [Telegram setup steps](../README.md#option-b--telegram).
2. In your GitHub repository, open **Settings → Secrets and variables →
   Actions → Secrets → New repository secret**. Add `TELEGRAM_BOT_TOKEN` and
   `TELEGRAM_CHAT_ID`. For ntfy, add `NTFY_TOPIC_URL` and
   `NTFY_ACCESS_TOKEN` as secrets, and set the Actions **variable**
   `NOTIFICATION_CHANNEL` to `ntfy`. The workflow defaults to Telegram.
3. Open **Actions → Movie Ticket Monitor → Run workflow**, choose the default
   branch and select `test-alert`. Look for the test message on your phone.
   This mode needs only notification credentials.

## 2. Give the workflow private storage

The runner starts fresh every time. It restores a private SQLite snapshot
before checking and saves it afterward. This remembers earlier alerts, retry
deadlines, and provider pauses.

1. In Cloudflare, [enable R2 and create a Standard bucket](https://developers.cloudflare.com/r2/get-started/).
   Keep public access disabled. R2 has a [monthly free allowance](https://developers.cloudflare.com/r2/pricing/#free-tier)
   for Standard storage and requests. Usage over the allowance can incur charges.
2. [Create R2 S3 credentials](https://developers.cloudflare.com/r2/api/tokens/)
   with **Object Read & Write** access scoped to that bucket. Use a dedicated
   bucket for this monitor.
3. Add these GitHub Actions settings.

   | Setting | Kind | Value |
   | --- | --- | --- |
   | `R2_ACCOUNT_ID` | Variable | Your Cloudflare account ID |
   | `R2_BUCKET` | Variable | The private bucket name |
   | `R2_ACCESS_KEY_ID` | Secret | The R2 access key ID |
   | `R2_SECRET_ACCESS_KEY` | Secret | The R2 secret access key |

Use one scheduled monitor per bucket. The workflow uses the object
`movie-monitor.sqlite3` and checks its version before replacing it.

## 3. Run your first District check

Scheduled District use requires an [approved client and minimum polling interval](adapter-development.md).
Register the GitHub-hosted use with District if required by your approval.
Add these Actions settings.

| Setting | Kind | Value |
| --- | --- | --- |
| `DISTRICT_APPROVED_CLIENT_ID` | Secret | Client ID approved for this use |
| `DISTRICT_APPROVED_MIN_INTERVAL_SECONDS` | Variable | Minimum interval District approved |
| `DISTRICT_MOVIE_ID` | Variable | Numeric District movie ID |
| `SHOW_DATE_FILTERS` | Variable | One date in `YYYY-MM-DD` format |
| `DISTRICT_CITY` | Variable | Optional. Defaults to Chennai |
| `DISTRICT_MOVIE_PAGE_URL` | Variable | Optional. Public movie link for alerts |
| `TIME_WINDOW_START` / `TIME_WINDOW_END` | Variable | Optional. Venue-local hours, default `00:00`–`23:59` |

Run the workflow manually with `initialize-and-check` once. It creates the
state object only if the key is missing. Later manual runs use `check`.
An unchanged listing should produce no new alert after an eligible poll.

## 4. Enable or pause the schedule

Set the Actions variable `MONITOR_ENABLED` to `true`. The workflow checks at
minutes 02, 07, 12, and so on. It skips an early run if the persisted provider
interval or backoff is still active. To pause scheduled runs, remove this
variable or set it to `false`. Manual runs remain available.

Look under **Actions → Movie Ticket Monitor** for outcomes. `deferred` means the
stored deadline has yet to pass. `paused` means the monitor needs review before
continuing. If state cannot be restored, the workflow stops before checking.
If a runner is terminated or the snapshot upload fails after an alert is sent,
the next run may repeat that alert.

GitHub disables scheduled workflows after 60 days of inactivity in public
repositories. See [GitHub scheduling rules](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule).
