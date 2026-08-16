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
        if environment is not None and environment not in {"demo", "live"}:
            raise ValueError("CTRADER_ENVIRONMENT must be exactly 'demo' or 'live'")
        values = {
            "client_id": os.getenv("CTRADER_CLIENT_ID") or None,
            "client_secret": os.getenv("CTRADER_CLIENT_SECRET") or None,
            "access_token": os.getenv("CTRADER_ACCESS_TOKEN") or None,
            "refresh_token": os.getenv("CTRADER_REFRESH_TOKEN") or None,
            "account_id": os.getenv("CTRADER_ACCOUNT_ID") or None,
            "environment": environment,
        }
        return cls(**values)

    def __repr__(self) -> str:
        return (
            "CTraderConfig("
            f"client_id={self.client_id!r}, "
            "client_secret=<redacted>, "
            "access_token=<redacted>, "
            "refresh_token=<redacted>, "
            f"account_id={self.account_id!r}, "
            f"environment={self.environment!r})"
        )

    __str__ = __repr__

    def transport_values(self) -> tuple[str, str, str, int, str]:
        """Return validated values required by the read-only transport."""
        required = {
            "CTRADER_CLIENT_ID": self.client_id,
            "CTRADER_CLIENT_SECRET": self.client_secret,
            "CTRADER_ACCESS_TOKEN": self.access_token,
            "CTRADER_ACCOUNT_ID": self.account_id,
            "CTRADER_ENVIRONMENT": self.environment,
        }
        missing = [
            name for name, value in required.items() if value is None or not str(value).strip()
        ]
        if missing:
            raise ValueError(f"Missing required cTrader configuration: {', '.join(missing)}")

        environment = str(self.environment)
        if environment not in {"demo", "live"}:
            raise ValueError("CTRADER_ENVIRONMENT must be exactly 'demo' or 'live'")

        account_text = str(self.account_id).strip()
        try:
            account_id = int(account_text)
        except (TypeError, ValueError) as exc:
            raise ValueError("CTRADER_ACCOUNT_ID must be an integer") from exc
        if account_id <= 0 or account_id > 2**63 - 1:
            raise ValueError("CTRADER_ACCOUNT_ID must be a positive 64-bit integer")

        return (
            str(self.client_id),
            str(self.client_secret),
            str(self.access_token),
            account_id,
            environment,
        )
