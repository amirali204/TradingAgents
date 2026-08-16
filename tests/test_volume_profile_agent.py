import inspect

import pytest

from tradingagents.agents.analysts.volume_profile_agent import (
    ValueAreaState,
    VolumeProfileAgent,
)
from tradingagents.dataflows.ctrader import (
    ProfileBin,
    ProfileQuality,
    ProfileScope,
    Timeframe,
    VolumeProfileIdentity,
    VolumeProfileResult,
)


def _profile(symbol="EURUSD", timeframe=Timeframe.M1, poc=100.0):
    return VolumeProfileResult(
        VolumeProfileIdentity(symbol, timeframe, ProfileScope.COMPOSITE),
        ProfileQuality.OHLCV_APPROXIMATE,
        "deterministic test profile",
        0.70,
        2.0,
        (ProfileBin(98.0, 1.0), ProfileBin(100.0, 3.0), ProfileBin(102.0, 1.0)),
        poc,
        102.0,
        98.0,
        (100.0,),
        (98.0,),
        5.0,
    )


@pytest.mark.parametrize(
    ("price", "state"),
    [(103.0, ValueAreaState.ABOVE), (100.0, ValueAreaState.INSIDE), (97.0, ValueAreaState.BELOW)],
)
def test_agent_interprets_engine_levels_without_recalculating_them(price, state):
    profile = _profile()
    evidence = VolumeProfileAgent().analyze(profile, current_price=price)

    assert evidence.value_area_state is state
    assert evidence.poc == profile.poc
    assert evidence.vah == profile.vah
    assert evidence.val == profile.val
    assert evidence.distance_to_poc == price - profile.poc


def test_agent_reports_boundary_migration_and_same_symbol_confluence():
    profile = _profile(poc=101.0)
    evidence = VolumeProfileAgent().analyze(
        profile,
        current_price=102.5,
        previous_profile=_profile(poc=99.0),
        confluence_profiles=(
            _profile(timeframe=Timeframe.H1, poc=100.0),
            _profile(symbol="XAUUSD", timeframe=Timeframe.H1, poc=200.0),
        ),
    )

    assert evidence.boundary_test == "VAH_TEST"
    assert evidence.profile_migration == "HIGHER"
    assert evidence.confluence == ("H1:100.0",)


def test_agent_rejects_cross_identity_migration_and_has_no_trading_surface():
    agent = VolumeProfileAgent()
    with pytest.raises(ValueError, match="identity"):
        agent.analyze(_profile(), current_price=100.0, previous_profile=_profile("XAUUSD"))

    public = {name for name, _ in inspect.getmembers(agent) if not name.startswith("_")}
    assert public == {"analyze"}
