"""Normalized market-data models shared by data providers."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum


class Timeframe(str, Enum):
    """Supported normalized candle periods."""

    M1 = "M1"
    M5 = "M5"
    M15 = "M15"
    H1 = "H1"
    H4 = "H4"
    D1 = "D1"

    @property
    def minutes(self) -> int:
        return {"M1": 1, "M5": 5, "M15": 15, "H1": 60, "H4": 240, "D1": 1440}[self.value]


@dataclass(frozen=True)
class LightSymbol:
    """The small symbol record returned by cTrader symbol discovery."""

    symbol_id: int
    name: str

    @property
    def id(self) -> int:
        return self.symbol_id


@dataclass(frozen=True)
class InstrumentMetadata:
    """Full, immutable metadata for one broker-visible instrument."""

    symbol_id: int
    name: str
    digits: int
    pip_position: int | None = None
    description: str | None = None
    base_asset: str | None = None
    quote_asset: str | None = None
    min_volume: int | None = None
    max_volume: int | None = None
    volume_step: int | None = None

    @property
    def id(self) -> int:
        return self.symbol_id

    @property
    def broker_name(self) -> str:
        return self.name


@dataclass(frozen=True)
class Candle:
    """Normalized OHLCV candle produced from a historical trendbar."""

    timestamp: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float = 0.0
    symbol: str | None = None
    timeframe: Timeframe | None = None

    @property
    def utc_timestamp(self) -> datetime:
        return self.timestamp
