from datetime import date

import pytest

from district_links import district_movie_link

PUBLIC = "https://www.district.in/movies/example-feature-movie-tickets-MV921"


def test_applies_the_verified_show_date():
    assert district_movie_link(PUBLIC, movie_id="921", day=date(2026, 12, 16)) == (
        PUBLIC + "?fromdate=2026-12-16"
    )


@pytest.mark.parametrize(
    "url",
    [
        PUBLIC.replace("https", "http"),
        PUBLIC.replace("www.district.in", "www.district.in.example.invalid"),
        PUBLIC.replace("https://", "https://person@"),
        PUBLIC.replace("/movies/", "/checkout/"),
        PUBLIC + "?token=secret",
        PUBLIC + "?fromdate=2026-02-30",
        PUBLIC + "#session",
        PUBLIC.replace("921", "92"),
    ],
)
def test_rejects_nonpublic_or_wrong_movie_links(url):
    with pytest.raises(ValueError):
        district_movie_link(url, movie_id="921")
