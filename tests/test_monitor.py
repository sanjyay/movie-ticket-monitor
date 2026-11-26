from dataclasses import replace
from datetime import UTC, date, datetime, time
from decimal import Decimal

from models import Availability, Movie, Price, ShowTime, Venue
from monitor import rank_shows


def test_matching_with_midnight_priority_and_unverified_price(settings):
    prefs = replace(
        settings.preferences,
        movies=("second", "FIRST"),
        dates=(date(2026, 12, 3), date(2026, 12, 2)),
        start=time(21),
        end=time(2),
        maximum=Price(Decimal(200), "INR"),
    )
    now = datetime(2026, 12, 1, tzinfo=UTC)
    morning = datetime.fromisoformat("2026-12-03T01:00:00+05:30")
    night = datetime.fromisoformat("2026-12-02T22:00:00+05:30")
    base = ShowTime(
        "base",
        Movie("Ｆｉｒｓｔ"),
        Venue("Hall"),
        "  IMAX   3D  ",
        morning,
        Availability.AVAILABLE,
        Price(Decimal(150), "INR"),
    )
    choices = (
        replace(base, id="prior-day", starts=night),
        replace(base, id="unverified", price=None),
        replace(base, id="too-expensive", price=Price(Decimal(201), "INR")),
        replace(base, id="wrong-currency", price=Price(Decimal(150), "USD")),
        replace(base, id="sold-out", availability=Availability.SOLD_OUT),
        replace(base, id="preferred-movie", movie=Movie("second"), starts=night),
        replace(base, id="too-late", starts=morning.replace(hour=3)),
        base,
    )
    assert [show.id for show in rank_shows(choices, prefs, now)] == [
        "preferred-movie",
        "base",
        "prior-day",
    ]
