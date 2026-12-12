# Movie Ticket Monitor

Watch for movie ticket availability and send an alert to your phone through
**ntfy or a Telegram bot**. The monitor runs on your own machine and keeps its
state in SQLite. It has no AI service dependency.

Start with the built-in demo. It runs locally, shows how seat ranking works, and
requires no booking account or notification credentials.

## 1. Get the code

Clone the repository with Git:

```sh
git clone https://github.com/sanjyay/movie-ticket-monitor.git
cd movie-ticket-monitor
```

## 2. Run the demo

Choose one setup. The expected result is a JSON report containing
`"outcome": "ok"` and ranked seats for **Example Feature**.

### Linux

Install Python 3.12 and its venv support using your distribution's package
manager. Run these commands from the project directory:

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m playwright install chromium
.venv/bin/python scripts/demo.py
```

If Chromium reports missing system libraries, follow the
[Playwright browser dependency instructions](https://playwright.dev/python/docs/browsers#install-system-dependencies)
for your distribution. The [Ubuntu deployment guide](docs/DEPLOYMENT.md)
covers unattended operation with systemd, Tailscale, private remote desktop,
session setup, and backup and restore.

### Windows (PowerShell)

Install 64-bit Python 3.12 with the Windows Python launcher. Clone the repo into
a folder that only your Windows user can access. Run PowerShell as your normal
user:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m playwright install chromium
.\.venv\Scripts\python.exe scripts/demo.py
```

Windows runs the monitor in the foreground. Use **Ctrl+C** in its terminal to
stop it. The live `control.py` commands, systemd tools, and Linux desktop alarms
require Linux. The Windows install uses your folder's Windows permissions to
protect the configuration and runtime state.

### Docker Compose (Linux or Docker Desktop on Windows)

Use Docker with the Compose plugin. In Docker Desktop, use **Linux containers**.
Copy the example configuration with `cp .env.example .env` on Linux or
`Copy-Item .env.example .env` in PowerShell, then run:

```sh
docker compose build
docker compose run --rm monitor python scripts/demo.py
```

The demo serves its example pages inside the container. The regular container
runs headless as an unprivileged user with a Chromium sandbox, publishes no
ports, and keeps state in the `monitor-data` named volume. The Compose service
forces read-only mode. It uses the [Playwright seccomp profile](https://playwright.dev/python/docs/docker#crawling-and-scraping)
stored in [docker/](docker/).

## 3. Receive a test alert

For native installs, first copy `.env.example` to `.env` as shown above. On
Linux, run `chmod 600 .env`. Edit `.env` in a text editor and keep it private.
Shell environment variables take precedence for native runs.

### Option A · ntfy

1. Create a private topic on an ntfy server with authentication. Give the monitor
   a publish token and use separate authorized subscriber credentials on your
   phone.
2. Install the ntfy app, add the server, and subscribe to the same topic.
3. Set these values in `.env` using your own topic and token.

```dotenv
NOTIFICATION_CHANNEL=ntfy
NTFY_TOPIC_URL=https://your-ntfy-server.example/movie-alerts
NTFY_ACCESS_TOKEN=your-publish-token
```

See the [ntfy publishing guide](https://docs.ntfy.sh/publish/) or the
[private Tailscale setup](docs/DEPLOYMENT.md#private-ntfy-over-tailscale).

### Option B · Telegram

1. In Telegram, open the official [@BotFather](https://t.me/BotFather) chat and
   send `/newbot`. Follow the prompts and save the bot token privately.
2. Open your new bot's private chat, tap **Start**, then send it a unique
   message you can type again.
3. Run the helper below. Enter your exact message and paste the token at the
   hidden prompt. Copy the `TELEGRAM_CHAT_ID` it prints.

   - **Linux:** `.venv/bin/python scripts/telegram_chat_id.py`
   - **Windows:** `.\.venv\Scripts\python.exe scripts/telegram_chat_id.py`
   - **Docker:** `docker compose run --rm monitor python scripts/telegram_chat_id.py`

4. Edit `.env` with the token and the chat ID.

```dotenv
NOTIFICATION_CHANNEL=telegram
TELEGRAM_BOT_TOKEN=your-BotFather-token
TELEGRAM_CHAT_ID=your-numeric-chat-id
```

Use a dedicated bot for the monitor. The application sends outbound alerts and
needs no Telegram webhook or phone number. If discovery returns HTTP 409, check
whether another program or webhook is already consuming that bot's updates.
See [Telegram bot creation](https://core.telegram.org/bots/features#creating-a-new-bot)
and the [Bot API](https://core.telegram.org/bots/api).

Run the command for your setup and check that the labeled test message appears
on your phone. A successful API response confirms acceptance by the service.

- **Linux:** `.venv/bin/python main.py --test-alert`
- **Windows:** `.\.venv\Scripts\python.exe main.py --test-alert`
- **Docker:** `docker compose run --rm monitor python main.py --test-alert`

Select one notification destination per instance. Restart after changing it.
Pending alerts go to the destination configured when they are sent.

## 4. Check movie availability

- **District guest lookup:** Run `python district_lookup.py --movie "Exact movie title"`
  using the Python executable from your setup. It defaults to Chennai and accepts
  `--city`, `--date DD-MM-YYYY`, and `--movie-id`. In Docker, prefix the command
  with `docker compose run --rm monitor`.
- **Scheduled District alerts:** Set up the provider-approved client and minimum
  poll interval before running unattended. See the
  [adapter requirements](docs/adapter-development.md) and the District settings
  in [.env.example](.env.example).
- **BookMyShow:** Scheduled monitoring is currently disabled.
- **Checkout:** Seat selection is limited to the local simulator. Live checks are
  read-only. Payment and verification remain manual.

After configuring an approved target, run `main.py --check-config`, then
`main.py --dry-run` with your environment's Python command. Use `HEADLESS=true`
for native headless operation. Start with `python main.py` or
`docker compose up -d --build`. The example loopback target is for the demo and
needs a fixture server if you configure a continuous local run.

Use `main.py --status`, `--health`, or `--metrics` to inspect the monitor. For a
running container, use `docker compose exec monitor python main.py --health`
and `docker compose logs -f monitor`. Stop it with `docker compose down`, which
preserves the named volume.

## Choose how often to check

### Local or Docker 30-second checks

Use the continuous monitor on a computer or server that stays on. Set these
values in `.env`, then restart the monitor.

```dotenv
POLL_INTERVAL_MIN=30
POLL_INTERVAL_MAX=30
```

District's approved minimum still applies. For example, an approved minimum
of 60 seconds means the monitor waits at least 60 seconds. Backoff can extend
the wait after failures. The same Telegram or ntfy settings work in both modes.

### GitHub Actions five-minute checks

[Set up the GitHub Actions option](docs/GITHUB_ACTIONS.md) to run periodic
checks while your computer is off. You can send a test alert from GitHub
before enabling scheduled checks. GitHub Actions supports a minimum interval
of five minutes.

## How it fits together

```mermaid
flowchart LR
    Provider[Booking provider or demo] --> Monitor[Monitor and seat ranking]
    Monitor --> Store[(SQLite state and alert queue)]
    Store --> Worker[Notification worker]
    Worker --> Phone[ntfy or Telegram]
```

- [Architecture and operations](docs/architecture.md)
- [Deployment and troubleshooting](docs/DEPLOYMENT.md)
- [Agent handoff](AGENTS.md) and [current progress](PROGRESS.md)

## License

Movie Ticket Monitor is available under the [MIT License](LICENSE). The
vendored Chromium sandbox profile is covered by the
[Playwright license](docker/LICENSE.playwright).
