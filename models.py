from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import StrEnum


class Availability(StrEnum):
    AVAILABLE = "available"
    SOLD_OUT = "sold_out"
    PRESALE = "presale"
    NOT_BOOKABLE = "not_bookable"


class MonitorState(StrEnum):
    INITIALIZING = "initializing"
    MONITORING = "monitoring"
    PAUSED = "paused"
    RATE_LIMITED = "rate_limited"
    RECOVERING = "recovering"
    AWAITING_USER = "awaiting_user"
    SHUTTING_DOWN = "shutting_down"
    STOPPED = "stopped"


class HealthStatus(StrEnum):
    MONITORING = "monitoring"
    STARTING = "starting"
    PAUSED = "paused"
    INTERVENTION = "awaiting_intervention"
    CHECKOUT = "at_checkout"
    RATE_LIMITED = "rate_limited"
    DEGRADED = "degraded"
    UNRESPONSIVE = "unresponsive"


@dataclass(frozen=True)
class Movie:
    title: str


@dataclass(frozen=True)
class Venue:
    name: str


@dataclass(frozen=True)
class Price:
    amount: Decimal
    currency: str

    def __post_init__(self) -> None:
        if (
            not self.amount.is_finite()
            or self.amount < 0
            or self.amount > 100_000_000_000
            or int(self.amount.as_tuple().exponent) < -6
            or len(self.currency) != 3
            or not self.currency.isascii()
            or not self.currency.isalpha()
            or not self.currency.isupper()
        ):
            raise ValueError("invalid price")


@dataclass(frozen=True)
class ShowTime:
    id: str
    movie: Movie
    venue: Venue
    format: str
    starts: datetime
    availability: Availability
    price: Price | None
    navigation: str | None = None
    available_seats: int | None = None
    click_url: str | None = None
    language: str | None = None

    def __post_init__(self) -> None:
        if self.starts.utcoffset() is None:
            raise ValueError("showtime requires a timezone")


@dataclass(frozen=True)
class Listing:
    shows: tuple[ShowTime, ...]
    complete: bool


@dataclass(frozen=True)
class Seat:
    id: str
    label: str
    row: str
    x: float
    y: float
    available: bool
    restricted: bool = False
    category: str = ""
    price: Price | None = None


@dataclass(frozen=True)
class Auditorium:
    seats: tuple[Seat, ...]
    adjacency: frozenset[frozenset[str]]
    geometry_complete: bool


@dataclass(frozen=True)
class SeatBlock:
    seats: tuple[Seat, ...]
    score: float
    total: Price | None


@dataclass(frozen=True)
class CheckoutInfo:
    seats: frozenset[str]
    total: Price
    held: bool = False
    expires: datetime | None = None


@dataclass(frozen=True)
class NotificationEvent:
    id: int
    title: str
    message: str
    attempts: int
    click_url: str | None = None
