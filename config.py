import math
import os
import re
import sys
from dataclasses import dataclass, field
from datetime import date, time
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from dotenv import dotenv_values

from district_links import district_movie_link
from exceptions import ConfigError
from models import Price

DISTRICT_CONNECTOR = "https://mcp-server.district.in/v2/mcp"
INDIA_TIME = ZoneInfo("Asia/Kolkata")


@dataclass(frozen=True)
class DistrictWatch:
    movie_id: str
    day: date
    language: str
    language_id: str
    movie_link: str


@dataclass(frozen=True)
class DistrictAccess:
    client_id: str
    interval: int
    movie_id: str
    day: date
    city: str
    timezone: ZoneInfo = INDIA_TIME
    movie_link: str | None = None
    extra: DistrictWatch | None = None


@dataclass(frozen=True)
class Target:
    provider: str
    url: str
    district: DistrictAccess | None = None


@dataclass(frozen=True)
class Preferences:
    movies: tuple[str, ...]
    venues: tuple[str, ...]
    formats: tuple[str, ...]
    dates: tuple[date, ...]
    start: time
    end: time
    timezone: ZoneInfo
    count: int
    row_ratio: float
    horizontal: float
    vertical: float
    maximum: Price | None
    exclude_restricted: bool


@dataclass(frozen=True)
class Settings:
    targets: tuple[Target, ...]
    preferences: Preferences
    profile: Path
    database: Path
    socket: Path
    logs: Path
    artifacts: Path
    headless: bool
    viewport: tuple[int, int]
    locale: str
    display: str
    timeout: int
    poll_min: int
    poll_max: int
    backoff_initial: int
    backoff_max: int
    error_threshold: int
    checkout: bool
    selection_retries: int
    topic: str
    token: str = field(repr=False)
    telegram_token: str = field(repr=False)
    telegram_chat_id: str
    notification_retries: int
    notification_timeout: int
    cooldown: int
    remote_url: str
    local_alarm: bool
    alarm_sound: Path | None
    log_level: str
    log_max: int
    log_count: int
    retention: int
    heartbeat: int
    stale_heartbeat: int
    recovery_alerts: bool
    health_report_hours: int


def origin(url: str) -> tuple[str, str | None, int | None]:
    parts = urlsplit(url)
    return (
        parts.scheme,
        parts.hostname,
        parts.port
        if parts.port is not None
        else {"http": 80, "https": 443}.get(parts.scheme),
    )


def checked_url(value: str, field: str, *, fixture: bool = False) -> str:
    try:
        parts = urlsplit(value)
        scheme, host, port = origin(value)
        if (
            not host
            or (port is not None and not 0 < port < 65536)
            or parts.username is not None
            or parts.fragment
            or any(c.isspace() or ord(c) < 32 for c in value)
            or "\\" in value
            or (fixture and host not in {"127.0.0.1", "::1"})
            or (scheme not in ({"http", "https"} if fixture else {"https"}))
        ):
            raise ValueError
    except ValueError:
        raise ConfigError(f"{field}: invalid URL for this mode") from None
    return value


def load_settings(file: Path = Path(".env")) -> Settings:
    values = dotenv_values(file, interpolate=False) if file.exists() else {}
    values.update(os.environ)

    def get(key: str, default: str = "") -> str:
        return (values.get(key, default) or "").strip()

    def boolean(key: str, default: bool) -> bool:
        value = get(key, str(default)).lower()
        if value not in {"true", "false"}:
            raise ConfigError(f"{key}: expected true or false")
        return value == "true"

    def integer(key: str, default: int, low: int = 1, high: int = 86400) -> int:
        try:
            number = int(get(key, str(default)))
            if low <= number <= high:
                return number
        except ValueError:
            pass
        raise ConfigError(f"{key}: expected an integer from {low} to {high}")

    def ratio(key: str, default: float) -> float:
        try:
            number = float(get(key, str(default)))
            if 0 <= number <= 1:
                return number
        except ValueError:
            pass
        raise ConfigError(f"{key}: expected a number between zero and one")

    def items(key: str, default: str = "") -> tuple[str, ...]:
        return tuple(
            part.strip() for part in get(key, default).split(",") if part.strip()
        )

    def clock(key: str, default: str) -> time:
        value = get(key, default)
        try:
            if re.fullmatch(r"\d\d:\d\d", value):
                return time.fromisoformat(value)
        except ValueError:
            pass
        raise ConfigError(f"{key}: expected a valid HH:MM time")

    def path(key: str, default: str) -> Path:
        try:
            return Path(get(key, default)).expanduser().absolute()
        except (ValueError, RuntimeError, OSError):
            raise ConfigError(f"{key}: invalid path") from None

    single = get("TARGET_URL")
    target_values = tuple(
        (name, url)
        for name, url in (
            ("bookmyshow", get("BOOKMYSHOW_URL")),
            ("district", get("DISTRICT_URL")),
        )
        if url
    )
    adapter = get("TARGET_ADAPTER")
    if single:
        if target_values or adapter not in {"reference", "bookmyshow", "district"}:
            raise ConfigError(
                "TARGET_URL requires TARGET_ADAPTER and excludes combined targets"
            )
        target_values = ((adapter, single),)
    elif adapter or not target_values:
        raise ConfigError("configure TARGET_URL with TARGET_ADAPTER or provider URLs")
    targets = tuple(
        Target(name, checked_url(url, f"{name} target", fixture=name == "reference"))
        for name, url in target_values
    )
    channel = get("NOTIFICATION_CHANNEL", "ntfy").lower()
    topic = token = telegram_token = telegram_chat_id = ""
    if channel == "ntfy":
        topic = checked_url(get("NTFY_TOPIC_URL"), "NTFY_TOPIC_URL")
        parts = urlsplit(topic)
        if not re.fullmatch(r"/[A-Za-z0-9_-]{1,64}", parts.path) or parts.query:
            raise ConfigError("NTFY_TOPIC_URL: expected one ntfy topic path")
        token = get("NTFY_ACCESS_TOKEN")
        if token and not re.fullmatch(r"[!-~]+", token):
            raise ConfigError("NTFY_ACCESS_TOKEN: invalid header characters")
    elif channel == "telegram":
        telegram_token = get("TELEGRAM_BOT_TOKEN")
        telegram_chat_id = get("TELEGRAM_CHAT_ID")
        if not re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]+", telegram_token):
            raise ConfigError("TELEGRAM_BOT_TOKEN: expected the token from BotFather")
        if not re.fullmatch(r"-?[1-9][0-9]{0,15}", telegram_chat_id):
            raise ConfigError("TELEGRAM_CHAT_ID: expected a numeric chat ID")
    else:
        raise ConfigError("NOTIFICATION_CHANNEL: expected ntfy or telegram")
    remote = get("REMOTE_ACCESS_URL")
    if remote:
        checked_url(remote, "REMOTE_ACCESS_URL")
        if urlsplit(remote).query:
            raise ConfigError("REMOTE_ACCESS_URL: query parameters are unsupported")
    headless = boolean("HEADLESS", False)
    checkout = boolean("ENABLE_CHECKOUT_ASSISTANCE", False)
    monitor_only = boolean("MONITOR_ONLY", True)
    stop_after = boolean("STOP_AFTER_CHECKOUT", True)
    if checkout == monitor_only or (
        checkout and (headless or not remote or not stop_after)
    ):
        raise ConfigError(
            "checkout requires headed mode, remote access and stop-after-checkout"
        )
    if checkout and any(target.provider != "reference" for target in targets):
        raise ConfigError("checkout is supported only by the loopback simulator")
    if not boolean("PAUSE_ON_ACCESS_RESTRICTION", True):
        raise ConfigError("PAUSE_ON_ACCESS_RESTRICTION must be true")
    if boolean("INCLUDE_CHECKOUT_LINK", False):
        raise ConfigError("use REMOTE_ACCESS_URL instead of checkout links")
    if boolean("ENABLE_ERROR_SCREENSHOTS", False):
        raise ConfigError("automatic screenshots are unsupported")
    low = integer("POLL_INTERVAL_MIN", 30)
    high = integer("POLL_INTERVAL_MAX", 60, low)
    initial = integer("BACKOFF_INITIAL", 30)
    backoff = integer("BACKOFF_MAX", 900, initial)
    heartbeat = integer("HEARTBEAT_INTERVAL", 60)
    stale = integer("STALE_HEARTBEAT_THRESHOLD", 180, heartbeat + 1)
    horizontal = ratio("HORIZONTAL_WEIGHT", 0.65)
    vertical = ratio("VERTICAL_WEIGHT", 0.35)
    if not math.isclose(horizontal + vertical, 1.0, abs_tol=1e-9):
        raise ConfigError("HORIZONTAL_WEIGHT and VERTICAL_WEIGHT must sum to one")
    try:
        timezone = ZoneInfo(get("TIMEZONE", "Asia/Kolkata"))
    except (ValueError, ZoneInfoNotFoundError):
        raise ConfigError("TIMEZONE: expected a valid IANA timezone") from None
    try:
        dates = tuple(date.fromisoformat(value) for value in items("SHOW_DATE_FILTERS"))
        if any(
            value.isoformat() != raw
            for value, raw in zip(dates, items("SHOW_DATE_FILTERS"))
        ):
            raise ValueError
    except ValueError:
        raise ConfigError("SHOW_DATE_FILTERS: expected YYYY-MM-DD values") from None
    if any(target.provider == "district" for target in targets):
        if channel == "ntfy" and (
            not token or urlsplit(topic).hostname == "example.invalid"
        ):
            raise ConfigError(
                "Scheduled District alerts require a configured ntfy topic and access token."
            )
        client_id = get("DISTRICT_APPROVED_CLIENT_ID")
        if not client_id or not re.fullmatch(r"[!-~]{1,250}", client_id):
            raise ConfigError(
                "Scheduled District access requires DISTRICT_APPROVED_CLIENT_ID from District."
            )
        minimum = integer("DISTRICT_APPROVED_MIN_INTERVAL_SECONDS", 0)
        movie_id = get("DISTRICT_MOVIE_ID")
        city = get("DISTRICT_CITY", "Chennai")
        if (
            len(dates) != 1
            or not re.fullmatch(r"[0-9]{1,20}", movie_id)
            or not 3 <= len(city) <= 100
            or not city.isprintable()
        ):
            raise ConfigError(
                "District needs one SHOW_DATE_FILTERS date, a numeric DISTRICT_MOVIE_ID, and a city."
            )
        movie_link = None
        if raw_link := get("DISTRICT_MOVIE_PAGE_URL"):
            try:
                movie_link = district_movie_link(
                    raw_link, movie_id=movie_id, day=dates[0]
                )
            except ValueError:
                raise ConfigError(
                    "DISTRICT_MOVIE_PAGE_URL must be a public District movie page for DISTRICT_MOVIE_ID."
                ) from None
        extra = None
        extra_keys = ("MOVIE_ID", "DATE", "LANGUAGE", "LANGUAGE_ID", "MOVIE_PAGE_URL")
        if any(get(f"DISTRICT_EXTRA_{key}") for key in extra_keys):
            extra_id, raw_day, language, language_id, url = (
                get(f"DISTRICT_EXTRA_{key}") for key in extra_keys
            )
            try:
                extra_day = date.fromisoformat(raw_day)
                if (
                    not re.fullmatch(r"[0-9]{1,20}", extra_id)
                    or raw_day != extra_day.isoformat()
                    or (extra_id, extra_day) == (movie_id, dates[0])
                    or not 1 <= len(language) <= 50
                    or not language.isprintable()
                    or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", language_id)
                ):
                    raise ValueError
                extra = DistrictWatch(
                    extra_id,
                    extra_day,
                    language,
                    language_id,
                    district_movie_link(url, movie_id=extra_id, day=extra_day),
                )
            except ValueError:
                raise ConfigError(
                    "DISTRICT_EXTRA_* requires a distinct movie/date, language ID and public movie URL."
                ) from None
        access = DistrictAccess(
            client_id,
            minimum,
            movie_id,
            dates[0],
            city,
            movie_link=movie_link,
            extra=extra,
        )
        if any(
            target.provider == "district" and target.url != DISTRICT_CONNECTOR
            for target in targets
        ):
            raise ConfigError("District target must be its official connector URL.")
        targets = tuple(
            Target(target.provider, target.url, access)
            if target.provider == "district"
            else target
            for target in targets
        )
    maximum = None
    if raw_limit := get("MAX_TICKET_PRICE"):
        try:
            maximum = Price(Decimal(raw_limit), get("TICKET_CURRENCY", "INR"))
        except (InvalidOperation, ValueError):
            raise ConfigError(
                "MAX_TICKET_PRICE: expected a nonnegative price and currency"
            ) from None
    alarm = boolean("ENABLE_LOCAL_ALARM", False)
    sound = path("ALARM_SOUND_PATH", ".") if get("ALARM_SOUND_PATH") else None
    if alarm and (
        sound is None or not sound.is_file() or not os.access(sound, os.R_OK)
    ):
        raise ConfigError("ALARM_SOUND_PATH: expected a readable file")
    level = get("LOG_LEVEL", "INFO").upper()
    if level not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
        raise ConfigError("LOG_LEVEL: invalid severity")
    profile = path("BROWSER_PROFILE_PATH", "./browser_profile")
    database = path("STATE_DB_PATH", "./data/state.db")
    socket = path("CONTROL_SOCKET_PATH", "./runtime/control.sock")
    logs = path("LOG_DIRECTORY", "./logs")
    directories = [profile, database.parent, logs]
    # systemd creates RuntimeDirectory only when the service starts.
    if sys.platform.startswith("linux") and (
        socket.parent.exists() or not socket.is_relative_to("/run")
    ):
        directories.append(socket.parent)
    for directory in directories:
        ancestor = next(
            candidate
            for candidate in (directory, *directory.parents)
            if candidate.exists()
        )
        if not ancestor.is_dir() or not os.access(ancestor, os.W_OK | os.X_OK):
            raise ConfigError("runtime directories require a writable parent")
    if database.exists() and (
        not database.is_file() or not os.access(database, os.W_OK)
    ):
        raise ConfigError("STATE_DB_PATH must be a writable file")
    if sys.platform.startswith("linux") and len(os.fsencode(socket)) >= 108:
        raise ConfigError("CONTROL_SOCKET_PATH is too long")
    locale = get("BROWSER_LOCALE", "en-IN")
    display = get("DISPLAY", ":99")
    if not re.fullmatch(r"[A-Za-z]{2,8}(-[A-Za-z0-9]{1,8})*", locale):
        raise ConfigError("BROWSER_LOCALE: expected a locale such as en-IN")
    if (
        os.name != "nt"
        and not headless
        and not re.fullmatch(r":[0-9]+(\.[0-9]+)?", display)
    ):
        raise ConfigError("DISPLAY: expected a local display such as :99")
    return Settings(
        targets,
        Preferences(
            items("MOVIE_FILTERS"),
            items("VENUE_FILTERS"),
            items("FORMAT_FILTERS", "IMAX 3D,IMAX 2D,4DX,2D"),
            dates,
            clock("TIME_WINDOW_START", "18:00"),
            clock("TIME_WINDOW_END", "23:30"),
            timezone,
            integer("SEAT_COUNT", 2, high=100),
            ratio("PREFERRED_ROW_RATIO", 0.75),
            horizontal,
            vertical,
            maximum,
            boolean("EXCLUDE_RESTRICTED_SEATS", True),
        ),
        profile,
        database,
        socket,
        logs,
        path("ARTIFACT_DIRECTORY", "./artifacts"),
        headless,
        (
            integer("BROWSER_VIEWPORT_WIDTH", 1920, high=8192),
            integer("BROWSER_VIEWPORT_HEIGHT", 1080, high=8192),
        ),
        locale,
        display,
        integer("NAVIGATION_TIMEOUT", 30, high=120),
        low,
        high,
        initial,
        backoff,
        integer("MAX_CONSECUTIVE_ERRORS", 5),
        checkout,
        integer("MAX_SELECTION_RETRIES", 2, low=0),
        topic,
        token,
        telegram_token,
        telegram_chat_id,
        integer("NOTIFICATION_RETRIES", 3, high=20),
        integer("NOTIFICATION_TIMEOUT", 10, high=60),
        integer("ALERT_COOLDOWN_SECONDS", 300, low=0),
        remote,
        alarm,
        sound,
        level,
        integer("LOG_MAX_BYTES", 10485760, high=1000000000),
        integer("LOG_BACKUP_COUNT", 5, high=50),
        integer("EVENT_RETENTION_DAYS", 30, high=3650),
        heartbeat,
        stale,
        boolean("ENABLE_RECOVERY_ALERTS", True),
        integer("HEALTH_REPORT_INTERVAL_HOURS", 24, low=0),
    )
