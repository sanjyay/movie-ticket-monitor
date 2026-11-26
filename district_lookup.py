"""Run one guest showtime lookup through District's documented connector."""

import argparse
import json
import math
import re
import sys
from datetime import date, datetime, time
from typing import cast
from zoneinfo import ZoneInfo

import requests

BASE = "https://mcp-server.district.in/v2"
RESOURCE = f"{BASE}/mcp"
GUEST = "urn:district:params:oauth:grant-type:guest"
PROTOCOL = "2025-11-25"
SEAT_MAP_OPERATION = "consumer.movie_select_seat"
READS = {
    "consumer.location_search",
    "consumer.search",
    "consumer.discovery",
    "consumer.movie_showtimes",
    SEAT_MAP_OPERATION,
}
MAX_RESPONSE = 2 * 1024 * 1024


class DistrictError(Exception):
    """A lookup failed or the connector returned an unexpected response."""

    def __init__(
        self,
        message: str,
        *,
        status: int | None = None,
        retry_after: str | None = None,
        booking_closed: bool = False,
    ):
        super().__init__(message)
        self.status = status
        self.retry_after = retry_after
        self.booking_closed = booking_closed


def obj(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        raise DistrictError("District returned an unexpected response.")
    return cast(dict[str, object], value)


def rows(value: object) -> list[dict[str, object]]:
    if not isinstance(value, list):
        raise DistrictError("District returned an unexpected list.")
    return [obj(value) for value in value]


def decode(body: bytes) -> dict[str, object]:
    try:
        return obj(json.loads(body))
    except (ValueError, RecursionError) as exc:
        raise DistrictError("District returned invalid JSON.") from exc


def display(value: object) -> str:
    if not isinstance(value, str):
        return "Unknown"
    return "".join(c for c in value if c.isprintable()).strip()[:180] or "Unknown"


def title_key(value: object) -> str:
    return "".join(c for c in display(value).casefold() if c.isalnum())


class DistrictClient:
    def __init__(self, session: requests.Session):
        self.session = session
        self.client_id = ""
        self.token = ""
        self.headers = {"Accept": "application/json, text/event-stream"}
        self.next_id = 0

    def post(
        self,
        path: str,
        *,
        payload: dict[str, object] | None = None,
        fields: dict[str, str] | None = None,
    ) -> tuple[bytes, dict[str, str]]:
        try:
            with self.session.post(
                BASE + path,
                json=payload,
                data=fields,
                headers=self.headers if path == "/mcp" else None,
                timeout=(5, 15),
                allow_redirects=False,
                stream=True,
            ) as response:
                if not 200 <= response.status_code < 300:
                    if response.status_code == 429:
                        raise DistrictError(
                            "District rate-limited the lookup. Try again later.",
                            status=response.status_code,
                            retry_after=response.headers.get("Retry-After"),
                        )
                    if response.status_code in {401, 403}:
                        raise DistrictError(
                            "District rejected guest access.",
                            status=response.status_code,
                        )
                    raise DistrictError(
                        f"District returned HTTP {response.status_code}.",
                        status=response.status_code,
                    )
                data = bytearray()
                for chunk in response.iter_content(chunk_size=8192):
                    data.extend(chunk)
                    if len(data) > MAX_RESPONSE:
                        raise DistrictError(
                            "District response exceeded the lookup size limit."
                        )
                return bytes(data), {
                    key.lower(): value for key, value in response.headers.items()
                }
        except requests.RequestException as exc:
            raise DistrictError("Could not connect to District.") from exc

    def rpc(
        self, method: str, params: dict[str, object] | None = None
    ) -> tuple[dict[str, object], dict[str, str]]:
        request: dict[str, object] = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            request["params"] = params
        is_notification = method == "notifications/initialized"
        self.next_id += 1
        if not is_notification:
            request["id"] = self.next_id
        body, headers = self.post("/mcp", payload=request)
        if is_notification:
            return {}, headers
        if headers.get("content-type", "").startswith("text/event-stream"):
            messages = [
                decode(
                    b"\n".join(
                        line[5:].lstrip(b" ")
                        for line in event.splitlines()
                        if line.startswith(b"data:")
                    )
                )
                for event in body.replace(b"\r\n", b"\n").split(b"\n\n")
                if any(line.startswith(b"data:") for line in event.splitlines())
            ]
        else:
            messages = [decode(body)]
        reply = next(
            (value for value in messages if value.get("id") == self.next_id), None
        )
        if reply is None or "error" in reply:
            raise DistrictError(
                "District declined or did not answer the lookup request."
            )
        return obj(reply.get("result")), headers

    def start(self, client_id: str | None = None) -> None:
        if client_id is None:
            body, _ = self.post(
                "/register",
                payload={
                    "client_name": "Movie Ticket Monitor",
                    "redirect_uris": ["http://127.0.0.1:8766/callback"],
                    "token_endpoint_auth_method": "none",
                    "grant_types": [GUEST],
                    "response_types": ["code"],
                },
            )
            registered_id = decode(body).get("client_id")
            if not isinstance(registered_id, str) or not registered_id:
                raise DistrictError("District did not register the guest client.")
            client_id = registered_id
        self.client_id = client_id
        body, _ = self.post(
            "/token",
            fields={
                "grant_type": GUEST,
                "client_id": self.client_id,
                "resource": RESOURCE,
                "scope": "district",
            },
        )
        token = decode(body).get("access_token")
        if not isinstance(token, str) or not re.fullmatch(r"[!-~]{1,8192}", token):
            raise DistrictError("District did not issue a usable guest token.")
        self.token = token
        self.headers["Authorization"] = f"Bearer {token}"
        result, headers = self.rpc(
            "initialize",
            {
                "protocolVersion": PROTOCOL,
                "capabilities": {},
                "clientInfo": {"name": "movie-ticket-monitor", "version": "0.1"},
            },
        )
        if result.get("protocolVersion") != PROTOCOL:
            raise DistrictError("District selected an unsupported protocol version.")
        self.headers["MCP-Protocol-Version"] = PROTOCOL
        if session_id := headers.get("mcp-session-id"):
            if not re.fullmatch(r"[!-~]{1,1024}", session_id):
                raise DistrictError("District returned an invalid session identifier.")
            self.headers["Mcp-Session-Id"] = session_id
        self.rpc("notifications/initialized")

    def close(self, *, revoke: bool = True) -> None:
        if self.token and revoke:
            try:
                self.post(
                    "/revoke", fields={"token": self.token, "client_id": self.client_id}
                )
            except DistrictError:
                print(
                    "District guest token revocation could not be confirmed.",
                    file=sys.stderr,
                )
        self.token = ""
        self.headers.pop("Authorization", None)

    def tool(self, name: str, arguments: dict[str, object]) -> dict[str, object]:
        if name not in {"search", "execute"} or (
            name == "execute" and arguments.get("operation") not in READS
        ):
            raise DistrictError("Only approved District read operations may be called.")
        response, headers = self.rpc(
            "tools/call", {"name": name, "arguments": arguments}
        )
        if response.get("isError"):
            # The connector wraps some upstream HTTP statuses in a tool error.
            # Never log its raw content, which can contain reservation metadata.
            for part in rows(response.get("content")):
                raw = part.get("text")
                if not isinstance(raw, str):
                    continue
                if match := re.match(
                    r'^operation "[a-z0-9_.]+" failed with HTTP ([0-9]{3}):', raw
                ):
                    status = int(match[1])
                    closed = (
                        arguments.get("operation") == SEAT_MAP_OPERATION
                        and status == 412
                        and raw.rstrip().endswith("(SHOW_CLOSED_ERR)")
                    )
                    raise DistrictError(
                        "District says the booking window is closed."
                        if closed
                        else "District could not complete the guest lookup.",
                        status=status,
                        retry_after=headers.get("retry-after"),
                        booking_closed=closed,
                    )
            raise DistrictError("District could not complete the guest lookup.")
        if isinstance(response.get("structuredContent"), dict):
            return obj(response["structuredContent"])
        for part in rows(response.get("content")):
            if part.get("type") == "text" and isinstance(text := part.get("text"), str):
                return decode(text.encode("utf-8"))
        raise DistrictError("District returned no readable results.")

    def read(self, operation: str, **arguments: object) -> dict[str, object]:
        return self.tool("execute", {"operation": operation, "arguments": arguments})


def location(client: DistrictClient, city: str) -> dict[str, object]:
    places = rows(
        client.read("consumer.location_search", searched_text=city).get("places")
    )
    for place in places:
        if place.get("type") != "city" or title_key(place.get("name")) != title_key(
            city
        ):
            continue
        lat, lng = place.get("lat"), place.get("lng")
        if (
            type(lat) in (int, float)
            and type(lng) in (int, float)
            and -90 <= cast(float, lat) <= 90
            and -180 <= cast(float, lng) <= 180
            and lat != 0
            and lng != 0
        ):
            return {"lat": lat, "lng": lng}
    raise DistrictError("District could not find that city. Use its full city name.")


def movie_id(client: DistrictClient, title: str, geo: dict[str, object]) -> str:
    matches = rows(
        client.read("consumer.search", keyword=title, tab_id="movies", **geo).get(
            "results"
        )
    )
    direct = exact_movie_ids(matches, title)
    if not direct:
        feed = client.read("consumer.discovery", layout_type="movies_home_v2", **geo)
        direct = exact_movie_ids(
            [
                item
                for rail in rows(feed.get("rails"))
                for item in rows(rail.get("items"))
            ],
            title,
        )
    if not direct:
        raise DistrictError(
            "District did not find that title in its current listings. Check the title or use --movie-id."
        )
    if len(direct) != 1:
        raise DistrictError(
            "No unique exact movie match. Check the spelling or use --movie-id."
        )
    return direct.pop()


def exact_movie_ids(items: list[dict[str, object]], title: str) -> set[str]:
    return {
        identifier
        for item in items
        if item.get("type") == "movie"
        and title_key(item.get("name")) == title_key(title)
        and isinstance(identifier := item.get("id"), str)
        and re.fullmatch(r"[0-9]+", identifier)
    }


def showtimes(
    client: DistrictClient,
    city: str,
    title: str | None,
    identifier: str | None,
    day: str | None,
) -> dict[str, object]:
    client.tool(
        "search",
        {
            "query": f"Find movie showtimes, prices and remaining seats for a specific film in {city}.",
            "limit": 5,
        },
    )
    geo = location(client, city)
    if identifier is None:
        assert title is not None
        identifier = movie_id(client, title, geo)
    arguments = geo | {"movie_id": identifier}
    if day:
        arguments["date"] = day
    result = client.read("consumer.movie_showtimes", **arguments)
    if day is not None and result.get("date") != day:
        requested = date.fromisoformat(day).strftime("%d-%m-%Y")
        raise DistrictError(
            f"No showtimes confirmed for {requested}. District returned a different or missing date."
        )
    return result


def number(value: object) -> str:
    if type(value) is int:
        return str(value) if 0 <= value <= 1_000_000_000 else "?"
    if type(value) is float and math.isfinite(value) and 0 <= value <= 1_000_000_000:
        return f"{value:.2f}"
    return "?"


def parse_date(value: str) -> date:
    try:
        return datetime.strptime(value, "%d-%m-%Y").date()
    except ValueError:
        try:
            return date.fromisoformat(value)
        except ValueError:
            raise argparse.ArgumentTypeError("use DD-MM-YYYY or YYYY-MM-DD") from None


def parse_after(value: str) -> time:
    if not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", value):
        raise argparse.ArgumentTypeError(
            "use a 24-hour time from 00:00 to 23:59, for example 19:00"
        )
    return time.fromisoformat(value)


def local_start(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        stamp = datetime.fromisoformat(value)
    except ValueError:
        return None
    return (
        stamp.astimezone(ZoneInfo("Asia/Kolkata"))
        if stamp.utcoffset() is not None
        else None
    )


def show_clock(value: object, day: date | None) -> str:
    local = local_start(value)
    if local is None:
        return "Time unknown"
    clock = local.strftime("%I:%M %p IST").lstrip("0")
    return clock if local.date() == day else f"{local:%d-%m-%Y}, {clock}"


def format_results(
    result: dict[str, object],
    city: str,
    *,
    screen_format: str | None = None,
    after: time | None = None,
    min_seats: int | None = None,
) -> str:
    movie = obj(result.get("movie"))
    cinemas = rows(result.get("cinemas"))
    try:
        day = date.fromisoformat(display(result.get("date")))
    except ValueError:
        day = None
    heading_date = day.strftime("%d-%m-%Y") if day else "Date unknown"
    lines = [f"{display(movie.get('name'))} | {city} | {heading_date}"]
    for cinema in cinemas:
        matching = []
        for show in rows(cinema.get("sessions")):
            if screen_format and title_key(screen_format) not in title_key(
                show.get("format") or ""
            ):
                continue
            if after is not None:
                start = local_start(show.get("start_time"))
                if start is None or (start.date(), start.time()) < (
                    day or start.date(),
                    after,
                ):
                    continue
            if min_seats is not None:
                available = show.get("available_seats")
                if (
                    show.get("sold_out") is True
                    or type(available) is not int
                    or available < min_seats
                ):
                    continue
            matching.append(show)
        if not matching:
            continue
        lines.append(f"\n{display(cinema.get('name'))}")
        for show in matching:
            seats = number(show.get("available_seats"))
            availability = (
                "Sold out"
                if show.get("sold_out") is True or seats == "0"
                else "Availability unknown"
                if seats == "?"
                else f"{seats} seats left"
            )
            low, high = number(show.get("min_price")), number(show.get("max_price"))
            price = (
                "Price unknown" if (low, high) == ("?", "?") else f"INR {low}–{high}"
            )
            lines.append(
                f"  {show_clock(show.get('start_time'), day)} | {display(show.get('language'))} "
                f"{display(show.get('format'))} | {price} | {availability}"
            )
    if len(lines) == 1 and (
        screen_format or after is not None or min_seats is not None
    ):
        lines.append("No showtimes match your filters.")
    elif len(lines) == 1:
        lines.append(
            "No showtimes returned. Check the District app for other dates or languages."
        )
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Look up a movie's showtimes once as a District guest."
    )
    movie = parser.add_mutually_exclusive_group(required=True)
    movie.add_argument("--movie", help="Exact movie title")
    movie.add_argument("--movie-id", help="Numeric District movie ID")
    parser.add_argument(
        "--city", default="Chennai", help="City name (default: Chennai)"
    )
    parser.add_argument(
        "--date",
        type=parse_date,
        help="Show date in India, DD-MM-YYYY (YYYY-MM-DD also accepted)",
    )
    parser.add_argument(
        "--format",
        dest="screen_format",
        help="Match a screen format like IMAX or IMAX 2D",
    )
    parser.add_argument(
        "--after",
        type=parse_after,
        help="Earliest start in IST, HH:MM (inclusive)",
    )
    parser.add_argument(
        "--min-seats", type=int, help="Minimum number of reported seats left"
    )
    args = parser.parse_args()
    if args.min_seats is not None and args.min_seats < 1:
        parser.error("--min-seats must be at least 1")
    if (
        args.date is not None
        and args.date < datetime.now(ZoneInfo("Asia/Kolkata")).date()
    ):
        parser.error(f"--date {args.date:%d-%m-%Y} is in the past in India")
    city = args.city.strip()
    if not city.isprintable() or not 3 <= len(city) <= 100:
        parser.error("--city must be a city name")
    if args.movie is not None and (
        len(title_key(args.movie)) < 2 or len(args.movie) > 150
    ):
        parser.error("--movie must be a movie title")
    if args.movie_id is not None and not re.fullmatch(r"[0-9]{1,20}", args.movie_id):
        parser.error("--movie-id must be numeric")
    with requests.Session() as session:
        session.trust_env = False
        client = DistrictClient(session)
        revoke = True
        try:
            client.start()
            result = showtimes(
                client,
                city,
                args.movie,
                args.movie_id,
                args.date.isoformat() if args.date else None,
            )
            print(
                format_results(
                    result,
                    city,
                    screen_format=args.screen_format,
                    after=args.after,
                    min_seats=args.min_seats,
                )
            )
            return 0
        except DistrictError as exc:
            revoke = exc.status not in {401, 403, 429}
            print(exc, file=sys.stderr)
            return 1
        finally:
            client.close(revoke=revoke)


if __name__ == "__main__":
    sys.exit(main())
