from datetime import datetime, timedelta, timezone

import pytest

from tradingagents.dataflows.ctrader import (
    Candle,
    CandleKey,
    CandleSeries,
    NormalizedTick,
    ProfileQuality,
    ProfileScope,
    TickDataQuality,
    TickIdentity,
    TickProvenance,
    TickSeries,
    Timeframe,
    VolumeProfileEngine,
)


def _series(symbol="EURUSD", timeframe=Timeframe.M1):
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    candles = tuple(
        Candle(
            timestamp=start + timedelta(minutes=index),
            open=price + 0.1,
            high=price + 0.9,
            low=price,
            close=price + 0.5,
            volume=volume,
            symbol=symbol,
            timeframe=timeframe,
        )
        for index, (price, volume) in enumerate(((0.0, 10.0), (1.0, 1.0), (2.0, 8.0)))
    )
    return CandleSeries(CandleKey(symbol, timeframe), candles)


def test_deterministic_profile_levels_nodes_quality_and_provenance():
    result = VolumeProfileEngine(bin_size=1.0, value_area_percentage=0.70).composite_profile(
        _series()
    )

    assert result.poc == 0.5
    assert result.val == 0.5
    assert result.vah == 2.5
    assert result.hvn == (0.5, 2.5)
    assert result.lvn == (1.5,)
    assert result.total_weight == 19.0
    assert result.quality is ProfileQuality.OHLCV_APPROXIMATE
    assert "not true price-level traded volume" in result.provenance


def test_session_anchored_and_composite_profiles_are_scoped_deterministically():
    series = _series()
    engine = VolumeProfileEngine(bin_size=1.0)
    start = series.candles[0].timestamp

    session = engine.session_profile(series, start=start, end=start + timedelta(minutes=2))
    anchored = engine.anchored_profile(series, anchor=start + timedelta(minutes=1))
    composite = engine.composite_profile(series)

    assert session.identity.scope is ProfileScope.SESSION
    assert session.total_weight == 11.0
    assert anchored.identity.scope is ProfileScope.ANCHORED
    assert anchored.total_weight == 9.0
    assert composite.identity.scope is ProfileScope.COMPOSITE
    assert composite.total_weight == 19.0


def test_tick_profile_is_quote_frequency_approximation_without_invented_volume():
    identity = TickIdentity("EURUSD", 7, 1001, "demo")
    provenance = TickProvenance("ctrader_spot_event", "bid_ask_mid", False)
    ticks = tuple(
        NormalizedTick(
            identity,
            datetime(2026, 1, 1, minute=index, tzinfo=timezone.utc),
            price - 0.1,
            price + 0.1,
            price,
            None,
            TickDataQuality.QUOTE,
            provenance,
        )
        for index, price in enumerate((1.2, 1.3, 2.2))
    )
    result = VolumeProfileEngine(bin_size=1.0).tick_profile(TickSeries(identity, ticks))

    assert result.quality is ProfileQuality.TICK_APPROXIMATE
    assert result.total_weight == 3.0
    assert "quote frequency" in result.provenance


def test_zero_volume_is_unavailable_and_malformed_candles_are_rejected():
    zero = _series()
    zero = CandleSeries(
        zero.key,
        tuple(
            Candle(
                item.timestamp,
                item.open,
                item.high,
                item.low,
                item.close,
                0.0,
                item.symbol,
                item.timeframe,
            )
            for item in zero.candles
        ),
    )
    assert VolumeProfileEngine().composite_profile(zero).quality is ProfileQuality.UNAVAILABLE

    malformed = _series()
    bad = malformed.candles[0]
    invalid = Candle(
        bad.timestamp, bad.open, bad.low, bad.high, bad.close, bad.volume, bad.symbol, bad.timeframe
    )
    with pytest.raises(ValueError, match="high"):
        VolumeProfileEngine().composite_profile(CandleSeries(malformed.key, (invalid,)))


def test_multiple_symbols_and_timeframes_remain_independently_keyed():
    engine = VolumeProfileEngine(bin_size=1.0)
    results = {
        (symbol, timeframe): engine.composite_profile(_series(symbol, timeframe))
        for symbol in ("EURUSD", "XAUUSD")
        for timeframe in (Timeframe.M1, Timeframe.H1)
    }

    assert len(results) == 4
    assert all(
        result.identity.symbol == symbol and result.identity.timeframe is timeframe
        for (symbol, timeframe), result in results.items()
    )
