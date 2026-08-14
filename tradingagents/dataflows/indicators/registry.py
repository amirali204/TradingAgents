from collections.abc import Callable, Iterable
from typing import Protocol

import pandas as pd

IndicatorCalculator = Callable[[pd.DataFrame], pd.Series]


class IndicatorBackend(Protocol):
    def calculate(self, data: pd.DataFrame, indicator: str) -> pd.Series:
        """Calculate an indicator against normalized OHLCV data."""


def normalize_indicator_name(indicator: str) -> str:
    """Normalize an indicator name without altering its encoded structure."""
    if not isinstance(indicator, str):
        raise ValueError("Indicator name must be a string")

    normalized = indicator.strip().lower()
    if not normalized:
        raise ValueError("Indicator name must not be empty")
    return normalized


class IndicatorRegistry:
    """Dispatch dynamic backend indicators and explicitly registered calculators."""

    def __init__(self, backends: Iterable[IndicatorBackend] = ()) -> None:
        self._backends = list(backends)
        self._calculators: dict[str, IndicatorCalculator] = {}
        self._aliases: dict[str, str] = {}

    def register_backend(self, backend: IndicatorBackend) -> None:
        self._backends.append(backend)

    def register(
        self,
        name: str,
        calculator: IndicatorCalculator,
        *,
        aliases: Iterable[str] = (),
    ) -> None:
        canonical = normalize_indicator_name(name)
        if not callable(calculator):
            raise TypeError(f"Calculator for indicator '{canonical}' must be callable")

        normalized_aliases = tuple(normalize_indicator_name(alias) for alias in aliases)
        registered_names = (canonical, *normalized_aliases)
        if len(set(registered_names)) != len(registered_names):
            raise ValueError(f"Indicator registration for '{canonical}' contains duplicate names")

        for registered_name in registered_names:
            if registered_name in self._calculators or registered_name in self._aliases:
                raise ValueError(f"Indicator name '{registered_name}' is already registered")

        self._calculators[canonical] = calculator
        self._aliases.update(dict.fromkeys(normalized_aliases, canonical))

    def calculate(self, data: pd.DataFrame, indicator: str) -> pd.Series:
        requested = normalize_indicator_name(indicator)
        canonical = self._aliases.get(requested, requested)

        calculator = self._calculators.get(canonical)
        if calculator is not None:
            try:
                result = calculator(data.copy(deep=True))
            except Exception as exc:
                raise ValueError(
                    f"Failed to calculate registered indicator '{requested}': {exc}"
                ) from exc
            return self._normalize_result(result, data, requested)

        backend_errors: list[ValueError] = []
        for backend in self._backends:
            try:
                result = backend.calculate(data, canonical)
            except ValueError as exc:
                backend_errors.append(exc)
                continue
            return self._normalize_result(result, data, requested)

        message = f"Indicator '{requested}' is not supported by any registered backend"
        if backend_errors:
            raise ValueError(message) from backend_errors[-1]
        raise ValueError(message)

    @staticmethod
    def _normalize_result(
        result: pd.Series,
        data: pd.DataFrame,
        indicator: str,
    ) -> pd.Series:
        try:
            values = pd.Series(result).reset_index(drop=True)
        except Exception as exc:
            raise ValueError(f"Indicator '{indicator}' returned an incompatible result") from exc

        if len(values) != len(data):
            raise ValueError(
                f"Indicator '{indicator}' returned {len(values)} values for {len(data)} OHLCV rows"
            )

        values.index = data.index
        values.name = indicator
        return values
