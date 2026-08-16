"""Deterministic, provenance-aware volume profile calculations."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum

from .models import Candle, Timeframe
from .ohlcv import CandleKey, CandleSeries, candles_to_ohlcv
from .ticks import TickSeries


class ProfileQuality(str, Enum):
    EXACT = "EXACT"
    TICK_APPROXIMATE = "TICK_APPROXIMATE"
    OHLCV_APPROXIMATE = "OHLCV_APPROXIMATE"
    UNAVAILABLE = "UNAVAILABLE"


class ProfileScope(str, Enum):
    SESSION = "SESSION"
    COMPOSITE = "COMPOSITE"
    ANCHORED = "ANCHORED"


@dataclass(frozen=True)
class VolumeProfileIdentity:
    symbol: str
    timeframe: Timeframe | None
    scope: ProfileScope
    label: str | None = None


@dataclass(frozen=True)
class ProfileBin:
    price: float
    weight: float


@dataclass(frozen=True)
class VolumeProfileResult:
    identity: VolumeProfileIdentity
    quality: ProfileQuality
    provenance: str
    value_area_percentage: float
    bin_size: float
    bins: tuple[ProfileBin, ...]
    poc: float | None
    vah: float | None
    val: float | None
    hvn: tuple[float, ...]
    lvn: tuple[float, ...]
    total_weight: float


class VolumeProfileEngine:
    def __init__(self, *, value_area_percentage: float = 0.70, bin_size: float = 1.0) -> None:
        if not math.isfinite(value_area_percentage) or not 0 < value_area_percentage <= 1:
            raise ValueError("value_area_percentage must be in (0, 1]")
        if not math.isfinite(bin_size) or bin_size <= 0:
            raise ValueError("bin_size must be positive and finite")
        self.value_area_percentage = value_area_percentage
        self.bin_size = bin_size

    def composite_profile(
        self, series: CandleSeries, *, label: str | None = None
    ) -> VolumeProfileResult:
        candles_to_ohlcv(series)
        return self._from_candles(series.key, series.candles, ProfileScope.COMPOSITE, label)

    def session_profile(
        self,
        series: CandleSeries,
        *,
        start: datetime,
        end: datetime,
        label: str | None = None,
    ) -> VolumeProfileResult:
        candles_to_ohlcv(series)
        start_utc, end_utc = _utc_range(start, end)
        candles = tuple(c for c in series.candles if start_utc <= _utc(c.timestamp) < end_utc)
        return self._from_candles(series.key, candles, ProfileScope.SESSION, label)

    def anchored_profile(
        self,
        series: CandleSeries,
        *,
        anchor: datetime,
        end: datetime | None = None,
        label: str | None = None,
    ) -> VolumeProfileResult:
        candles_to_ohlcv(series)
        anchor_utc = _utc(anchor)
        end_utc = _utc(end) if end is not None else None
        candles = tuple(
            c
            for c in series.candles
            if _utc(c.timestamp) >= anchor_utc and (end_utc is None or _utc(c.timestamp) < end_utc)
        )
        return self._from_candles(series.key, candles, ProfileScope.ANCHORED, label)

    def tick_profile(
        self,
        series: TickSeries,
        *,
        scope: ProfileScope = ProfileScope.COMPOSITE,
        label: str | None = None,
    ) -> VolumeProfileResult:
        weights: dict[int, float] = {}
        for tick in series.ticks:
            index = self._index(tick.mid)
            weights[index] = weights.get(index, 0.0) + (
                tick.volume if tick.volume is not None else 1.0
            )
        identity = VolumeProfileIdentity(series.identity.symbol, None, scope, label)
        provenance = (
            "cTrader spot quote frequency by price bin; spot events do not provide traded volume"
        )
        return self._result(identity, weights, ProfileQuality.TICK_APPROXIMATE, provenance)

    def _from_candles(
        self,
        key: CandleKey,
        candles: tuple[Candle, ...],
        scope: ProfileScope,
        label: str | None,
    ) -> VolumeProfileResult:
        identity = VolumeProfileIdentity(key.symbol, key.timeframe, scope, label)
        weights: dict[int, float] = {}
        for candle in candles:
            if candle.symbol != key.symbol or candle.timeframe != key.timeframe:
                raise ValueError("Volume profile cannot mix candle identity")
            if candle.volume <= 0:
                continue
            low_index = self._index(candle.low)
            high_index = self._index(candle.high)
            count = high_index - low_index + 1
            allocation = float(candle.volume) / count
            for index in range(low_index, high_index + 1):
                weights[index] = weights.get(index, 0.0) + allocation
        provenance = (
            "cTrader TrendBar volume distributed uniformly across each candle range; "
            "not true price-level traded volume"
        )
        quality = ProfileQuality.OHLCV_APPROXIMATE if weights else ProfileQuality.UNAVAILABLE
        return self._result(identity, weights, quality, provenance)

    def _index(self, price: float) -> int:
        if not math.isfinite(price):
            raise ValueError("profile price must be finite")
        return math.floor(price / self.bin_size)

    def _result(
        self,
        identity: VolumeProfileIdentity,
        weights: dict[int, float],
        quality: ProfileQuality,
        provenance: str,
    ) -> VolumeProfileResult:
        positive = {index: weight for index, weight in weights.items() if weight > 0}
        if not positive:
            return VolumeProfileResult(
                identity,
                ProfileQuality.UNAVAILABLE,
                provenance,
                self.value_area_percentage,
                self.bin_size,
                (),
                None,
                None,
                None,
                (),
                (),
                0.0,
            )
        low, high = min(positive), max(positive)
        values = [positive.get(index, 0.0) for index in range(low, high + 1)]
        centers = [round((index + 0.5) * self.bin_size, 12) for index in range(low, high + 1)]
        poc_index = max(range(len(values)), key=lambda index: (values[index], -index))
        included = {poc_index}
        cumulative = values[poc_index]
        target = sum(values) * self.value_area_percentage
        left, right = poc_index - 1, poc_index + 1
        while cumulative < target and (left >= 0 or right < len(values)):
            left_value = values[left] if left >= 0 else -1.0
            right_value = values[right] if right < len(values) else -1.0
            chosen = left if left_value >= right_value else right
            included.add(chosen)
            cumulative += values[chosen]
            if chosen == left:
                left -= 1
            else:
                right += 1

        hvn = tuple(
            centers[index]
            for index in range(len(values))
            if values[index] > 0
            and values[index] >= (values[index - 1] if index else -1)
            and values[index] >= (values[index + 1] if index + 1 < len(values) else -1)
        )
        lvn = tuple(
            centers[index]
            for index in range(1, len(values) - 1)
            if values[index] <= values[index - 1] and values[index] <= values[index + 1]
        )
        bins = tuple(
            ProfileBin(price, weight) for price, weight in zip(centers, values, strict=True)
        )
        return VolumeProfileResult(
            identity,
            quality,
            provenance,
            self.value_area_percentage,
            self.bin_size,
            bins,
            centers[poc_index],
            centers[max(included)],
            centers[min(included)],
            hvn,
            lvn,
            sum(values),
        )


def _utc(value: datetime) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("profile timestamps must be timezone-aware")
    return value.astimezone(timezone.utc)


def _utc_range(start: datetime, end: datetime) -> tuple[datetime, datetime]:
    start_utc, end_utc = _utc(start), _utc(end)
    if start_utc >= end_utc:
        raise ValueError("profile start must precede end")
    return start_utc, end_utc


__all__ = [
    "ProfileBin",
    "ProfileQuality",
    "ProfileScope",
    "VolumeProfileEngine",
    "VolumeProfileIdentity",
    "VolumeProfileResult",
]
