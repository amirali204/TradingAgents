"""Identity-safe OHLCV adaptation for normalized cTrader candles."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timezone
from numbers import Real

import pandas as pd

from tradingagents.dataflows.indicators import calculate_indicator, normalize_indicator_name

from .models import Candle, Timeframe

OHLCV_COLUMNS = ("Date", "Open", "High", "Low", "Close", "Volume")


@dataclass(frozen=True)
class CandleKey:
    """Identity for one broker-visible symbol and one normalized timeframe."""

    symbol: str
    timeframe: Timeframe

    def __post_init__(self) -> None:
        if not isinstance(self.symbol, str) or not self.symbol.strip():
            raise ValueError("CandleKey symbol must be a non-blank broker-visible name")
        if not isinstance(self.timeframe, Timeframe):
            raise ValueError("CandleKey timeframe must be a Timeframe")


@dataclass(frozen=True)
class CandleSeries:
    """A non-empty, identity-homogeneous sequence of cTrader candles."""

    key: CandleKey
    candles: tuple[Candle, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.key, CandleKey):
            raise ValueError("CandleSeries key must be a CandleKey")
        if not isinstance(self.candles, tuple):
            raise ValueError("CandleSeries candles must be a tuple")
        if not self.candles:
            raise ValueError("CandleSeries must contain at least one candle")

        for candle in self.candles:
            if not isinstance(candle, Candle):
                raise ValueError("CandleSeries must contain Candle instances")
            if candle.symbol is None or not str(candle.symbol).strip():
                raise ValueError("CandleSeries rejects candles with missing symbol")
            if candle.timeframe is None:
                raise ValueError("CandleSeries rejects candles with missing timeframe")
            if candle.symbol != self.key.symbol:
                raise ValueError("Candle symbol does not match CandleSeries key")
            if candle.timeframe != self.key.timeframe:
                raise ValueError("Candle timeframe does not match CandleSeries key")


@dataclass(frozen=True)
class NormalizedOHLCV:
    """OHLCV rows retaining the source symbol/timeframe identity."""

    key: CandleKey
    data: pd.DataFrame


@dataclass(frozen=True)
class KeyedIndicatorResult:
    """An indicator result that cannot lose its source candle identity."""

    key: CandleKey
    indicator: str
    values: pd.Series


def _utc_timestamp(value: datetime) -> datetime:
    if not isinstance(value, datetime):
        raise ValueError("Candle timestamp must be a datetime")
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("Candle timestamp must be timezone-aware")
    return value.astimezone(timezone.utc)


def _finite_number(value: object, field: str) -> Real:
    if isinstance(value, bool) or not isinstance(value, Real):
        raise ValueError(f"Candle {field} must be a finite number")
    if not math.isfinite(value):
        raise ValueError(f"Candle {field} must be a finite number")
    return value


def candles_to_ohlcv(series: CandleSeries) -> NormalizedOHLCV:
    """Convert one validated cTrader candle series to registry-compatible OHLCV."""

    if not isinstance(series, CandleSeries):
        raise ValueError("candles_to_ohlcv requires a CandleSeries")

    records: list[dict[str, object]] = []
    timestamps: list[datetime] = []
    for candle in series.candles:
        timestamp = _utc_timestamp(candle.timestamp)
        open_price = _finite_number(candle.open, "open")
        high_price = _finite_number(candle.high, "high")
        low_price = _finite_number(candle.low, "low")
        close_price = _finite_number(candle.close, "close")
        volume = _finite_number(candle.volume, "volume")

        if volume < 0:
            raise ValueError("Candle volume must not be negative")
        if high_price < low_price:
            raise ValueError("Candle high must be greater than or equal to low")
        if high_price < open_price or high_price < close_price:
            raise ValueError("Candle high must cover open and close")
        if low_price > open_price or low_price > close_price:
            raise ValueError("Candle low must cover open and close")

        timestamps.append(timestamp)
        records.append(
            {
                "Date": timestamp,
                "Open": open_price,
                "High": high_price,
                "Low": low_price,
                "Close": close_price,
                "Volume": volume,
            }
        )

    if len(set(timestamps)) != len(timestamps):
        raise ValueError("CandleSeries timestamps must be unique")

    data = pd.DataFrame.from_records(records, columns=OHLCV_COLUMNS)
    data["Date"] = pd.to_datetime(data["Date"], utc=True)
    data = data.sort_values("Date", kind="stable").reset_index(drop=True)
    return NormalizedOHLCV(key=series.key, data=data)


def calculate_candle_indicator(
    series: CandleSeries,
    indicator: str,
) -> KeyedIndicatorResult:
    """Calculate one dynamic registry indicator while retaining candle identity."""

    normalized = candles_to_ohlcv(series)
    name = normalize_indicator_name(indicator)
    values = calculate_indicator(normalized.data, name)
    return KeyedIndicatorResult(key=normalized.key, indicator=name, values=values.copy())
