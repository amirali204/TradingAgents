from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from tradingagents.dataflows.ctrader import (
    NormalizedTick,
    TickDataQuality,
    TickIdentity,
    TickProvenance,
    TickSeries,
    normalize_spot_event,
)


def _identity(symbol="eurUsd.raw+"):
    return TickIdentity(symbol, 7, 1001, "demo")


def test_spot_event_normalizes_utc_quote_and_preserves_broker_symbol():
    event = SimpleNamespace(
        ctidTraderAccountId=1001, symbolId=7, timestamp=1_700_000_000_000, bid=12345, ask=12347
    )
    tick = normalize_spot_event(event, identity=_identity(), digits=4)

    assert tick.identity.symbol == "eurUsd.raw+"
    assert tick.timestamp == datetime.fromtimestamp(1_700_000_000, tz=timezone.utc)
    assert tick.bid == 1.2345
    assert tick.ask == 1.2347
    assert tick.mid == pytest.approx(1.2346)
    assert tick.volume is None
    assert tick.quality is TickDataQuality.QUOTE
    assert not tick.provenance.volume_available


def test_partial_quote_uses_available_side_without_inventing_volume():
    event = SimpleNamespace(
        ctidTraderAccountId=1001, symbolId=7, timestamp=1_700_000_000_000, bid=12345
    )
    tick = normalize_spot_event(event, identity=_identity(), digits=4)

    assert tick.mid == tick.bid
    assert tick.ask is None
    assert tick.volume is None
    assert tick.quality is TickDataQuality.PARTIAL_QUOTE


def test_tick_normalization_rejects_identity_mismatch_and_invalid_quote():
    with pytest.raises(ValueError, match="account"):
        normalize_spot_event(
            SimpleNamespace(ctidTraderAccountId=1002, symbolId=7, timestamp=1, bid=1),
            identity=_identity(),
            digits=0,
        )
    with pytest.raises(ValueError, match="symbol"):
        normalize_spot_event(
            SimpleNamespace(ctidTraderAccountId=1001, symbolId=8, timestamp=1, bid=1),
            identity=_identity(),
            digits=0,
        )
    with pytest.raises(ValueError, match="exceed"):
        normalize_spot_event(
            SimpleNamespace(ctidTraderAccountId=1001, symbolId=7, timestamp=1, bid=2, ask=1),
            identity=_identity(),
            digits=0,
        )


def test_normalized_tick_converts_aware_timestamp_and_rejects_naive_timestamp():
    provenance = TickProvenance("test", "mid", False)
    tick = NormalizedTick(
        _identity(),
        datetime(2026, 1, 1, 3, tzinfo=timezone(timedelta(hours=3))),
        1.0,
        1.2,
        1.1,
        None,
        TickDataQuality.QUOTE,
        provenance,
    )
    assert tick.timestamp == datetime(2026, 1, 1, tzinfo=timezone.utc)

    with pytest.raises(ValueError, match="timezone-aware"):
        NormalizedTick(
            _identity(),
            datetime(2026, 1, 1),
            1.0,
            1.2,
            1.1,
            None,
            TickDataQuality.QUOTE,
            provenance,
        )
    with pytest.raises(ValueError, match="mid"):
        NormalizedTick(
            _identity(),
            datetime(2026, 1, 1, tzinfo=timezone.utc),
            1.0,
            1.2,
            None,
            None,
            TickDataQuality.QUOTE,
            provenance,
        )


def test_tick_series_rejects_mixed_identity_and_duplicates():
    event = SimpleNamespace(
        ctidTraderAccountId=1001, symbolId=7, timestamp=1_700_000_000_000, bid=1
    )
    tick = normalize_spot_event(event, identity=_identity(), digits=0)
    with pytest.raises(ValueError, match="identity"):
        TickSeries(_identity("XAUUSD"), (tick,))
    with pytest.raises(ValueError, match="unique"):
        TickSeries(_identity(), (tick, tick))
