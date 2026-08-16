"""Structured interpretation of deterministic volume-profile results."""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum

from tradingagents.dataflows.ctrader.volume_profile import (
    ProfileQuality,
    VolumeProfileResult,
)


class ValueAreaState(str, Enum):
    ABOVE = "ABOVE"
    INSIDE = "INSIDE"
    BELOW = "BELOW"
    UNAVAILABLE = "UNAVAILABLE"


@dataclass(frozen=True)
class VolumeProfileEvidence:
    symbol: str
    timeframe: str | None
    quality: ProfileQuality
    provenance: str
    current_price: float
    value_area_state: ValueAreaState
    poc: float | None
    vah: float | None
    val: float | None
    distance_to_poc: float | None
    nearest_hvn: float | None
    nearest_lvn: float | None
    boundary_test: str | None
    profile_migration: str | None
    confluence: tuple[str, ...]


class VolumeProfileAgent:
    """Interpret profile outputs without recalculating profile levels or trading."""

    def analyze(
        self,
        profile: VolumeProfileResult,
        *,
        current_price: float,
        previous_profile: VolumeProfileResult | None = None,
        confluence_profiles: tuple[VolumeProfileResult, ...] = (),
    ) -> VolumeProfileEvidence:
        if not math.isfinite(current_price):
            raise ValueError("current_price must be finite")
        if previous_profile is not None and (
            previous_profile.identity.symbol != profile.identity.symbol
            or previous_profile.identity.timeframe != profile.identity.timeframe
        ):
            raise ValueError("profile migration requires matching symbol and timeframe identity")
        if profile.poc is None or profile.vah is None or profile.val is None:
            state = ValueAreaState.UNAVAILABLE
            distance = nearest_hvn = nearest_lvn = None
            boundary = migration = None
        else:
            state = (
                ValueAreaState.ABOVE
                if current_price > profile.vah
                else ValueAreaState.BELOW
                if current_price < profile.val
                else ValueAreaState.INSIDE
            )
            distance = current_price - profile.poc
            nearest_hvn = _nearest(current_price, profile.hvn)
            nearest_lvn = _nearest(current_price, profile.lvn)
            tolerance = profile.bin_size / 2
            boundary = (
                "VAH_TEST"
                if abs(current_price - profile.vah) <= tolerance
                else "VAL_TEST"
                if abs(current_price - profile.val) <= tolerance
                else None
            )
            migration = None
            if previous_profile is not None and previous_profile.poc is not None:
                migration = (
                    "HIGHER"
                    if profile.poc > previous_profile.poc
                    else "LOWER"
                    if profile.poc < previous_profile.poc
                    else "UNCHANGED"
                )

        confluence = tuple(
            f"{item.identity.timeframe.value if item.identity.timeframe else 'TICK'}:{item.poc}"
            for item in confluence_profiles
            if item.identity.symbol == profile.identity.symbol and item.poc is not None
        )
        return VolumeProfileEvidence(
            symbol=profile.identity.symbol,
            timeframe=profile.identity.timeframe.value if profile.identity.timeframe else None,
            quality=profile.quality,
            provenance=profile.provenance,
            current_price=current_price,
            value_area_state=state,
            poc=profile.poc,
            vah=profile.vah,
            val=profile.val,
            distance_to_poc=distance,
            nearest_hvn=nearest_hvn,
            nearest_lvn=nearest_lvn,
            boundary_test=boundary,
            profile_migration=migration,
            confluence=confluence,
        )


def _nearest(price: float, levels: tuple[float, ...]) -> float | None:
    return min(levels, key=lambda level: (abs(price - level), level)) if levels else None


__all__ = ["ValueAreaState", "VolumeProfileAgent", "VolumeProfileEvidence"]
