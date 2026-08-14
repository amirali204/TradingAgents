import pandas as pd
from stockstats import wrap


class StockstatsBackend:
    """Dynamically resolve indicators supported by Stockstats."""

    def calculate(self, data: pd.DataFrame, indicator: str) -> pd.Series:
        try:
            stockstats_frame = wrap(data.copy(deep=True))
            return stockstats_frame[indicator].copy()
        except Exception as exc:
            raise ValueError(f"Stockstats could not calculate indicator '{indicator}'") from exc
