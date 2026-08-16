"""Read-only, broker-agnostic cTrader market-data primitives."""

from .config import CTraderConfig
from .conversion import (
    reconstruct_trendbar_ohlc,
    relative_price_to_price,
    trendbar_to_ohlc,
)
from .historical import HistoricalBarsClient, HistoricalTrendbarTransport
from .models import Candle, InstrumentMetadata, LightSymbol, Timeframe
from .ohlcv import (
    CandleKey,
    CandleSeries,
    KeyedIndicatorResult,
    NormalizedOHLCV,
    calculate_candle_indicator,
    candles_to_ohlcv,
)
from .symbols import SymbolDirectory, SymbolMetadataProvider, SymbolTransport
from .timeframes import DEFAULT_TIMEFRAME_MAPPING, map_timeframe
from .transport import (
    CTraderAuthenticationError,
    CTraderConfigurationError,
    CTraderConnectionError,
    CTraderProtocolError,
    CTraderRateLimitError,
    CTraderReactorWorker,
    CTraderReadonlyTransport,
    CTraderRequestTimeout,
    CTraderSessionIdentity,
    CTraderTransportClosed,
    CTraderTransportError,
)

__all__ = [
    "CTraderConfig",
    "CTraderAuthenticationError",
    "CTraderConfigurationError",
    "CTraderConnectionError",
    "CTraderProtocolError",
    "CTraderRateLimitError",
    "CTraderReadonlyTransport",
    "CTraderReactorWorker",
    "CTraderRequestTimeout",
    "CTraderSessionIdentity",
    "CTraderTransportClosed",
    "CTraderTransportError",
    "Candle",
    "CandleKey",
    "CandleSeries",
    "DEFAULT_TIMEFRAME_MAPPING",
    "HistoricalBarsClient",
    "HistoricalTrendbarTransport",
    "InstrumentMetadata",
    "KeyedIndicatorResult",
    "LightSymbol",
    "NormalizedOHLCV",
    "SymbolDirectory",
    "SymbolMetadataProvider",
    "SymbolTransport",
    "Timeframe",
    "calculate_candle_indicator",
    "candles_to_ohlcv",
    "map_timeframe",
    "reconstruct_trendbar_ohlc",
    "relative_price_to_price",
    "trendbar_to_ohlc",
]
