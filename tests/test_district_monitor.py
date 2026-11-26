from dataclasses import replace
from datetime import UTC, date, datetime, time, timedelta
from unittest.mock import Mock

import pytest
import requests
from conftest import Response

from adapters.district import DistrictAdapter
from adapters.target_site import create_adapter
from config import DISTRICT_CONNECTOR, DistrictAccess, Target, load_settings
from district_lookup import SEAT_MAP_OPERATION, DistrictError
from exceptions import ConfigError
from monitor import Monitor
from notifier import dispatch
from state_store import StateStore

PAGE = "https://www.district.in/movies/example-feature-movie-tickets-in-chennai-MV921"
DAY = date(2099, 11, 26)
START = "2099-11-26T19:45:00+05:30"


def district_response(count=2, *, day=DAY, sold_out=False):
    return {
        "date": day.isoformat(),
        "movie": {"id": "921", "name": "Example Feature"},
        "cinemas": [
            {
                "id": "456",
                "name": "Example Cinema",
                "sessions": [
                    {
                        "id": "1_2_3",
                        "start_time": START,
                        "format": "IMAX 2D",
                        "available_seats": count,
                        "sold_out": sold_out,
                        "max_price": 250.5,
                    },
                    {
                        "id": "1_2_4",
                        "start_time": "2099-11-26T18:45:00+05:30",
                        "format": "IMAX 2D",
                        "available_seats": 12,
                    },
                ],
            }
        ],
    }


def fake_district(monkeypatch):
    client = Mock()

    def seat_map(cinema_id, session_id):
        listing = client.listing.return_value
        for cinema in listing["cinemas"]:
            if cinema["id"] != cinema_id:
                continue
            show = next(row for row in cinema["sessions"] if row["id"] == session_id)
            return {
                "show": {
                    "movie": listing["movie"]["name"],
                    "cinema": cinema["name"],
                    "show_date_time": show["start_time"],
                    "format": show["format"],
                    "language": show.get("language"),
                },
                "available_seats": show["available_seats"],
                "max_tickets": 10,
            }
        raise AssertionError("Unexpected cinema ID")

    client.seat_map.side_effect = seat_map

    def read(operation, **arguments):
        if operation == SEAT_MAP_OPERATION:
            return client.seat_map(**arguments)
        assert operation == "consumer.movie_showtimes"
        return client.listing(**arguments)

    client.read.side_effect = read
    monkeypatch.setattr("adapters.district.DistrictClient", lambda _: client)
    monkeypatch.setattr("adapters.district.location", lambda *_: {"lat": 13, "lng": 80})
    return client


def test_scheduled_district_needs_a_provider_client_and_cadence(settings, monkeypatch):
    monkeypatch.setenv("TARGET_URL", DISTRICT_CONNECTOR)
    monkeypatch.setenv("TARGET_ADAPTER", "district")
    monkeypatch.setenv("NTFY_TOPIC_URL", "https://ntfy.invalid/test")
    monkeypatch.setenv("NTFY_ACCESS_TOKEN", "fixture-token")
    with pytest.raises(ConfigError, match="DISTRICT_APPROVED_CLIENT_ID"):
        load_settings()
    monkeypatch.setenv("DISTRICT_APPROVED_CLIENT_ID", "fixture-client")
    with pytest.raises(ConfigError, match="DISTRICT_APPROVED_MIN_INTERVAL_SECONDS"):
        load_settings()
    monkeypatch.setenv("DISTRICT_APPROVED_MIN_INTERVAL_SECONDS", "180")
    monkeypatch.setenv("DISTRICT_MOVIE_ID", "921")
    monkeypatch.setenv("SHOW_DATE_FILTERS", DAY.isoformat())
    monkeypatch.setenv("DISTRICT_MOVIE_PAGE_URL", PAGE)
    adapter = create_adapter(load_settings().targets[0])
    assert isinstance(adapter, DistrictAdapter)
    assert adapter.minimum_interval == 180
    assert adapter.access.movie_link == f"{PAGE}?fromdate={DAY}"


def test_district_alert_restart_recovery_and_date_safety(settings, monkeypatch):
    click = f"{PAGE}?fromdate={DAY}"
    access = DistrictAccess(
        "fixture-client", 120, "921", DAY, "Chennai", movie_link=click
    )
    target = Target("district", DISTRICT_CONNECTOR, access)
    config = replace(
        settings,
        targets=(target,),
        preferences=replace(settings.preferences, start=time(19)),
        cooldown=0,
    )
    deliveries = []

    def push(session, url, **kwargs):
        assert url == config.topic
        assert kwargs["headers"]["Click"] == click
        deliveries.append(kwargs["data"])
        return Response(200)

    monkeypatch.setattr(requests.Session, "post", push)
    browser = Mock()
    client = fake_district(monkeypatch)
    client.listing.return_value = district_response(1)
    now = datetime(2099, 11, 26, 10, tzinfo=UTC)
    store = StateStore.open(config.database)

    def poll():
        monitor = Monitor(
            config,
            store,
            browser,
            {"district": DistrictAdapter(access)},
            clock=lambda: now,
        )
        return monitor.poll(target)

    assert not poll().matches
    assert store.next_event(now.timestamp()) is None
    now += timedelta(seconds=120)
    client.listing.return_value = district_response()
    assert len(poll().matches) == 1
    event = store.next_event(now.timestamp())
    assert (
        event is not None and "Reported seats left: 2 (may be apart)" in event.message
    )
    store = StateStore.open(config.database)
    assert dispatch(store, config, now.timestamp())
    now += timedelta(seconds=120)
    assert len(poll().matches) == 1
    assert store.next_event(now.timestamp()) is None

    now += timedelta(seconds=120)
    client.listing.side_effect = DistrictError(
        "rate limited", status=429, retry_after="180"
    )
    assert poll().outcome == "rate_limited"
    client.close.assert_called_with(revoke=False)
    now += timedelta(seconds=120)
    assert poll().outcome == "deferred"
    now += timedelta(seconds=60)
    client.listing.side_effect = None
    client.listing.return_value = district_response(day=DAY + timedelta(days=1))
    assert poll().outcome == "unknown_markup"
    assert store.next_event(now.timestamp()) is None

    now += timedelta(seconds=120)
    client.listing.return_value = district_response(8, sold_out=True)
    assert not poll().matches
    assert store.next_event(now.timestamp()) is None
    now += timedelta(seconds=120)
    client.listing.return_value = district_response(3)
    assert len(poll().matches) == 1
    assert dispatch(store, config, now.timestamp())
    assert len(deliveries) == 2
    assert b"Reported seats left: 2" in deliveries[0]
    assert b"26-11-2099, 7:45 PM IST" in deliveries[0]
    assert b"Reported seats left: 3" in deliveries[1]

    client.start.assert_called_with("fixture-client")
    client.listing.assert_called_with(
        movie_id="921", date=DAY.isoformat(), lat=13, lng=80
    )
    browser.page.assert_not_called()


def test_two_watches_alternate_after_restart_and_filter_language(settings, monkeypatch):
    from config import DistrictWatch

    second_day = DAY + timedelta(days=1)
    second = DistrictWatch(
        "176735",
        second_day,
        "English",
        "EnglishId",
        "https://www.district.in/movies/avengers-MV176735",
    )
    access = DistrictAccess("fixture-client", 120, "921", DAY, "Chennai", extra=second)
    target = Target("district", DISTRICT_CONNECTOR, access)
    settings = replace(settings, targets=(target,))
    now = datetime(2099, 11, 26, 10, tzinfo=UTC)
    store = StateStore.open(settings.database)
    client = fake_district(monkeypatch)
    client.listing.return_value = district_response()

    def poll():
        return Monitor(
            settings,
            store,
            Mock(),
            {"district": DistrictAdapter(access)},
            clock=lambda: now,
        ).poll(target)

    assert poll().outcome == "ok"
    assert poll().outcome == "deferred"
    assert client.listing.call_count == 1
    store = StateStore.open(settings.database)
    now += timedelta(seconds=120)
    avengers = district_response(day=second_day)
    avengers["movie"] = {"id": second.movie_id, "name": "Avengers: Doomsday"}
    avengers["cinemas"][0]["sessions"] = [
        {
            "id": f"show{index}",
            "format": "3D",
            "start_time": "2099-11-27T10:00:00+05:30",
            "language": language,
            "available_seats": 2,
        }
        for index, language in enumerate(("English", "Tamil"))
    ]
    client.listing.return_value = avengers
    result = poll()
    assert len(result.matches) == 1
    assert "English 3D" in result.matches[0]
    assert "10:00 AM IST" in result.matches[0]
    client.listing.assert_called_with(
        movie_id=second.movie_id,
        date=second_day.isoformat(),
        lat=13,
        lng=80,
        language_id=second.language_id,
    )


def test_seat_count_does_not_override_closed_or_unconfirmed_booking(
    settings, monkeypatch
):
    access = DistrictAccess("fixture-client", 120, "921", DAY, "Chennai")
    target = Target("district", DISTRICT_CONNECTOR, access)
    settings = replace(
        settings,
        targets=(target,),
        preferences=replace(settings.preferences, start=time(19)),
    )
    client = fake_district(monkeypatch)
    seat_map = client.seat_map.side_effect
    client.listing.return_value = district_response(462)
    client.seat_map.side_effect = DistrictError(
        "closed", status=412, booking_closed=True
    )
    now = datetime(2099, 11, 26, 10, tzinfo=UTC)
    store = StateStore.open(settings.database)
    monitor = Monitor(
        settings,
        store,
        Mock(),
        {"district": DistrictAdapter(access)},
        clock=lambda: now,
    )

    assert not monitor.poll(target).matches
    assert store.next_event(now.timestamp()) is None
    client.seat_map.side_effect = lambda **args: {
        "available_seats": 462,
        "max_tickets": 10,
    }
    now += timedelta(seconds=120)
    assert not monitor.poll(target).matches
    assert store.next_event(now.timestamp()) is None

    client.seat_map.side_effect = lambda **args: (
        seat_map(**args) | {"available_seats": 5}
    )
    now += timedelta(seconds=120)
    result = monitor.poll(target)
    assert len(result.matches) == 1
    assert "Reported seats left: 5" in result.matches[0]
    assert store.next_event(now.timestamp()) is not None


def test_seat_checks_rotate_and_are_bounded(settings, monkeypatch):
    access = DistrictAccess("fixture-client", 120, "921", DAY, "Chennai")
    target = Target("district", DISTRICT_CONNECTOR, access)
    settings = replace(settings, targets=(target,))
    client = fake_district(monkeypatch)
    payload = district_response()
    sample = payload["cinemas"][0]["sessions"][0]
    payload["cinemas"][0]["sessions"] = [
        sample | {"id": f"show{index}"} for index in range(6)
    ]
    client.listing.return_value = payload
    now = datetime(2099, 11, 26, 10, tzinfo=UTC)
    store = StateStore.open(settings.database)
    monitor = Monitor(
        settings,
        store,
        Mock(),
        {"district": DistrictAdapter(access)},
        clock=lambda: now,
    )
    assert len(monitor.poll(target).matches) == 4
    assert client.seat_map.call_count == 4
    now += timedelta(seconds=120)
    assert len(monitor.poll(target).matches) == 4
    probes = [call.kwargs["session_id"] for call in client.seat_map.call_args_list]
    assert len(probes) == 8
    assert len(set(probes)) == 6
