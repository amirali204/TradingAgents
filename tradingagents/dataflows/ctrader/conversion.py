"""Pure conversions for cTrader's relative price representation."""

from __future__ import annotations

import math


def relative_price_to_price(
    relative_price: int | float,
    digits: int | None = None,
    *,
    scale: int = 100_000,
) -> float:
    """Convert a cTrader relative price into an absolute decimal price."""

    if scale <= 0:
        raise ValueError("scale must be positive")
    try:
        price = float(relative_price) / scale
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid relative price: {relative_price!r}") from exc
    return round(price, digits) if digits is not None else price


def reconstruct_trendbar_ohlc(
    low: int | float,
    delta_open: int | float = 0,
    delta_high: int | float = 0,
    delta_close: int | float = 0,
    digits: int | None = None,
    *,
    scale: int = 100_000,
) -> tuple[float, float, float, float]:
    """Reconstruct ``(open, high, low, close)`` from trendbar deltas."""

    deltas = {
        "delta_open": delta_open,
        "delta_high": delta_high,
        "delta_close": delta_close,
    }
    normalized_deltas: dict[str, float] = {}
    for name, value in deltas.items():
        try:
            normalized = float(value)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Invalid {name}: {value!r}") from exc
        if not math.isfinite(normalized) or normalized < 0:
            raise ValueError(f"{name} must be a non-negative finite delta")
        normalized_deltas[name] = normalized

    if normalized_deltas["delta_high"] < normalized_deltas["delta_open"]:
        raise ValueError("delta_high must be greater than or equal to delta_open")
    if normalized_deltas["delta_high"] < normalized_deltas["delta_close"]:
        raise ValueError("delta_high must be greater than or equal to delta_close")

    relative_values = (
        float(low) + normalized_deltas["delta_open"],
        float(low) + normalized_deltas["delta_high"],
        float(low),
        float(low) + normalized_deltas["delta_close"],
    )
    return tuple(relative_price_to_price(value, digits, scale=scale) for value in relative_values)


trendbar_to_ohlc = reconstruct_trendbar_ohlc
