import logging
from collections.abc import Callable
from datetime import datetime

from playwright.sync_api import Error, Page

from adapters.base import BookingSiteAdapter
from config import Settings
from exceptions import SelectionError, SiteError
from models import CheckoutInfo, Price, ShowTime
from seat_picker import rank_blocks
from state_store import StateStore

LOG = logging.getLogger(__name__)


def verify(info: CheckoutInfo, ids: frozenset[str], total: Price) -> None:
    if info.seats != ids or info.total != total:
        raise SelectionError("selection or price changed")


def assist(
    settings: Settings,
    store: StateStore,
    provider: str,
    adapter: BookingSiteAdapter,
    page: Page,
    show: ShowTime,
    now: Callable[[], datetime],
    stopping: Callable[[], bool],
) -> None:
    if (
        provider != "reference"
        or not settings.checkout
        or settings.headless
        or not adapter.checkout_permitted
        or store.checkout_state() is not None
    ):
        return

    def interrupted() -> bool:
        return (
            stopping()
            or now() >= show.starts
            or store.paused()
            or store.provider(provider).blocked is not None
        )

    if interrupted():
        return
    # Repeat only read-only revalidation. No selection click is retried.
    blocks = rank_blocks(adapter.seat_map(page, show), settings.preferences)
    block = next((candidate for candidate in blocks if candidate.total), None)
    for _ in range(settings.selection_retries + 1):
        if block is None or block.total is None or interrupted():
            return
        fresh = rank_blocks(adapter.seat_map(page, show), settings.preferences)
        if block in fresh:
            break
        block = next((candidate for candidate in fresh if candidate.total), None)
    else:
        return
    if not store.begin_checkout(
        provider, show.id, now().timestamp(), show.starts.timestamp()
    ):
        return
    try:
        verify(
            adapter.selection(page),
            frozenset(),
            Price(block.total.amount * 0, block.total.currency),
        )
        selected: frozenset[str] = frozenset()
        for seat in block.seats:
            if interrupted():
                raise SelectionError("service is stopping")
            adapter.select_seat(page, seat.id)
            selected |= {seat.id}
            expected = block.total.amount * 0
            for chosen in block.seats:
                if chosen.id in selected:
                    assert chosen.price is not None
                    expected += chosen.price.amount
            verify(
                adapter.selection(page), selected, Price(expected, block.total.currency)
            )
        if interrupted():
            raise SelectionError("service is stopping")
        info = adapter.checkout(page, block)
        verify(info, selected, block.total)
        timestamp = now().timestamp()
        expiry = info.expires.timestamp() if info.held and info.expires else None
        if expiry is not None and expiry <= timestamp:
            raise SelectionError("reported reservation already expired")
        labels = ", ".join(seat.label for seat in block.seats)
        message = (
            f"{show.movie.title} at {show.venue.name}\nSeats: {labels}\n"
            f"Total: {info.total.amount:f} {info.total.currency}\n"
        )
        if info.held and info.expires:
            message += f"Confirmed expiry: {info.expires.astimezone(settings.preferences.timezone):%Y-%m-%d %H:%M %Z}\n"
        message += "Open the original browser session for manual review."
        store.record_checkout(
            "held" if info.held else "ready",
            timestamp,
            "Tickets Held - Complete Payment" if info.held else "Checkout ready",
            message,
            expiry,
        )
    except (SelectionError, SiteError, Error, ValueError):
        # An action can succeed after the UI times out. Keep the latch and the page.
        store.record_checkout(
            "review",
            now().timestamp(),
            "Checkout needs manual review",
            "The selection or checkout could not be confirmed. Check the original browser.",
        )
        LOG.warning("simulated checkout needs review")
