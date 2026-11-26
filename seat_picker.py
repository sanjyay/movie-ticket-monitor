from collections import defaultdict
from decimal import Decimal
from itertools import pairwise

from config import Preferences
from models import Auditorium, Price, Seat, SeatBlock


def rank_blocks(auditorium: Auditorium, prefs: Preferences) -> list[SeatBlock]:
    seats = auditorium.seats
    if (
        not auditorium.geometry_complete
        or not seats
        or len({seat.id for seat in seats}) != len(seats)
        or any(not (-1e6 <= seat.x <= 1e6 and -1e6 <= seat.y <= 1e6) for seat in seats)
    ):
        return []
    left, right = min(s.x for s in seats), max(s.x for s in seats)
    front, back = min(s.y for s in seats), max(s.y for s in seats)
    rows: dict[str, list[Seat]] = defaultdict(list)
    for seat in seats:
        rows[seat.row].append(seat)
    candidates: list[
        tuple[tuple[float, float, float, Decimal, str, tuple[str, ...]], SeatBlock]
    ] = []
    for row, line in rows.items():
        line.sort(key=lambda seat: (seat.x, seat.id))
        for offset in range(len(line) - prefs.count + 1):
            group = tuple(line[offset : offset + prefs.count])
            if any(
                not s.available or (s.restricted and prefs.exclude_restricted)
                for s in group
            ):
                continue
            if any(
                a.x >= b.x or frozenset((a.id, b.id)) not in auditorium.adjacency
                for a, b in pairwise(group)
            ):
                continue
            prices = [s.price for s in group if s.price is not None]
            total = None
            if len(prices) == len(group) and len({p.currency for p in prices}) == 1:
                amount = sum((p.amount for p in prices), Decimal(0))
                if amount <= 100_000_000_000:
                    total = Price(amount, prices[0].currency)
            maximum = prefs.maximum
            if maximum and any(
                s.price is None
                or s.price.currency != maximum.currency
                or s.price.amount > maximum.amount
                for s in group
            ):
                continue
            center = (group[0].x + group[-1].x) / 2
            x = (center - left) / (right - left) if right != left else 0.5
            y = (
                (sum(s.y for s in group) / len(group) - front) / (back - front)
                if back != front
                else 0.5
            )
            dx, dy = abs(x - 0.5), abs(y - prefs.row_ratio)
            score = prefs.horizontal * (1 - 2 * dx) + prefs.vertical * (1 - dy)
            price_key = (
                total.amount
                if total and total.currency == (maximum.currency if maximum else "INR")
                else Decimal("Infinity")
            )
            key = (
                -round(score, 12),
                round(dx, 12),
                round(dy, 12),
                price_key,
                row,
                tuple(s.id for s in group),
            )
            candidates.append((key, SeatBlock(group, score, total)))
    candidates.sort(key=lambda item: item[0])
    return [block for _, block in candidates]
