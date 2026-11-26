"""Guest showtime adapter enabled only with provider-approved scheduling settings."""

import re
from datetime import datetime
from decimal import Decimal, InvalidOperation

import requests

from config import DistrictAccess
from district_lookup import (
    DistrictClient,
    DistrictError,
    local_start,
    location,
    obj,
    rows,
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


def district_listing(response: dict[str, object], access: DistrictAccess) -> Listing:
    if response.get("date") != access.day.isoformat():
        raise SiteError(FailureKind.MARKUP)
    try:
        movie = obj(response.get("movie"))
        if movie.get("id") != access.movie_id:
            raise ValueError("unexpected movie")
        title = label(movie.get("name"))
        shows = []
        identifiers = set()
        for cinema in rows(response.get("cinemas")):
            venue = label(cinema.get("name"))
            for entry in rows(cinema.get("sessions")):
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
                if starts.date() != access.day:
                    continue
                count = entry.get("available_seats")
                if entry.get("sold_out") is True:
                    count = 0
                if type(count) is not int or count < 0:
                    continue  # Unverified availability must not reset deduplication.
                shows.append(
                    ShowTime(
                        id=show_id,
                        movie=Movie(title),
                        venue=Venue(venue),
                        format=label(entry.get("format")),
                        starts=starts,
                        availability=Availability.AVAILABLE
                        if count
                        else Availability.SOLD_OUT,
                        price=upper_price(entry.get("max_price")),
                        available_seats=count,
                        click_url=access.movie_link,
                    )
                )
        # One response does not establish that all languages or venues were listed.
        return Listing(tuple(shows), complete=False)
    except (DistrictError, ValueError) as exc:
        raise SiteError(FailureKind.MARKUP) from exc


class DistrictAdapter:
    def __init__(self, access: DistrictAccess):
        self.access = access
        self.minimum_interval = access.interval
        self.geo: dict[str, object] | None = None

    def listing(self, now: datetime) -> Listing:
        # This target is for one date. Never ask District again after it passes.
        if now.astimezone(self.access.timezone).date() > self.access.day:
            return Listing((), complete=False)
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
                response = client.read(
                    "consumer.movie_showtimes",
                    movie_id=self.access.movie_id,
                    date=self.access.day.isoformat(),
                    **self.geo,
                )
                return district_listing(response, self.access)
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
