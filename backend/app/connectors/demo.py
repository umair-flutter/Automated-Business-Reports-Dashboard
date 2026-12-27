"""Deterministic demo data so the whole product works without real API keys.

Same (client, source, day) always yields the same numbers, so re-running a sync
is a true no-op — handy to demo idempotency. Includes weekly seasonality, a slow
growth trend and the occasional spike so anomaly alerts have something to find.
"""
import hashlib
import math
import random
from datetime import date

from app.connectors.base import ConnectorContext, MetricValue


def _rng(ctx: ConnectorContext, source: str, day: date) -> random.Random:
    seed = hashlib.sha256(f"{ctx.client_id}:{source}:{day.isoformat()}".encode()).hexdigest()
    return random.Random(int(seed[:16], 16))


def _base(ctx: ConnectorContext, day: date) -> float:
    """Shared demand curve: weekly seasonality + growth, scaled per client."""
    scale = 0.6 + (ctx.client_id % 5) * 0.25
    weekday = [1.0, 0.95, 0.97, 1.02, 1.12, 1.25, 1.18][day.weekday()]
    trend = 1 + (day.toordinal() % 365) / 365 * 0.35
    wave = 1 + 0.08 * math.sin(day.toordinal() / 9)
    return scale * weekday * trend * wave


def _spike(day: date, source: str) -> float:
    # A few deterministic "events" so the anomaly detector has work to do.
    o = day.toordinal()
    if source == "meta_ads" and o % 29 == 0:
        return 1.7
    if source in ("stripe", "shopify") and o % 41 == 0:
        return 0.55
    if source == "google_ads" and o % 33 == 0:
        return 1.5
    return 1.0


def demo_fetch(ctx: ConnectorContext, source: str, day: date) -> list[MetricValue]:
    r = _rng(ctx, source, day)
    base = _base(ctx, day) * _spike(day, source)
    noise = lambda spread=0.08: 1 + r.uniform(-spread, spread)  # noqa: E731

    if source in ("stripe", "shopify"):
        orders = max(0, round(42 * base * noise(0.12) * (1.0 if source == "stripe" else 0.8)))
        aov = 64 * noise(0.1)
        revenue = round(orders * aov, 2)
        refund_count = max(0, round(orders * 0.03 * noise(0.5)))
        refunds = round(refund_count * aov * noise(0.2), 2)
        out = [
            MetricValue("revenue", revenue),
            MetricValue("orders", orders),
            MetricValue("refunds", refunds),
        ]
        if source == "stripe":
            out += [MetricValue("refund_count", refund_count), MetricValue("fees", round(revenue * 0.029 + orders * 0.3, 2))]
        return out

    if source == "ga4":
        sessions = round(1650 * base * noise(0.1))
        users = round(sessions * 0.78 * noise(0.04))
        return [
            MetricValue("sessions", sessions),
            MetricValue("users", users),
            MetricValue("new_users", round(users * 0.62 * noise(0.05))),
            MetricValue("conversions", round(sessions * 0.031 * noise(0.15))),
            MetricValue("ga_purchases", round(sessions * 0.026 * noise(0.15))),
        ]

    if source in ("meta_ads", "google_ads"):
        is_meta = source == "meta_ads"
        spend = round((260 if is_meta else 190) * base * noise(0.1), 2)
        cpm = (11.5 if is_meta else 28) * noise(0.1)
        impressions = round(spend / cpm * 1000)
        ctr = (0.012 if is_meta else 0.045) * noise(0.15)
        clicks = round(impressions * ctr)
        cvr = (0.028 if is_meta else 0.035) * noise(0.2)
        purchases = round(clicks * cvr, 1)
        return [
            MetricValue("ad_spend", spend),
            MetricValue("impressions", impressions),
            MetricValue("clicks", clicks),
            MetricValue("ad_purchases", purchases),
            MetricValue("ad_purchase_value", round(purchases * 66 * noise(0.1), 2)),
        ]
    return []
