"""KPI definitions and all aggregation math.

Raw metrics in ``daily_metrics`` are additive. KPIs (ROAS, AOV, conversion rate…)
are derived from summed raw metrics for the requested period — never averaged
from daily ratios, which would be mathematically wrong.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Callable

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import DailyMetric

Totals = dict[str, float]


def _div(a: float | None, b: float | None, mul: float = 1.0) -> float | None:
    if a is None or not b:
        return None
    return a / b * mul


@dataclass(frozen=True)
class KPI:
    key: str
    label: str
    fmt: str  # currency | number | percent | ratio
    higher_is_better: bool
    compute: Callable[[Totals], float | None]
    description: str = ""


def _raw(metric: str) -> Callable[[Totals], float | None]:
    return lambda t: t.get(metric)


KPIS: dict[str, KPI] = {k.key: k for k in [
    KPI("revenue", "Revenue", "currency", True, _raw("revenue"), "Gross sales from Stripe/Shopify"),
    KPI("orders", "Orders", "number", True, _raw("orders")),
    KPI("refunds", "Refunds", "currency", False, _raw("refunds")),
    KPI("net_revenue", "Net revenue", "currency", True,
        lambda t: (t["revenue"] - t.get("refunds", 0)) if "revenue" in t else None, "Revenue minus refunds"),
    KPI("aov", "Avg order value", "currency", True, lambda t: _div(t.get("revenue"), t.get("orders"))),
    KPI("sessions", "Sessions", "number", True, _raw("sessions")),
    KPI("users", "Users", "number", True, _raw("users")),
    KPI("conversion_rate", "Conversion rate", "percent", True,
        lambda t: _div(t.get("orders"), t.get("sessions"), 100), "Orders ÷ sessions"),
    KPI("ad_spend", "Ad spend", "currency", False, _raw("ad_spend"), "Meta + Google Ads spend"),
    KPI("roas", "ROAS (blended)", "ratio", True, lambda t: _div(t.get("revenue"), t.get("ad_spend")),
        "Store revenue ÷ total ad spend"),
    KPI("platform_roas", "ROAS (platform)", "ratio", True,
        lambda t: _div(t.get("ad_purchase_value"), t.get("ad_spend")), "Ad-platform reported purchase value ÷ spend"),
    KPI("cpa", "Cost per purchase", "currency", False, lambda t: _div(t.get("ad_spend"), t.get("ad_purchases"))),
    KPI("cpc", "Cost per click", "currency", False, lambda t: _div(t.get("ad_spend"), t.get("clicks"))),
    KPI("ctr", "Click-through rate", "percent", True, lambda t: _div(t.get("clicks"), t.get("impressions"), 100)),
    KPI("impressions", "Impressions", "number", True, _raw("impressions")),
    KPI("clicks", "Clicks", "number", True, _raw("clicks")),
    KPI("ad_purchases", "Ad conversions", "number", True, _raw("ad_purchases")),
]}

SOURCES = ["stripe", "shopify", "ga4", "meta_ads", "google_ads"]


def compute_kpis(totals: Totals) -> dict[str, float | None]:
    return {k: kpi.compute(totals) for k, kpi in KPIS.items()}


def pct_change(cur: float | None, prev: float | None) -> float | None:
    if cur is None or prev is None or prev == 0:
        return None
    return (cur - prev) / abs(prev) * 100


def load_rows(
    db: Session, client_id: int, start: date, end: date, sources: list[str] | None = None
) -> list[tuple[date, str, str, float]]:
    q = (
        select(DailyMetric.date, DailyMetric.source, DailyMetric.metric, func.sum(DailyMetric.value))
        .where(DailyMetric.client_id == client_id, DailyMetric.date >= start, DailyMetric.date <= end)
        .group_by(DailyMetric.date, DailyMetric.source, DailyMetric.metric)
    )
    if sources:
        q = q.where(DailyMetric.source.in_(sources))
    return [(d, s, m, float(v)) for d, s, m, v in db.execute(q).all()]


def period_totals(db: Session, client_id: int, start: date, end: date, sources: list[str] | None = None) -> Totals:
    totals: Totals = defaultdict(float)
    for _, _, metric, value in load_rows(db, client_id, start, end, sources):
        totals[metric] += value
    return dict(totals)


def previous_period(start: date, end: date) -> tuple[date, date]:
    length = (end - start).days + 1
    return start - timedelta(days=length), start - timedelta(days=1)


def summary(db: Session, client_id: int, start: date, end: date, sources: list[str] | None = None) -> dict:
    """KPI cards: current period vs the equal-length period right before it."""
    p_start, p_end = previous_period(start, end)
    cur = compute_kpis(period_totals(db, client_id, start, end, sources))
    prev = compute_kpis(period_totals(db, client_id, p_start, p_end, sources))
    return {
        "period": {"start": start, "end": end},
        "previous_period": {"start": p_start, "end": p_end},
        "kpis": [
            {
                "key": k,
                "label": KPIS[k].label,
                "format": KPIS[k].fmt,
                "higher_is_better": KPIS[k].higher_is_better,
                "value": cur[k],
                "previous": prev[k],
                "pct_change": pct_change(cur[k], prev[k]),
            }
            for k in KPIS
            if cur[k] is not None or prev[k] is not None
        ],
    }


def timeseries(db: Session, client_id: int, start: date, end: date, sources: list[str] | None = None) -> list[dict]:
    """One point per day with every KPI computed for that day (missing days are filled)."""
    per_day: dict[date, Totals] = defaultdict(lambda: defaultdict(float))
    for d, _, metric, value in load_rows(db, client_id, start, end, sources):
        per_day[d][metric] += value
    out = []
    d = start
    while d <= end:
        totals = per_day.get(d, {})
        point = {"date": d.isoformat()}
        point.update({k: (round(v, 4) if v is not None else None) for k, v in compute_kpis(dict(totals)).items()})
        out.append(point)
        d += timedelta(days=1)
    return out


def by_source(db: Session, client_id: int, start: date, end: date) -> list[dict]:
    per_src: dict[str, Totals] = defaultdict(lambda: defaultdict(float))
    for _, src, metric, value in load_rows(db, client_id, start, end):
        per_src[src][metric] += value
    return [
        {"source": src, "metrics": dict(t), "kpis": {k: v for k, v in compute_kpis(dict(t)).items() if v is not None}}
        for src, t in sorted(per_src.items())
    ]
