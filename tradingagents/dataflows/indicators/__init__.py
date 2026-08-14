from collections.abc import Iterable

import pandas as pd

from .registry import IndicatorCalculator, IndicatorRegistry, normalize_indicator_name
from .stockstats_backend import StockstatsBackend

indicator_registry = IndicatorRegistry(backends=(StockstatsBackend(),))


def calculate_indicator(data: pd.DataFrame, indicator: str) -> pd.Series:
    return indicator_registry.calculate(data, indicator)


def register_indicator(
    name: str,
    calculator: IndicatorCalculator,
    *,
    aliases: Iterable[str] = (),
) -> None:
    indicator_registry.register(name, calculator, aliases=aliases)
