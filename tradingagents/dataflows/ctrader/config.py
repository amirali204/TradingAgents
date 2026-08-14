"""Environment-only cTrader configuration placeholders."""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class CTraderConfig:
    client_id: str | None = None
    client_secret: str | None = None
    access_token: str | None = None
    refresh_token: str | None = None
    account_id: str | None = None
    environment: str | None = None

    @classmethod
    def from_env(cls) -> CTraderConfig:
        environment = os.getenv("CTRADER_ENVIRONMENT") or None
        if environment is not None:
            environment = environment.strip().lower()
            if environment not in {"demo", "live"}:
                raise ValueError("CTRADER_ENVIRONMENT must be 'demo' or 'live'")
        values = {
            "client_id": os.getenv("CTRADER_CLIENT_ID") or None,
            "client_secret": os.getenv("CTRADER_CLIENT_SECRET") or None,
            "access_token": os.getenv("CTRADER_ACCESS_TOKEN") or None,
            "refresh_token": os.getenv("CTRADER_REFRESH_TOKEN") or None,
            "account_id": os.getenv("CTRADER_ACCOUNT_ID") or None,
            "environment": environment,
        }
        return cls(**values)
