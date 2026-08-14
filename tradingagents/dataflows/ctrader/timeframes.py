"""Mapping between normalized timeframes and cTrader period identifiers."""

from __future__ import annotations

from collections.abc import Mapping

from .models import Timeframe

DEFAULT_TIMEFRAME_MAPPING: dict[Timeframe, str] = {
    Timeframe.M1: "M1",
    Timeframe.M5: "M5",
    Timeframe.M15: "M15",
    Timeframe.H1: "H1",
    Timeframe.H4: "H4",
    Timeframe.D1: "D1",
}


def coerce_timeframe(value: Timeframe | str) -> Timeframe:
    if isinstance(value, Timeframe):
        return value
    try:
        return Timeframe[str(value).strip().upper()]
    except (KeyError, TypeError) as exc:
        supported = ", ".join(item.value for item in Timeframe)
        raise ValueError(f"Unsupported timeframe {value!r}; expected one of {supported}") from exc


def map_timeframe(
    timeframe: Timeframe | str,
    mapping: Mapping[Timeframe | str, object] | None = None,
) -> object:
    """Resolve a normalized period using the default or caller-supplied map."""

    normalized = coerce_timeframe(timeframe)
    selected = mapping if mapping is not None else DEFAULT_TIMEFRAME_MAPPING
    if normalized in selected:
        return selected[normalized]
    if normalized.value in selected:
        return selected[normalized.value]
    raise ValueError(f"No cTrader mapping configured for {normalized.value}")
