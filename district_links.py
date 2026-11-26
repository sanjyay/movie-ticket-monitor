"""Validate public District movie URLs before putting them in notifications."""

import re
from datetime import date
from urllib.parse import urlsplit, urlunsplit

MOVIE_PATH = re.compile(r"/movies/[a-z0-9][a-z0-9-]{0,180}-MV([0-9]{1,20})")


def district_movie_link(
    value: str,
    *,
    movie_id: str | None = None,
    day: date | None = None,
) -> str:
    if not value.isascii() or any(
        ord(character) <= 32 or ord(character) == 127 for character in value
    ):
        raise ValueError("expected a public HTTPS District movie page")
    parts = urlsplit(value)
    movie = MOVIE_PATH.fullmatch(parts.path)
    if (
        parts.scheme != "https"
        or parts.netloc not in {"www.district.in", "district.in"}
        or movie is None
        or (movie_id is not None and movie[1] != movie_id)
        or parts.fragment
    ):
        raise ValueError("expected a public HTTPS District movie page for this film")
    query = parts.query
    if query:
        if not re.fullmatch(r"fromdate=[0-9]{4}-[0-9]{2}-[0-9]{2}", query):
            raise ValueError("only the public fromdate query is supported")
        date.fromisoformat(query.removeprefix("fromdate="))
    if day is not None:
        query = f"fromdate={day.isoformat()}"
    return urlunsplit(("https", parts.netloc, parts.path, query, ""))
