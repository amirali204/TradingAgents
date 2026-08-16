"""High-level read-only cTrader Demo market-data facade."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from .config import CTraderConfig
from .historical import HistoricalBarsClient
from .models import InstrumentMetadata, LightSymbol, Timeframe
from .ohlcv import CandleKey, CandleSeries, NormalizedOHLCV, candles_to_ohlcv
from .symbols import SymbolDirectory
from .ticks import NormalizedTick, TickIdentity, normalize_spot_event
from .timeframes import coerce_timeframe
from .transport import (
    CTraderConfigurationError,
    CTraderReadonlyTransport,
    CTraderSpotSubscription,
)


@dataclass(frozen=True)
class DemoConnectionStatus:
    environment: str
    account_id: int
    symbol_count: int
    authenticated: bool


class CTraderDemoMarketData:
    """Demo-only facade preserving broker symbol and account identity."""

    def __init__(
        self,
        config: CTraderConfig,
        *,
        transport: CTraderReadonlyTransport | None = None,
    ) -> None:
        try:
            _, _, _, account_id, environment = config.transport_values()
        except ValueError as exc:
            raise CTraderConfigurationError(str(exc)) from None
        if environment != "demo":
            raise CTraderConfigurationError("Mission 005 market data requires demo environment")
        self._transport = transport or CTraderReadonlyTransport(config)
        self._account_id = account_id
        self._symbols = SymbolDirectory(self._transport)
        self._historical = HistoricalBarsClient(self._transport, self._symbols)

    def connect(self) -> DemoConnectionStatus:
        symbols = self._symbols.discover()
        return DemoConnectionStatus("demo", self._account_id, len(symbols), True)

    def list_symbols(self, *, refresh: bool = False) -> tuple[LightSymbol, ...]:
        return self._symbols.discover(refresh=refresh)

    def get_symbol(self, symbol: str | int) -> InstrumentMetadata:
        return self._symbols.metadata_for(symbol)

    def get_candle_series(
        self,
        symbol: str | int,
        timeframe: Timeframe | str,
        **kwargs: Any,
    ) -> CandleSeries:
        metadata = self._symbols.metadata_for(symbol)
        normalized = coerce_timeframe(timeframe)
        candles = self._historical.get_historical_bars(metadata.symbol_id, normalized, **kwargs)
        return CandleSeries(CandleKey(metadata.name, normalized), tuple(candles))

    def get_ohlcv(
        self,
        symbol: str | int,
        timeframe: Timeframe | str,
        **kwargs: Any,
    ) -> NormalizedOHLCV:
        return candles_to_ohlcv(self.get_candle_series(symbol, timeframe, **kwargs))

    def subscribe_ticks(
        self,
        symbols: Sequence[str | int],
        callback: Callable[[NormalizedTick], None],
    ) -> CTraderSpotSubscription:
        metadata = [self._symbols.metadata_for(symbol) for symbol in symbols]
        by_id = {item.symbol_id: item for item in metadata}

        def receive(event: object) -> None:
            item = by_id.get(int(getattr(event, "symbolId", 0)))
            if item is None:
                return
            callback(
                normalize_spot_event(
                    event,
                    identity=TickIdentity(item.name, item.symbol_id, self._account_id, "demo"),
                    digits=item.digits,
                )
            )

        return self._transport.subscribe_spots(tuple(by_id), receive)

    def close(self) -> None:
        self._transport.close()


__all__ = ["CTraderDemoMarketData", "DemoConnectionStatus"]
