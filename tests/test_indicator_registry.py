from unittest.mock import patch

import pandas as pd
import pytest

from tradingagents.dataflows.indicators import IndicatorRegistry, StockstatsBackend
from tradingagents.dataflows.stockstats_utils import StockstatsUtils
from tradingagents.dataflows.y_finance import get_stock_stats_indicators_window


def _ohlcv(rows: int = 250) -> pd.DataFrame:
    close = pd.Series(range(1, rows + 1), dtype="float64")
    return pd.DataFrame(
        {
            "Date": pd.date_range("2023-01-01", periods=rows, freq="D"),
            "Open": close - 0.25,
            "High": close + 1.0,
            "Low": close - 1.0,
            "Close": close,
            "Volume": pd.Series(range(1_000, 1_000 + rows), dtype="float64"),
        }
    )


def test_stockstats_resolves_dynamic_encoded_indicator_without_whitelist():
    registry = IndicatorRegistry(backends=(StockstatsBackend(),))

    result = registry.calculate(_ohlcv(), "close_5_sma")

    assert result.iloc[-1] == pytest.approx(248.0)


@pytest.mark.parametrize("indicator", ["rsi", "macd", "close_50_sma"])
def test_stockstats_existing_indicators_still_work(indicator):
    registry = IndicatorRegistry(backends=(StockstatsBackend(),))

    result = registry.calculate(_ohlcv(), indicator)

    assert len(result) == 250
    assert result.notna().any()


def test_unsupported_indicator_raises_clear_value_error():
    registry = IndicatorRegistry(backends=(StockstatsBackend(),))

    with pytest.raises(ValueError, match="totally_invalid_indicator"):
        registry.calculate(_ohlcv(), "totally_invalid_indicator")


def test_custom_indicator_registration_and_alias_resolution():
    registry = IndicatorRegistry()
    registry.register(
        "double_close",
        lambda data: data["Close"] * 2,
        aliases=("dc",),
    )

    canonical = registry.calculate(_ohlcv(5), " DOUBLE_CLOSE ")
    alias = registry.calculate(_ohlcv(5), "DC")

    pd.testing.assert_series_equal(alias, canonical, check_names=False)
    assert alias.iloc[-1] == 10.0


def test_duplicate_registration_fails_deterministically():
    registry = IndicatorRegistry()
    registry.register("double_close", lambda data: data["Close"] * 2, aliases=("dc",))

    with pytest.raises(ValueError, match="already registered"):
        registry.register("double_close", lambda data: data["Close"])

    with pytest.raises(ValueError, match="already registered"):
        registry.register("another_indicator", lambda data: data["Close"], aliases=("dc",))


def test_yahoo_formatted_output_remains_compatible_for_known_indicator():
    values = {"2024-01-02": "55.0", "2024-01-01": "50.0"}
    with patch(
        "tradingagents.dataflows.y_finance._get_stock_stats_bulk",
        return_value=values,
    ):
        result = get_stock_stats_indicators_window("AAPL", "rsi", "2024-01-02", 1)

    assert result.startswith("## rsi values from 2024-01-01 to 2024-01-02:\n\n")
    assert "2024-01-02: 55.0\n2024-01-01: 50.0\n" in result
    assert "RSI: Measures momentum" in result


def test_yahoo_accepts_dynamic_indicator_with_generic_description():
    values = {"2024-01-02": "10.0"}
    with patch(
        "tradingagents.dataflows.y_finance._get_stock_stats_bulk",
        return_value=values,
    ) as bulk:
        result = get_stock_stats_indicators_window("AAPL", " CLOSE_5_SMA ", "2024-01-02", 0)

    bulk.assert_called_once_with("AAPL", "close_5_sma", "2024-01-02")
    assert result.startswith("## close_5_sma values")
    assert result.endswith("This indicator was resolved dynamically through Stockstats.")


def test_single_date_stockstats_uses_registry_and_preserves_result():
    data = _ohlcv(5)
    requested_date = data["Date"].iloc[-1].strftime("%Y-%m-%d")

    with patch("tradingagents.dataflows.stockstats_utils.load_ohlcv", return_value=data):
        result = StockstatsUtils.get_stock_stats("AAPL", "close_5_sma", requested_date)

    assert result == pytest.approx(3.0)


def test_single_date_stockstats_preserves_non_trading_day_message():
    data = _ohlcv(5)

    with patch("tradingagents.dataflows.stockstats_utils.load_ohlcv", return_value=data):
        result = StockstatsUtils.get_stock_stats("AAPL", "close_5_sma", "2024-01-01")

    assert result == "N/A: Not a trading day (weekend or holiday)"
