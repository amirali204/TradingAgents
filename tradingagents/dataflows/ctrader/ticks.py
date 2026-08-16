"""Identity-safe normalization for read-only cTrader spot events."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum


class TickDataQuality(str, Enum):
    QUOTE = "QUOTE"
    PARTIAL_QUOTE = "PARTIAL_QUOTE"


@dataclass(frozen=True)
class TickIdentity:
    symbol: str
    symbol_id: int
    account_id: int
    environment: str

    def __post_init__(self) -> None:
        if not isinstance(self.symbol, str) or not self.symbol.strip():
            raise ValueError("TickIdentity symbol must be a broker-visible name")
        if (
            isinstance(self.symbol_id, bool)
            or not isinstance(self.symbol_id, int)
            or self.symbol_id <= 0
        ):
            raise ValueError("TickIdentity symbol_id must be positive")
        if (
            isinstance(self.account_id, bool)
            or not isinstance(self.account_id, int)
            or self.account_id <= 0
        ):
            raise ValueError("TickIdentity account_id must be positive")
        if self.environment not in {"demo", "live"}:
            raise ValueError("TickIdentity environment must be exactly 'demo' or 'live'")


@dataclass(frozen=True)
class TickProvenance:
    source: str
    price_basis: str
    volume_available: bool


@dataclass(frozen=True)
class NormalizedTick:
    identity: TickIdentity
    timestamp: datetime
    bid: float | None
    ask: float | None
    mid: float
    volume: float | None
    quality: TickDataQuality
    provenance: TickProvenance

    def __post_init__(self) -> None:
        if self.timestamp.tzinfo is None or self.timestamp.utcoffset() is None:
            raise ValueError("NormalizedTick timestamp must be timezone-aware")
        object.__setattr__(self, "timestamp", self.timestamp.astimezone(timezone.utc))
        for name, value in (("bid", self.bid), ("ask", self.ask), ("mid", self.mid)):
            if value is not None and not math.isfinite(value):
                raise ValueError(f"NormalizedTick {name} must be finite")
        if self.mid is None:
            raise ValueError("NormalizedTick mid must be finite")
        if self.bid is not None and self.ask is not None and self.bid > self.ask:
            raise ValueError("NormalizedTick bid must not exceed ask")
        if self.bid is None and self.ask is None:
            raise ValueError("NormalizedTick requires bid or ask")
        if self.volume is not None and (not math.isfinite(self.volume) or self.volume < 0):
            raise ValueError("NormalizedTick volume must be finite and non-negative")


@dataclass(frozen=True)
class TickSeries:
    identity: TickIdentity
    ticks: tuple[NormalizedTick, ...]

    def __post_init__(self) -> None:
        if not self.ticks:
            raise ValueError("TickSeries must contain at least one tick")
        timestamps = set()
        for tick in self.ticks:
            if tick.identity != self.identity:
                raise ValueError("TickSeries cannot mix symbol/account/environment identity")
            if tick.timestamp in timestamps:
                raise ValueError("TickSeries timestamps must be unique")
            timestamps.add(tick.timestamp)


def _field_present(value: object, field: str) -> bool:
    has_field = getattr(value, "HasField", None)
    if callable(has_field):
        try:
            return bool(has_field(field))
        except (KeyError, ValueError):
            return False
    return getattr(value, field, None) is not None


def normalize_spot_event(event: object, *, identity: TickIdentity, digits: int) -> NormalizedTick:
    """Normalize one account-bound SDK spot event without inventing volume."""

    if isinstance(digits, bool) or not isinstance(digits, int) or digits < 0:
        raise ValueError("cTrader symbol digits must be a non-negative integer")
    if int(getattr(event, "ctidTraderAccountId", 0)) != identity.account_id:
        raise ValueError("Spot event account identity does not match")
    if int(getattr(event, "symbolId", 0)) != identity.symbol_id:
        raise ValueError("Spot event symbol identity does not match")
    if not _field_present(event, "timestamp"):
        raise ValueError("Spot event timestamp is required")

    timestamp = datetime.fromtimestamp(int(event.timestamp) / 1000, tz=timezone.utc)
    scale = 10**digits
    bid = float(event.bid) / scale if _field_present(event, "bid") else None
    ask = float(event.ask) / scale if _field_present(event, "ask") else None
    if bid is None and ask is None:
        raise ValueError("Spot event must contain bid or ask")
    for name, value in (("bid", bid), ("ask", ask)):
        if value is not None and not math.isfinite(value):
            raise ValueError(f"Spot event {name} must be finite")
    if bid is not None and ask is not None and bid > ask:
        raise ValueError("Spot event bid must not exceed ask")

    if bid is not None and ask is not None:
        mid = (bid + ask) / 2
        quality = TickDataQuality.QUOTE
        basis = "bid_ask_mid"
    else:
        mid = bid if bid is not None else ask
        quality = TickDataQuality.PARTIAL_QUOTE
        basis = "single_side_proxy"
    assert mid is not None
    return NormalizedTick(
        identity=identity,
        timestamp=timestamp,
        bid=bid,
        ask=ask,
        mid=mid,
        volume=None,
        quality=quality,
        provenance=TickProvenance(
            source="ctrader_spot_event",
            price_basis=basis,
            volume_available=False,
        ),
    )


__all__ = [
    "NormalizedTick",
    "TickDataQuality",
    "TickIdentity",
    "TickProvenance",
    "TickSeries",
    "normalize_spot_event",
]
