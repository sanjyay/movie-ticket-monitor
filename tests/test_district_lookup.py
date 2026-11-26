import json
from unittest.mock import Mock, patch

import pytest
import requests

from district_lookup import DistrictClient, DistrictError, format_results, showtimes


def test_guest_lookup_remains_read_only():
    session = Mock(spec=requests.Session)
    operations = []

    def post(url, *, json=None, data=None, headers=None, **options):
        assert options["allow_redirects"] is False
        path = url.rsplit("/", 1)[-1]
        if path == "register":
            assert headers is None
            return response({"client_id": "guest-client"})
        if path == "token":
            assert data["client_id"] == "guest-client"
            return response({"access_token": "guest-test-token"})
        if path == "revoke":
            assert data["token"] == "guest-test-token"
            operations.append("revoke")
            return response({})
        assert headers["Authorization"] == "Bearer guest-test-token"
        method = json["method"]
        if method == "initialize":
            return response(
                {"id": json["id"], "result": {"protocolVersion": "2025-11-25"}},
                event_stream=True,
            )
        assert headers["MCP-Protocol-Version"] == "2025-11-25"
        if method == "notifications/initialized":
            return response({})
        assert method == "tools/call"
        name = json["params"]["name"]
        args = json["params"]["arguments"]
        operation = args.get("operation", name)
        operations.append(operation)
        result = {
            "search": {"results": []},
            "consumer.location_search": {
                "places": [
                    {"name": "Cafe Chennai", "type": "poi", "lat": 28, "lng": 77},
                    {"name": "Chennai", "type": "city", "lat": 13, "lng": 80},
                ]
            },
            "consumer.search": {
                "results": [{"type": "movie", "id": "9", "name": "Different Film"}]
            },
            "consumer.discovery": {
                "rails": [{"items": [{"type": "movie", "id": "7", "name": "A Film"}]}]
            },
            "consumer.movie_showtimes": {
                "movie": {"name": "A Film"},
                "date": "2026-11-26",
                "cinemas": [
                    {
                        "name": "Test Cinema",
                        "sessions": [
                            {"min_price": 100, "max_price": 125, "available_seats": 5},
                            {"sold_out": True},
                            {},
                        ],
                    }
                ],
            },
        }[operation]
        if operation == "consumer.movie_showtimes":
            assert args["arguments"] == {
                "lat": 13,
                "lng": 80,
                "movie_id": "7",
                "date": "2026-11-26",
            }
        return response(
            {"id": json["id"], "result": {"structuredContent": result}},
            event_stream=True,
        )

    session.post.side_effect = post
    client = DistrictClient(session)
    client.start()
    report = format_results(
        showtimes(client, "Chennai", "A Film", None, "2026-11-26"), "Chennai"
    )
    with pytest.raises(DistrictError, match="Only approved"):
        client.read("consumer.movie_set_seat")
    with pytest.raises(DistrictError, match="Only approved"):
        client.tool("pay", {})
    client.close()
    assert operations == [
        "search",
        "consumer.location_search",
        "consumer.search",
        "consumer.discovery",
        "consumer.movie_showtimes",
        "revoke",
    ]
    assert "INR 100–125 | 5 seats left" in report
    assert "Sold out" in report
    assert "Availability unknown" in report
    assert "guest-test-token" not in report


def response(payload, *, event_stream=False):
    message = json.dumps(payload).encode()
    reply = Mock()
    reply.status_code = 200
    reply.headers = {"Content-Type": "application/json"}
    if event_stream:
        message = b"event: message\ndata: " + message + b"\n\n"
        reply.headers["Content-Type"] = "text/event-stream"
    reply.iter_content.return_value = [message]
    context = Mock()
    context.__enter__ = Mock(return_value=reply)
    context.__exit__ = Mock(return_value=False)
    return context


def test_rate_limit_stops_without_retry():
    session = Mock(spec=requests.Session)
    reply = response({})
    reply.__enter__.return_value.status_code = 429
    session.post.return_value = reply
    with pytest.raises(DistrictError, match="rate-limited"):
        DistrictClient(session).start()
    assert session.post.call_count == 1


def test_local_date_time_and_midnight():
    from district_lookup import parse_date

    assert parse_date("16-12-2026") == parse_date("2026-12-16")
    report = format_results(
        {
            "movie": {"name": "Dune"},
            "date": "2026-12-16",
            "cinemas": [
                {
                    "name": "INOX",
                    "sessions": [
                        {"start_time": "2026-12-16T19:25:00+05:30"},
                        {"start_time": "2026-12-16T19:00:00Z"},
                    ],
                }
            ],
        },
        "Chennai",
    )
    assert "Dune | Chennai | 16-12-2026" in report
    assert "7:25 PM IST" in report
    assert "17-12-2026, 12:30 AM IST" in report


def test_combines_format_time_and_seat_filters():
    from datetime import time

    shows = [
        ("18:55", "IMAX 2D", 10),
        ("19:00", "IMAX 2D", 2),
        ("19:10", "2D", 10),
        ("19:20", "IMAX 2D", 1),
        ("19:30", "IMAX 2D", None),
    ]
    result = {
        "movie": {"name": "Dune"},
        "date": "2026-12-16",
        "cinemas": [
            {
                "name": "Test Cinema",
                "sessions": [
                    {
                        "start_time": f"2026-12-16T{clock}:00+05:30",
                        "format": kind,
                        "available_seats": count,
                    }
                    for clock, kind, count in shows
                ],
            }
        ],
    }
    report = format_results(
        result, "Chennai", screen_format="imax", after=time(19), min_seats=2
    )
    assert "7:00 PM IST" in report
    assert report.count("PM IST") == 1
    assert "No showtimes match" in format_results(result, "Chennai", min_seats=11)


def test_rejects_district_date_substitution():
    client = Mock(spec=DistrictClient)
    client.read.side_effect = [
        {"places": [{"name": "Chennai", "type": "city", "lat": 13, "lng": 80}]},
        {"date": "2026-12-16"},
    ]
    with pytest.raises(DistrictError, match="No showtimes confirmed for 16-11-2026"):
        showtimes(client, "Chennai", None, "7", "2026-11-16")


@pytest.mark.parametrize("value", ["32:00", "19", "19:60", "19:00Z"])
def test_rejects_invalid_filter_time(value):
    from argparse import ArgumentTypeError

    from district_lookup import parse_after

    with pytest.raises(ArgumentTypeError, match="00:00 to 23:59"):
        parse_after(value)


def test_identifies_explicit_closed_booking_from_connector_error():
    from district_lookup import SEAT_MAP_OPERATION

    client = DistrictClient(Mock(spec=requests.Session))
    with (
        patch.object(
            client,
            "rpc",
            return_value=(
                {
                    "isError": True,
                    "content": [
                        {
                            "type": "text",
                            "text": 'operation "consumer.movie_select_seat" failed with HTTP 412: '
                            "The booking window for this show has closed (SHOW_CLOSED_ERR)",
                        }
                    ],
                },
                {},
            ),
        ),
        pytest.raises(DistrictError) as failure,
    ):
        client.read(SEAT_MAP_OPERATION, cinema_id="1020778", session_id="93251")
    assert failure.value.booking_closed
    assert failure.value.status == 412
