from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pandas as pd
import pytest

from tradingagents.dataflows.ctrader import (
    Candle,
    CandleKey,
    CandleSeries,
    KeyedIndicatorResult,
    Timeframe,
    calculate_candle_indicator,
    candles_to_ohlcv,
)


def _candle(
    symbol: str | None = "EURUSD",
    timeframe: Timeframe | None = Timeframe.M1,
    *,
    timestamp: datetime | None = None,
    close: float = 100.0,
    volume: float = 1.0,
) -> Candle:
    return Candle(
        timestamp=timestamp or datetime(2026, 1, 1, tzinfo=timezone.utc),
        open=close - 0.5,
        high=close + 1.0,
        low=close - 1.0,
        close=close,
        volume=volume,
        symbol=symbol,
        timeframe=timeframe,
    )


def _series(symbol: str, timeframe: Timeframe, rows: int = 250) -> CandleSeries:
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    candles = tuple(
        _candle(
            symbol,
            timeframe,
            timestamp=start + timedelta(minutes=i),
            close=float(i + 1),
            volume=float(i + 1),
        )
        for i in range(rows)
    )
    return CandleSeries(CandleKey(symbol, timeframe), candles)


def test_candle_key_preserves_broker_visible_symbol_and_all_timeframes():
    assert CandleKey("XAUUSD", Timeframe.M1).symbol == "XAUUSD"
    assert CandleKey("eurUsd.raw+", Timeframe.M1).symbol == "eurUsd.raw+"
    assert [CandleKey("EURUSD", timeframe).timeframe for timeframe in Timeframe] == list(Timeframe)


def test_candle_key_rejects_blank_symbol_and_invalid_timeframe():
    with pytest.raises(ValueError, match="non-blank"):
        CandleKey("  ", Timeframe.M1)
    with pytest.raises(ValueError, match="Timeframe"):
        CandleKey("EURUSD", "M1")


def test_exact_schema_sorting_and_utc_conversion():
    first = datetime(2026, 1, 1, 2, tzinfo=timezone(timedelta(hours=2)))
    second = datetime(2026, 1, 1, 0, 30, tzinfo=timezone.utc)
    series = CandleSeries(
        CandleKey("EURUSD", Timeframe.M5),
        (
            _candle("EURUSD", Timeframe.M5, timestamp=first, close=2.0),
            _candle("EURUSD", Timeframe.M5, timestamp=second, close=1.0),
        ),
    )

    normalized = candles_to_ohlcv(series)

    assert normalized.key == series.key
    assert list(normalized.data.columns) == [
        "Date",
        "Open",
        "High",
        "Low",
        "Close",
        "Volume",
    ]
    assert normalized.data.index.tolist() == [0, 1]
    assert isinstance(normalized.data["Date"].dtype, pd.DatetimeTZDtype)
    assert str(normalized.data["Date"].dtype.tz) == "UTC"
    assert normalized.data["Date"].tolist() == [pd.Timestamp(first), pd.Timestamp(second)]
    assert "symbol" not in normalized.data.columns
    assert "timeframe" not in normalized.data.columns


@pytest.mark.parametrize(
    "candle, message",
    [
        (replace(_candle(), timestamp=datetime(2026, 1, 1)), "timezone-aware"),
        (replace(_candle(), open=float("nan")), "finite"),
        (replace(_candle(), high=float("inf")), "finite"),
        (replace(_candle(), volume=-1.0), "negative"),
        (replace(_candle(), high=0.0), "high"),
        (replace(_candle(), low=101.0), "low"),
    ],
)
def test_invalid_candle_values_are_rejected(candle, message):
    with pytest.raises(ValueError, match=message):
        candles_to_ohlcv(CandleSeries(CandleKey("EURUSD", Timeframe.M1), (candle,)))


def test_duplicate_timestamps_are_rejected_after_utc_normalization():
    first = _candle(timestamp=datetime(2026, 1, 1, tzinfo=timezone.utc))
    same_instant = _candle(
        timestamp=datetime(
            2026,
            1,
            1,
            1,
            tzinfo=timezone(timedelta(hours=1)),
        )
    )
    with pytest.raises(ValueError, match="unique"):
        candles_to_ohlcv(CandleSeries(CandleKey("EURUSD", Timeframe.M1), (first, same_instant)))


def test_series_rejects_empty_untagged_and_mixed_identity():
    key = CandleKey("EURUSD", Timeframe.M1)
    with pytest.raises(ValueError, match="at least one"):
        CandleSeries(key, ())
    with pytest.raises(ValueError, match="missing symbol"):
        CandleSeries(key, (_candle(symbol=None),))
    with pytest.raises(ValueError, match="missing timeframe"):
        CandleSeries(key, (_candle(timeframe=None),))
    with pytest.raises(ValueError, match="symbol"):
        CandleSeries(key, (_candle(symbol="XAUUSD"),))
    with pytest.raises(ValueError, match="timeframe"):
        CandleSeries(key, (_candle(timeframe=Timeframe.H1),))


def test_zero_volume_is_valid():
    normalized = candles_to_ohlcv(
        CandleSeries(
            CandleKey("EURUSD", Timeframe.D1),
            (_candle(timeframe=Timeframe.D1, volume=0.0),),
        )
    )
    assert normalized.data.loc[0, "Volume"] == 0.0


def test_numeric_precision_is_not_rounded():
    candle = Candle(
        timestamp=datetime(2026, 1, 1, tzinfo=timezone.utc),
        open=1.123456789012,
        high=1.123456789014,
        low=1.123456789011,
        close=1.123456789013,
        volume=0.123456789012,
        symbol="EURUSD",
        timeframe=Timeframe.M1,
    )
    normalized = candles_to_ohlcv(CandleSeries(CandleKey("EURUSD", Timeframe.M1), (candle,)))
    assert normalized.data.loc[0, "Open"] == candle.open
    assert normalized.data.loc[0, "Close"] == candle.close
    assert normalized.data.loc[0, "Volume"] == candle.volume


def test_two_symbols_and_two_timeframes_remain_independently_keyed():
    keys = {
        CandleKey(symbol, timeframe)
        for symbol in ("EURUSD", "XAUUSD")
        for timeframe in (Timeframe.M1, Timeframe.H1)
    }
    frames = {}
    results = {}

    for key in keys:
        series = _series(key.symbol, key.timeframe, rows=5)
        frames[key] = candles_to_ohlcv(series)
        results[key] = calculate_candle_indicator(series, "close_5_sma")

    assert set(frames) == keys
    assert set(results) == keys
    assert all(frame.key == key for key, frame in frames.items())
    assert all(result.key == key for key, result in results.items())
    assert len({id(frame.data) for frame in frames.values()}) == 4
    assert len({id(result.values) for result in results.values()}) == 4


@pytest.mark.parametrize("indicator", ["close_5_sma", "rsi", "macd"])
def test_dynamic_registry_indicators_work_on_converted_candles(indicator):
    series = _series("EURUSD", Timeframe.M15)
    normalized = candles_to_ohlcv(series)
    result = calculate_candle_indicator(series, indicator)

    assert isinstance(result, KeyedIndicatorResult)
    assert result.key == normalized.key
    assert result.indicator == indicator
    assert len(result.values) == len(normalized.data)
    assert result.values.index.equals(normalized.data.index)
    assert result.values.notna().any()
