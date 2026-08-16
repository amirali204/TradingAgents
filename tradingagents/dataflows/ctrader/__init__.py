"""Read-only, broker-agnostic cTrader market-data primitives."""

from .config import CTraderConfig
from .conversion import (
    reconstruct_trendbar_ohlc,
    relative_price_to_price,
    trendbar_to_ohlc,
)
from .demo import CTraderDemoMarketData, DemoConnectionStatus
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
from .ticks import (
    NormalizedTick,
    TickDataQuality,
    TickIdentity,
    TickProvenance,
    TickSeries,
    normalize_spot_event,
)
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
    CTraderSpotSubscription,
    CTraderTransportClosed,
    CTraderTransportError,
)
from .volume_profile import (
    ProfileBin,
    ProfileQuality,
    ProfileScope,
    VolumeProfileEngine,
    VolumeProfileIdentity,
    VolumeProfileResult,
)

__all__ = [
    "CTraderConfig",
    "CTraderDemoMarketData",
    "CTraderAuthenticationError",
    "CTraderConfigurationError",
    "CTraderConnectionError",
    "CTraderProtocolError",
    "CTraderRateLimitError",
    "CTraderReadonlyTransport",
    "CTraderReactorWorker",
    "CTraderRequestTimeout",
    "CTraderSessionIdentity",
    "CTraderSpotSubscription",
    "CTraderTransportClosed",
    "CTraderTransportError",
    "Candle",
    "CandleKey",
    "CandleSeries",
    "DemoConnectionStatus",
    "DEFAULT_TIMEFRAME_MAPPING",
    "HistoricalBarsClient",
    "HistoricalTrendbarTransport",
    "InstrumentMetadata",
    "KeyedIndicatorResult",
    "LightSymbol",
    "NormalizedOHLCV",
    "NormalizedTick",
    "ProfileBin",
    "ProfileQuality",
    "ProfileScope",
    "SymbolDirectory",
    "SymbolMetadataProvider",
    "SymbolTransport",
    "Timeframe",
    "TickDataQuality",
    "TickIdentity",
    "TickProvenance",
    "TickSeries",
    "VolumeProfileEngine",
    "VolumeProfileIdentity",
    "VolumeProfileResult",
    "calculate_candle_indicator",
    "candles_to_ohlcv",
    "map_timeframe",
    "normalize_spot_event",
    "reconstruct_trendbar_ohlc",
    "relative_price_to_price",
    "trendbar_to_ohlc",
]
