"""Mockable historical trendbar client and response normalization."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timezone
from typing import Any, Protocol, runtime_checkable

from .conversion import reconstruct_trendbar_ohlc
from .models import Candle, Timeframe
from .symbols import SymbolMetadataProvider
from .timeframes import coerce_timeframe, map_timeframe


@runtime_checkable
class HistoricalTrendbarTransport(Protocol):
    def get_trendbars(self, symbol_id: int, timeframe: object, **kwargs: Any) -> object: ...


def _value(payload: object, *names: str, default: Any = None) -> Any:
    if isinstance(payload, Mapping):
        for name in names:
            if name in payload:
                return payload[name]
    for name in names:
        if hasattr(payload, name):
            return getattr(payload, name)
    return default


def _timestamp(payload: object) -> datetime:
    value = _value(payload, "utc_timestamp_in_minutes", "utcTimestampInMinutes")
    if value is None:
        value = _value(payload, "timestamp", "time", "utc_timestamp")
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if value is None:
        raise ValueError(f"Trendbar has no timestamp: {payload!r}")
    numeric = float(value)
    if _value(payload, "utc_timestamp_in_minutes", "utcTimestampInMinutes") is not None:
        numeric *= 60
    elif numeric > 10_000_000_000:
        numeric /= 1000
    return datetime.fromtimestamp(numeric, tz=timezone.utc)


def _bars(response: object) -> list[object]:
    if isinstance(response, Mapping):
        response = response.get("trendbars", response.get("trendbar", ()))
    else:
        response = _value(response, "trendbars", "trendbar", default=response)
    return list(response or ())


class HistoricalBarsClient:
    """Normalize fake or SDK-like historical trendbar responses into candles."""

    def __init__(
        self,
        transport: HistoricalTrendbarTransport,
        symbols: SymbolMetadataProvider,
        timeframe_mapping: Mapping[Timeframe | str, object] | None = None,
    ):
        self._transport = transport
        self._symbols = symbols
        self._timeframe_mapping = timeframe_mapping

    def get_historical_bars(
        self,
        symbol: str | int,
        timeframe: Timeframe | str,
        **kwargs: Any,
    ) -> list[Candle]:
        metadata = self._symbols.metadata_for(symbol)
        normalized_timeframe = coerce_timeframe(timeframe)
        response = self._transport.get_trendbars(
            metadata.symbol_id,
            map_timeframe(normalized_timeframe, self._timeframe_mapping),
            **kwargs,
        )
        candles: list[Candle] = []
        for trendbar in _bars(response):
            open_price, high_price, low_price, close_price = reconstruct_trendbar_ohlc(
                _value(trendbar, "low"),
                _value(trendbar, "delta_open", "deltaOpen", default=0),
                _value(trendbar, "delta_high", "deltaHigh", default=0),
                _value(trendbar, "delta_close", "deltaClose", default=0),
                digits=metadata.digits,
            )
            candles.append(
                Candle(
                    timestamp=_timestamp(trendbar),
                    open=open_price,
                    high=high_price,
                    low=low_price,
                    close=close_price,
                    volume=float(_value(trendbar, "volume", default=0) or 0),
                    symbol=metadata.name,
                    timeframe=normalized_timeframe,
                )
            )
        return candles

    fetch = get_historical_bars
    get_candles = get_historical_bars
