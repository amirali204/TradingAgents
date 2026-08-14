from datetime import datetime, timezone

import pytest

from tradingagents.dataflows.ctrader import (
    CTraderConfig,
    HistoricalBarsClient,
    LightSymbol,
    SymbolDirectory,
    Timeframe,
    map_timeframe,
    reconstruct_trendbar_ohlc,
    relative_price_to_price,
)


@pytest.mark.unit
def test_timeframe_mapping_and_custom_mapping():
    assert map_timeframe("m1") == "M1"
    assert map_timeframe(Timeframe.H4) == "H4"
    assert map_timeframe(Timeframe.M15, {Timeframe.M15: 15}) == 15


@pytest.mark.unit
def test_relative_price_and_trendbar_conversion():
    assert relative_price_to_price(12345678, digits=5) == 123.45678
    assert reconstruct_trendbar_ohlc(12345000, 100, 250, 50, digits=5) == (
        123.451,
        123.4525,
        123.45,
        123.4505,
    )


@pytest.mark.unit
def test_negative_trendbar_delta_is_rejected():
    with pytest.raises(ValueError, match="delta_close"):
        reconstruct_trendbar_ohlc(12345000, 100, 250, -50, digits=5)


@pytest.mark.unit
def test_trendbar_high_must_cover_open_and_close_deltas():
    with pytest.raises(ValueError, match="delta_high"):
        reconstruct_trendbar_ohlc(12345000, 250, 100, 50, digits=5)


class FakeSymbolTransport:
    def __init__(self):
        self.full_calls = []

    def list_symbols(self):
        return {"symbols": [{"symbolId": 7, "name": "XAUUSD"}, {"symbolId": 8, "name": "EURUSD"}]}

    def get_symbol(self, symbol_id):
        self.full_calls.append(symbol_id)
        return {
            "symbol": [
                {
                    7: {
                        "symbolId": 7,
                        "digits": 2,
                        "description": "Gold",
                        "stepVolume": 1000,
                    },
                    8: {"symbolId": 8, "digits": 5, "description": "Euro"},
                }[symbol_id]
            ]
        }


@pytest.mark.unit
def test_symbol_lookup_and_metadata_isolation():
    transport = FakeSymbolTransport()
    directory = SymbolDirectory(transport)
    assert directory.find("xauusd") == LightSymbol(7, "XAUUSD")
    gold = directory.metadata_for("XAUUSD")
    euro = directory.metadata_for("EURUSD")
    assert gold.digits == 2
    assert euro.digits == 5
    assert gold.description != euro.description
    assert gold.volume_step == 1000
    assert transport.full_calls == [7, 8]


@pytest.mark.unit
def test_missing_symbol_digits_is_rejected():
    transport = FakeSymbolTransport()
    transport.get_symbol = lambda symbol_id: {"symbol": [{"symbolId": symbol_id}]}
    with pytest.raises(ValueError, match="digits"):
        SymbolDirectory(transport).metadata_for("XAUUSD")


class FakeHistoricalTransport:
    def __init__(self):
        self.calls = []

    def get_trendbars(self, symbol_id, timeframe, **kwargs):
        self.calls.append((symbol_id, timeframe, kwargs))
        return {
            "trendbars": [
                {
                    "utcTimestampInMinutes": 28_333_333,
                    "low": 12345000,
                    "deltaOpen": 1000,
                    "deltaHigh": 2000,
                    "deltaClose": 1000,
                    "volume": 12,
                }
            ]
        }


@pytest.mark.unit
def test_mocked_historical_response_normalization():
    directory = SymbolDirectory(FakeSymbolTransport())
    transport = FakeHistoricalTransport()
    candles = HistoricalBarsClient(transport, directory).get_historical_bars("XAUUSD", "M1")
    assert candles[0].timestamp == datetime.fromtimestamp(1_699_999_980, tz=timezone.utc)
    assert candles[0].open == 123.46
    assert candles[0].high == 123.47
    assert candles[0].low == 123.45
    assert candles[0].close == 123.46
    assert candles[0].volume == 12
    assert transport.calls[0][0:2] == (7, "M1")


@pytest.mark.unit
def test_ctrader_config_reads_placeholders_only(monkeypatch):
    monkeypatch.setenv("CTRADER_CLIENT_ID", "client")
    monkeypatch.setenv("CTRADER_ENVIRONMENT", "demo")
    config = CTraderConfig.from_env()
    assert config.client_id == "client"
    assert config.environment == "demo"
    assert config.access_token is None
