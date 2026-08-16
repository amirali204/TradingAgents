from types import SimpleNamespace

import pytest

from tradingagents.dataflows.ctrader import CTraderConfig, CTraderDemoMarketData, Timeframe
from tradingagents.dataflows.ctrader.transport import CTraderConfigurationError


def _config(environment="demo"):
    return CTraderConfig(
        client_id="client",
        client_secret="secret",
        access_token="access",
        account_id="1001",
        environment=environment,
    )


class FakeTransport:
    def __init__(self):
        self.callback = None
        self.closed = False

    def list_symbols(self):
        return {
            "symbols": [{"symbolId": 7, "name": "eurUsd.raw+"}, {"symbolId": 8, "name": "XAUUSD"}]
        }

    def get_symbol(self, symbol_id):
        names = {7: "eurUsd.raw+", 8: "XAUUSD"}
        return {"symbol": [{"symbolId": symbol_id, "name": names[symbol_id], "digits": 2}]}

    def get_trendbars(self, symbol_id, timeframe, **kwargs):
        return {
            "trendbars": [
                {
                    "utcTimestampInMinutes": 28_333_333 + symbol_id,
                    "low": 100,
                    "deltaOpen": 0,
                    "deltaHigh": 5,
                    "deltaClose": 2,
                    "volume": symbol_id,
                }
            ]
        }

    def subscribe_spots(self, symbol_ids, callback):
        self.callback = callback
        return SimpleNamespace(close=lambda: None, symbol_ids=symbol_ids)

    def close(self):
        self.closed = True


def test_demo_facade_rejects_live_configuration():
    with pytest.raises(CTraderConfigurationError, match="demo"):
        CTraderDemoMarketData(_config("live"), transport=FakeTransport())


def test_demo_facade_preserves_multi_symbol_candle_identity():
    market = CTraderDemoMarketData(_config(), transport=FakeTransport())
    first = market.get_candle_series("eurUsd.raw+", "m1")
    second = market.get_candle_series("XAUUSD", Timeframe.H1)

    assert first.key.symbol == "eurUsd.raw+"
    assert first.key.timeframe is Timeframe.M1
    assert second.key.symbol == "XAUUSD"
    assert second.key.timeframe is Timeframe.H1
    assert first.candles[0].symbol != second.candles[0].symbol
    assert market.get_ohlcv("eurUsd.raw+", "M5").key.timeframe is Timeframe.M5


def test_demo_connect_status_and_tick_callback_are_sanitized_and_identity_safe():
    transport = FakeTransport()
    market = CTraderDemoMarketData(_config(), transport=transport)
    status = market.connect()
    received = []
    subscription = market.subscribe_ticks(("eurUsd.raw+", "XAUUSD"), received.append)
    transport.callback(
        SimpleNamespace(
            ctidTraderAccountId=1001,
            symbolId=7,
            timestamp=1_700_000_000_000,
            bid=123,
            ask=125,
        )
    )

    assert status.environment == "demo"
    assert status.account_id == 1001
    assert status.symbol_count == 2
    assert "secret" not in repr(status)
    assert subscription.symbol_ids == (7, 8)
    assert received[0].identity.symbol == "eurUsd.raw+"
    assert received[0].identity.account_id == 1001
    assert received[0].volume is None

    market.close()
    assert transport.closed
