import logging
import random
import unicodedata
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from time import monotonic

from adapters.base import BookingSiteAdapter
from adapters.district import DistrictAdapter
from browser_manager import BrowserManager
from checkout import assist
from config import INDIA_TIME, Preferences, Settings, Target
from exceptions import INTERVENTION, FailureKind, SiteError
from models import Availability, ShowTime
from retry import retry_deadline
from seat_picker import rank_blocks
from state_store import Observation, StateStore

LOG = logging.getLogger(__name__)


def normalize(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def matches(show: ShowTime, prefs: Preferences, now: datetime) -> bool:
    local = show.starts.astimezone(prefs.timezone)
    clock = local.time()
    in_window = (
        prefs.start <= clock <= prefs.end
        if prefs.start <= prefs.end
        else clock >= prefs.start or clock <= prefs.end
    )
    return (
        show.starts > now
        and show.availability == Availability.AVAILABLE
        and (show.available_seats is None or show.available_seats >= prefs.count)
        and in_window
        and (not prefs.dates or local.date() in prefs.dates)
        and all(
            not allowed or normalize(value) in {normalize(item) for item in allowed}
            for value, allowed in (
                (show.movie.title, prefs.movies),
                (show.venue.name, prefs.venues),
                (show.format, prefs.formats),
            )
        )
        and (
            not prefs.maximum
            or (
                show.price is not None
                and show.price.currency == prefs.maximum.currency
                and show.price.amount <= prefs.maximum.amount
            )
        )
    )


def rank_shows(
    shows: tuple[ShowTime, ...], prefs: Preferences, now: datetime
) -> list[ShowTime]:
    def order(value: str, choices: tuple[str, ...]) -> int:
        return tuple(map(normalize, choices)).index(normalize(value)) if choices else 0

    return sorted(
        (show for show in shows if matches(show, prefs, now)),
        key=lambda show: (
            order(show.movie.title, prefs.movies),
            prefs.dates.index(show.starts.astimezone(prefs.timezone).date())
            if prefs.dates
            else 0,
            order(show.venue.name, prefs.venues),
            order(show.format, prefs.formats),
            show.starts,
            (0, show.price.currency, show.price.amount) if show.price else (1, "", 0),
            show.id,
        ),
    )


def describe(show: ShowTime, prefs: Preferences) -> str:
    local = show.starts.astimezone(prefs.timezone)
    price = (
        f"{show.price.amount:f} {show.price.currency}" if show.price else "unverified"
    )
    seats = ""
    if show.available_seats is not None:
        seats = f"\nReported seats left: {show.available_seats} (may be apart)"
        if show.price:
            price = f"up to {price}"
    start = local.strftime("%Y-%m-%d %H:%M %Z")
    link_instruction = ""
    if show.available_seats is not None:
        local = show.starts.astimezone(INDIA_TIME)
        start = f"{local:%d-%m-%Y}, {local.strftime('%I:%M %p').lstrip('0')} IST"
        if show.click_url:
            link_instruction = (
                "\nTap to open the District movie page and select this cinema and time."
            )
    language = f"{show.language} " if show.language else ""
    return (
        f"Movie: {show.movie.title}\nVenue: {show.venue.name}\nFormat: {language}{show.format}\n"
        f"Showtime: {start}\nTicket price: {price}{seats}{link_instruction}"
    )


@dataclass(frozen=True)
class PollResult:
    outcome: str
    matches: tuple[str, ...] = ()
    seats: tuple[tuple[str, ...], ...] = ()


class Monitor:
    def __init__(
        self,
        settings: Settings,
        store: StateStore,
        browser: BrowserManager,
        adapters: Mapping[str, BookingSiteAdapter | DistrictAdapter],
        *,
        clock: Callable[[], datetime] | None = None,
        randomizer: random.Random | None = None,
        stopping: Callable[[], bool] = lambda: False,
    ):
        self.settings = settings
        self.store = store
        self.browser = browser
        self.adapters = adapters
        self.clock = clock or (lambda: datetime.now(UTC))
        self.random = randomizer or random.Random()
        self.stopping = stopping

    def poll(
        self, target: Target, *, diagnostic: bool = False, seats: bool = False
    ) -> PollResult:
        name = target.provider
        previous = self.store.provider(name)
        now = self.clock().timestamp()
        if (
            self.stopping()
            or self.store.paused()
            or previous.blocked
            or self.store.checkout_state()
        ):
            return PollResult("paused")
        if now < previous.due:
            return PollResult("deferred")
        settings = self.settings
        adapter = self.adapters[name]
        started = monotonic()
        try:
            page = None
            preferences = settings.preferences
            if isinstance(adapter, DistrictAdapter):
                listing, preferences = adapter.poll(
                    self.clock(), previous.attempts, preferences, rank_shows
                )
            else:
                page = self.browser.page(name)
                listing = adapter.listing(page, target.url)
            current = self.clock()
            candidates = rank_shows(listing.shows, preferences, current)
            messages = {show.id: describe(show, preferences) for show in candidates}
            sample: tuple[tuple[str, ...], ...] = ()
            if (
                seats
                and page is not None
                and not isinstance(adapter, DistrictAdapter)
                and candidates
                and candidates[0].navigation
                and adapter.readonly_seat_map
            ):
                hall = adapter.seat_map(page, candidates[0])
                sample = tuple(
                    tuple(s.label for s in b.seats)
                    for b in rank_blocks(hall, settings.preferences)[:5]
                )
            now = self.clock().timestamp()
            interval = self.random.uniform(
                max(adapter.minimum_interval, settings.poll_min),
                max(adapter.minimum_interval, settings.poll_max),
            )
            if diagnostic:
                self.store.defer(name, now + interval)
            else:
                alert_count = self.store.success(
                    name,
                    now,
                    now + interval,
                    [
                        Observation(
                            show.id,
                            show.starts.timestamp(),
                            show.availability == Availability.AVAILABLE,
                            messages.get(show.id),
                            show.click_url,
                        )
                        for show in listing.shows
                    ],
                    listing.complete,
                    settings.cooldown,
                    monotonic() - started,
                    settings.recovery_alerts,
                    settings.error_threshold,
                )
                LOG.info(
                    "provider=%s outcome=poll_ok matches=%s events=%s",
                    name,
                    len(candidates),
                    alert_count,
                )
                if (
                    settings.checkout
                    and page is not None
                    and not isinstance(adapter, DistrictAdapter)
                    and candidates
                    and candidates[0].navigation
                    and candidates[0].price is not None
                    and not self.stopping()
                ):
                    assist(
                        settings,
                        self.store,
                        name,
                        adapter,
                        page,
                        candidates[0],
                        self.clock,
                        self.stopping,
                    )
            return PollResult("ok", tuple(messages.values()), sample)
        except SiteError as exc:
            failed = self.clock().timestamp()
            if exc.kind == FailureKind.BROWSER:
                self.browser.reset()
                self.store.browser_restart()
            bound = min(
                settings.backoff_max,
                settings.backoff_initial * 2 ** min(previous.failures, 20),
            )
            due = max(
                failed + adapter.minimum_interval,
                failed + self.random.uniform(bound / 2, bound),
                retry_deadline(exc.retry_after, failed),
            )
            self.store.failure(
                name,
                failed,
                due,
                exc.kind,
                exc.kind in INTERVENTION,
                settings.error_threshold,
                notify=not diagnostic,
            )
            LOG.warning("provider=%s outcome=%s", name, exc.kind)
            return PollResult(exc.kind)
