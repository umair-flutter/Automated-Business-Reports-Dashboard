"""Shared connector interface.

Every connector implements ``fetch(ctx, day) -> list[MetricValue]`` and returns
raw additive metrics for ONE local calendar day. Ratios (ROAS, CPC, conversion
rate...) are never stored; they are derived from the additive totals so that
summing across days and sources stays correct.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import date, datetime, time as dtime, timedelta, timezone
from typing import Callable, Protocol
from zoneinfo import ZoneInfo

import httpx


class ConnectorError(Exception):
    """Raised for any failure a connector cannot recover from (bad creds, API down...)."""


@dataclass
class MetricValue:
    metric: str
    value: float


@dataclass
class ConnectorContext:
    client_id: int
    timezone: str
    currency: str
    config: dict = field(default_factory=dict)
    credentials: dict = field(default_factory=dict)

    def day_bounds_utc(self, day: date) -> tuple[datetime, datetime]:
        """Start/end of a client-local calendar day, expressed in UTC."""
        tz = ZoneInfo(self.timezone)
        start = datetime.combine(day, dtime.min, tzinfo=tz)
        end = start + timedelta(days=1)
        return start.astimezone(timezone.utc), end.astimezone(timezone.utc)

    def require(self, *keys: str, where: str = "credentials") -> None:
        src = self.credentials if where == "credentials" else self.config
        missing = [k for k in keys if not src.get(k)]
        if missing:
            raise ConnectorError(f"Missing {where}: {', '.join(missing)}")


class Connector(Protocol):
    source: str
    label: str
    credential_fields: list[dict]  # [{"key","label","secret","where"}] — drives the settings form
    metrics: list[str]

    def fetch(self, ctx: ConnectorContext, day: date) -> list[MetricValue]: ...


def request_with_retry(
    method: str,
    url: str,
    *,
    retries: int = 3,
    timeout: float = 30.0,
    on_status: Callable[[httpx.Response], None] | None = None,
    **kwargs,
) -> httpx.Response:
    """HTTP call with exponential backoff on 429/5xx/network errors."""
    last_exc: Exception | None = None
    for attempt in range(retries + 1):
        try:
            resp = httpx.request(method, url, timeout=timeout, **kwargs)
        except httpx.HTTPError as exc:  # network / timeout
            last_exc = exc
        else:
            if resp.status_code == 429 or resp.status_code >= 500:
                last_exc = ConnectorError(f"HTTP {resp.status_code}: {resp.text[:300]}")
                retry_after = resp.headers.get("retry-after")
                if attempt < retries:
                    time.sleep(float(retry_after) if retry_after and retry_after.isdigit() else 2**attempt)
                    continue
            else:
                if on_status:
                    on_status(resp)
                if resp.status_code >= 400:
                    raise ConnectorError(f"HTTP {resp.status_code}: {resp.text[:500]}")
                return resp
        if attempt < retries:
            time.sleep(2**attempt)
    raise ConnectorError(f"Request failed after {retries + 1} attempts: {last_exc}")
