import re
from datetime import datetime
from decimal import Decimal, InvalidOperation
from urllib.parse import urljoin

from playwright.sync_api import Error, Locator, Page

from config import checked_url, origin
from exceptions import FailureKind, SelectionError, SiteError
from models import (
    Auditorium,
    Availability,
    CheckoutInfo,
    Listing,
    Movie,
    Price,
    Seat,
    SeatBlock,
    ShowTime,
    Venue,
)

IDENTIFIER = re.compile(r"[A-Za-z0-9_-]{1,80}")


def attr(node: Locator, key: str) -> str:
    value = node.get_attribute(f"data-{key}")
    if value is None or not value.strip() or len(value) > 300:
        raise ValueError("missing or invalid fixture attribute")
    return value


def identifier(value: str) -> str:
    if not IDENTIFIER.fullmatch(value):
        raise ValueError("invalid fixture identifier")
    return value


def flag(node: Locator, key: str) -> bool:
    value = attr(node, key)
    if value not in {"true", "false"}:
        raise ValueError("invalid fixture flag")
    return value == "true"


def price(node: Locator, key: str = "price") -> Price | None:
    if node.get_attribute(f"data-{key}") is None:
        return None
    return Price(Decimal(attr(node, key)), attr(node, "currency"))


class ReferenceAdapter:
    """Adapter for our local fixture contract. Never navigate off its configured origin."""

    minimum_interval = 1
    checkout_permitted = True
    readonly_seat_map = True

    def __init__(self, url: str):
        self.url = checked_url(url, "reference target", fixture=True)

    def navigate(self, page: Page, url: str) -> None:
        if origin(url) != origin(self.url):
            raise SiteError(FailureKind.ACCESS)
        try:
            response = page.goto(url, wait_until="domcontentloaded")
            if origin(page.url) != origin(self.url):
                raise SiteError(FailureKind.ACCESS)
        except Error:
            raise SiteError(
                FailureKind.BROWSER if page.is_closed() else FailureKind.NETWORK
            ) from None
        if response is None:
            raise SiteError(FailureKind.NETWORK)
        if response.status == 429:
            raise SiteError(FailureKind.RATE_LIMIT, response.headers.get("retry-after"))
        if response.status in {401, 403}:
            if page.locator('[data-state="challenge"]').count():
                raise SiteError(FailureKind.VERIFICATION)
            if response.status == 401 or page.locator('[data-state="login"]').count():
                raise SiteError(FailureKind.AUTH)
            raise SiteError(FailureKind.ACCESS)
        if response.status >= 500:
            raise SiteError(FailureKind.NETWORK)
        if response.status >= 400:
            raise SiteError(FailureKind.MARKUP)

    def ready(self, page: Page, state: str) -> Locator:
        selectors = (
            f'[data-state="{state}"], [data-state="login"], [data-state="challenge"]'
        )
        try:
            page.locator(selectors).first.wait_for(state="visible")
            for name, kind in (
                ("login", FailureKind.AUTH),
                ("challenge", FailureKind.VERIFICATION),
            ):
                if page.locator(f'[data-state="{name}"]').first.is_visible():
                    raise SiteError(kind)
            return page.locator(f'[data-state="{state}"]')
        except Error:
            raise SiteError(
                FailureKind.BROWSER if page.is_closed() else FailureKind.MARKUP
            ) from None

    def listing(self, page: Page, url: str) -> Listing:
        self.navigate(page, url)
        root = self.ready(page, "listing")
        try:
            shows = []
            nodes = root.locator("[data-show]")
            if nodes.count() > 1000:
                raise ValueError("fixture listing exceeds the supported scope")
            for node in nodes.all():
                link = node.get_attribute("data-map")
                shows.append(
                    ShowTime(
                        identifier(attr(node, "show")),
                        Movie(attr(node, "movie")),
                        Venue(attr(node, "venue")),
                        attr(node, "format"),
                        datetime.fromisoformat(attr(node, "starts")),
                        Availability(attr(node, "availability")),
                        price(node),
                        urljoin(url, link) if link else None,
                    )
                )
            if len({show.id for show in shows}) != len(shows):
                raise ValueError("duplicate show identifiers")
            return Listing(tuple(shows), flag(root, "complete"))
        except (Error, ValueError, InvalidOperation):
            raise SiteError(FailureKind.MARKUP) from None

    def seat_map(self, page: Page, show: ShowTime) -> Auditorium:
        if not show.navigation:
            raise SiteError(FailureKind.MARKUP)
        self.navigate(page, show.navigation)
        root = self.ready(page, "seatmap")
        try:
            seat_nodes = root.locator("[data-seat]")
            edge_nodes = root.locator("[data-from][data-to]")
            if seat_nodes.count() > 2000 or edge_nodes.count() > 5000:
                raise ValueError("fixture auditorium exceeds the supported scope")
            seats = tuple(
                Seat(
                    identifier(attr(node, "seat")),
                    attr(node, "label"),
                    attr(node, "row"),
                    float(attr(node, "x")),
                    float(attr(node, "y")),
                    flag(node, "available"),
                    flag(node, "restricted"),
                    attr(node, "category"),
                    price(node),
                )
                for node in seat_nodes.all()
            )
            edges = frozenset(
                frozenset(
                    (identifier(attr(node, "from")), identifier(attr(node, "to")))
                )
                for node in edge_nodes.all()
            )
            if attr(root, "show") != show.id:
                raise ValueError("wrong show")
            return Auditorium(seats, edges, flag(root, "geometry"))
        except (Error, ValueError, InvalidOperation):
            raise SiteError(FailureKind.MARKUP) from None

    def selection(self, page: Page) -> CheckoutInfo:
        node = page.locator("[data-selection]")
        try:
            chosen = node.get_attribute("data-selection")
            total = price(node, "total")
            if chosen is None or total is None:
                raise ValueError("unverified selection")
            ids = [identifier(value) for value in chosen.split()]
            if len(ids) != len(set(ids)):
                raise ValueError("duplicate selections")
            return CheckoutInfo(frozenset(ids), total)
        except (Error, ValueError, InvalidOperation):
            raise SelectionError("could not verify current selection") from None

    def select_seat(self, page: Page, identifier: str) -> None:
        locator = page.locator(
            f'[data-seat="{identifier}"][data-available="true"][aria-pressed="false"]'
        )
        locator.click()
        page.locator(f'[data-seat="{identifier}"][aria-pressed="true"]').wait_for(
            state="visible"
        )

    def clear_seat(self, page: Page, identifier: str) -> None:
        page.locator(f'[data-seat="{identifier}"][aria-pressed="true"]').click()
        page.locator(f'[data-seat="{identifier}"][aria-pressed="false"]').wait_for(
            state="visible"
        )

    def checkout(self, page: Page, block: SeatBlock) -> CheckoutInfo:
        page.locator("[data-checkout]").click()
        root = self.ready(page, "checkout")
        selection = self.selection(page)
        held = flag(root, "held")
        raw_expires = root.get_attribute("data-expires")
        expires = datetime.fromisoformat(raw_expires) if held and raw_expires else None
        if expires is not None and expires.utcoffset() is None:
            raise ValueError("unverified expiry")
        return CheckoutInfo(selection.seats, selection.total, held, expires)

    def completed(self, page: Page) -> bool:
        return page.locator('[data-state="completed"]').first.is_visible()
