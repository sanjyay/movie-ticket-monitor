"""Guest showtime adapter enabled only with provider-approved scheduling settings."""

import re
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime, time
from decimal import Decimal, InvalidOperation

import requests

from config import DistrictAccess, DistrictWatch, Preferences
from district_lookup import (
    SEAT_MAP_OPERATION,
    DistrictClient,
    DistrictError,
    local_start,
    location,
    obj,
    rows,
    title_key,
)
from exceptions import FailureKind, SiteError
from models import Availability, Listing, Movie, Price, ShowTime, Venue


def label(value: object) -> str:
    if (
        not isinstance(value, str)
        or not value.strip()
        or len(value) > 240
        or not value.isprintable()
    ):
        raise ValueError("invalid listing text")
    return value.strip()


def upper_price(value: object) -> Price | None:
    if type(value) not in {int, float}:
        return None
    try:
        return Price(Decimal(str(value)), "INR")
    except (ValueError, InvalidOperation):
        return None


MAX_SEAT_CHECKS = 4


@dataclass(frozen=True)
class DistrictScreening:
    show: ShowTime
    cinema_id: str | None
    session_id: str


def district_listing(
    response: dict[str, object],
    access: DistrictAccess,
    watch: DistrictWatch | None = None,
) -> list[DistrictScreening]:
    day = watch.day if watch else access.day
    movie_id = watch.movie_id if watch else access.movie_id
    if response.get("date") != day.isoformat():
        raise SiteError(FailureKind.MARKUP)
    try:
        movie = obj(response.get("movie"))
        if movie.get("id") != movie_id:
            raise ValueError("unexpected movie")
        title = label(movie.get("name"))
        shows = []
        identifiers = set()
        for cinema in rows(response.get("cinemas")):
            venue = label(cinema.get("name"))
            raw_cinema_id = cinema.get("id")
            cinema_id = (
                raw_cinema_id
                if isinstance(raw_cinema_id, str)
                and re.fullmatch(r"[0-9]{1,20}", raw_cinema_id)
                else None
            )
            for entry in rows(cinema.get("sessions")):
                if watch:
                    language = entry.get("language")
                    if (
                        not isinstance(language, str)
                        or language.strip().casefold() != watch.language.casefold()
                    ):
                        continue
                starts = local_start(entry.get("start_time"))
                show_id = entry.get("id")
                if not isinstance(show_id, str) or not re.fullmatch(
                    r"[0-9A-Za-z_-]{1,100}", show_id
                ):
                    raise ValueError("invalid show id")
                if show_id in identifiers or starts is None:
                    raise ValueError("duplicate show or invalid start")
                identifiers.add(show_id)
                # A listing can contain shows after midnight. Dates refer to their
                # actual calendar day in India, not to the provider's programme day.
                if starts.date() != day:
                    continue
                count = entry.get("available_seats")
                if entry.get("sold_out") is True:
                    count = 0
                if type(count) is not int or count < 0:
                    continue  # Unverified availability must not reset deduplication.
                shows.append(
                    DistrictScreening(
                        ShowTime(
                            id=f"{movie_id}:{show_id}" if watch else show_id,
                            movie=Movie(title),
                            venue=Venue(venue),
                            format=label(entry.get("format")),
                            starts=starts,
                            availability=Availability.AVAILABLE
                            if count
                            else Availability.SOLD_OUT,
                            price=upper_price(entry.get("max_price")),
                            available_seats=count,
                            click_url=watch.movie_link if watch else access.movie_link,
                            language=watch.language if watch else None,
                        ),
                        cinema_id,
                        show_id,
                    )
                )
        return shows
    except (DistrictError, ValueError) as exc:
        raise SiteError(FailureKind.MARKUP) from exc


def check_seat_map(
    client: DistrictClient, candidate: DistrictScreening, group_size: int
) -> ShowTime | None:
    if candidate.cinema_id is None:
        return None
    show = candidate.show
    try:
        result = client.read(
            SEAT_MAP_OPERATION,
            cinema_id=candidate.cinema_id,
            session_id=candidate.session_id,
        )
    except DistrictError as exc:
        if exc.booking_closed:
            return replace(
                show, availability=Availability.NOT_BOOKABLE, available_seats=0
            )
        raise

    metadata = result.get("show")
    if not isinstance(metadata, dict) or (
        local_start(metadata.get("show_date_time")) != show.starts
        or title_key(metadata.get("movie")) != title_key(show.movie.title)
        or title_key(metadata.get("cinema")) != title_key(show.venue.name)
        or title_key(metadata.get("format")) != title_key(show.format)
        or (
            show.language
            and title_key(metadata.get("language")) != title_key(show.language)
        )
    ):
        return None
    count, maximum = result.get("available_seats"), result.get("max_tickets")
    if (
        type(count) is not int
        or not 0 <= count <= 100_000
        or type(maximum) is not int
        or maximum < 1
    ):
        return None
    return replace(
        show,
        availability=Availability.AVAILABLE
        if count and maximum >= group_size
        else Availability.NOT_BOOKABLE,
        available_seats=count,
    )


class DistrictAdapter:
    def __init__(self, access: DistrictAccess):
        self.access = access
        self.minimum_interval = access.interval
        self.geo: dict[str, object] | None = None

    def poll(
        self,
        now: datetime,
        attempts: int,
        preferences: Preferences,
        rank: Callable[[tuple[ShowTime, ...], Preferences, datetime], list[ShowTime]],
    ) -> tuple[Listing, Preferences]:
        today = now.astimezone(self.access.timezone).date()
        watches: list[DistrictWatch | None] = [None] if today <= self.access.day else []
        if self.access.extra and today <= self.access.extra.day:
            watches.append(self.access.extra)
        if not watches:
            return Listing((), complete=False), preferences
        watch = watches[attempts % len(watches)]
        if watch:
            preferences = replace(
                preferences,
                movies=(),
                venues=(),
                formats=(),
                dates=(watch.day,),
                timezone=self.access.timezone,
                start=time.min,
                end=time.max,
            )
        scope_attempt = attempts // len(watches)
        return self.listing(watch, now, scope_attempt, preferences, rank), preferences

    def listing(
        self,
        watch: DistrictWatch | None,
        now: datetime,
        scope_attempt: int,
        preferences: Preferences,
        rank: Callable[[tuple[ShowTime, ...], Preferences, datetime], list[ShowTime]],
    ) -> Listing:
        with requests.Session() as session:
            session.trust_env = False
            client = DistrictClient(session)
            revoke = True
            try:
                client.start(self.access.client_id)
                client.tool(
                    "search",
                    {
                        "query": "Find movie showtimes, prices and remaining seats for a specific film.",
                        "limit": 5,
                    },
                )
                if self.geo is None:
                    self.geo = location(client, self.access.city)
                filters: dict[str, object] = {}
                if watch:
                    filters["language_id"] = watch.language_id
                response = client.read(
                    "consumer.movie_showtimes",
                    movie_id=watch.movie_id if watch else self.access.movie_id,
                    date=(watch.day if watch else self.access.day).isoformat(),
                    **self.geo,
                    **filters,
                )
                screenings = district_listing(response, self.access, watch)
                ranked = rank(tuple(item.show for item in screenings), preferences, now)
                candidates = {show.id for show in ranked}
                verified = [
                    item.show for item in screenings if item.show.id not in candidates
                ]
                if ranked:
                    lookups = {item.show.id: item for item in screenings}
                    offset = (scope_attempt * MAX_SEAT_CHECKS) % len(ranked)
                    batch = (ranked[offset:] + ranked[:offset])[:MAX_SEAT_CHECKS]
                    for show in batch:
                        checked = check_seat_map(
                            client, lookups[show.id], preferences.count
                        )
                        if checked is not None:
                            verified.append(checked)
                # Unchecked and unreturned shows are unknown, not closed.
                return Listing(tuple(verified), complete=False)
            except DistrictError as exc:
                revoke = exc.status not in {401, 403, 429}
                kind = {
                    401: FailureKind.AUTH,
                    403: FailureKind.ACCESS,
                    429: FailureKind.RATE_LIMIT,
                }.get(
                    exc.status or 0,
                    FailureKind.NETWORK
                    if exc.status is None or exc.status >= 500
                    else FailureKind.MARKUP,
                )
                raise SiteError(kind, exc.retry_after) from exc
            finally:
                client.close(revoke=revoke)
