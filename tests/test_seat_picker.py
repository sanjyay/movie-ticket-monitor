from dataclasses import replace
from decimal import Decimal

from models import Auditorium, Price, Seat
from seat_picker import rank_blocks


def test_geometry_adjacency_restriction_and_price(settings):
    price = Price(Decimal(100), "INR")
    seats = (
        Seat("a1", "1", "a", 0, 0, False),
        Seat("a2", "2", "a", 8, 0, True),
        Seat("b1", "1", "b", 0, 8, True, price=price),
        Seat("b3", "3", "b", 3, 8, True, price=price),
        Seat("b4", "4", "b", 5, 8, True, price=price),
        Seat("b5", "5", "b", 7, 8, True, restricted=True, price=price),
    )
    edges = frozenset(
        frozenset(pair) for pair in [("b1", "b3"), ("b3", "b4"), ("b4", "b5")]
    )
    hall = Auditorium(tuple(reversed(seats)), edges, True)
    prefs = replace(settings.preferences, maximum=price)
    assert [[s.id for s in block.seats] for block in rank_blocks(hall, prefs)] == [
        ["b3", "b4"],
        ["b1", "b3"],
    ]
    assert (
        len(
            rank_blocks(
                replace(hall, adjacency=frozenset({frozenset(("b1", "b3"))})), prefs
            )
        )
        == 1
    )
    assert not rank_blocks(replace(hall, geometry_complete=False), prefs)
    assert not rank_blocks(hall, replace(prefs, maximum=Price(Decimal(99), "INR")))
    assert not rank_blocks(hall, replace(prefs, count=4))
