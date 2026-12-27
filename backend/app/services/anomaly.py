"""Daily anomaly detection: flag metrics that moved more than X% vs their 7-day average."""
from __future__ import annotations

import logging
from collections import defaultdict
from datetime import date, timedelta
from html import escape

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Alert, Client
from app.services.fmt import fmt_change, fmt_value
from app.services.metrics import KPIS, compute_kpis, load_rows
from app.services.notify import send_email

log = logging.getLogger(__name__)

# KPIs checked on the blended totals (in addition to every raw source metric).
TOTAL_KPIS = ["revenue", "orders", "ad_spend", "roas", "sessions", "conversion_rate", "cpa", "ad_purchases"]
# Per-source checks (e.g. "Meta spend doubled") — only for metrics several sources share.
SOURCE_METRICS = ["revenue", "orders", "ad_spend", "ad_purchases"]
# Ignore tiny baselines — "2 orders became 3" is +50% but not news.
MIN_BASELINE = {"currency": 20.0, "number": 10.0, "percent": 0.1, "ratio": 0.1}


def detect(db: Session, client: Client, day: date, threshold_pct: float | None = None) -> list[dict]:
    threshold = threshold_pct if threshold_pct is not None else client.alert_threshold_pct
    rows = load_rows(db, client.id, day - timedelta(days=7), day)
    per_day_src: dict[tuple[date, str], dict[str, float]] = defaultdict(lambda: defaultdict(float))
    per_day_total: dict[date, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    for d, src, metric, value in rows:
        per_day_src[(d, src)][metric] += value
        per_day_total[d][metric] += value

    baseline_days = [day - timedelta(days=i) for i in range(1, 8)]
    findings = []

    def check(source: str, metric: str, label: str, fmt: str, today_val: float | None, hist: list[float]):
        if today_val is None or len(hist) < 4:
            return
        avg = sum(hist) / len(hist)
        if abs(avg) < MIN_BASELINE.get(fmt, 10):
            return
        change = (today_val - avg) / abs(avg) * 100
        if abs(change) > threshold:
            findings.append({"source": source, "metric": metric, "label": label, "value": today_val,
                             "baseline": avg, "pct_change": change, "format": fmt})

    # Blended business KPIs first — these are what owners care about.
    for key in TOTAL_KPIS:
        k = KPIS[key]
        today_v = compute_kpis(dict(per_day_total.get(day, {})))[key]
        hist = [v for d in baseline_days if d in per_day_total
                and (v := compute_kpis(dict(per_day_total[d]))[key]) is not None]
        if today_v is None and hist and k.fmt in ("currency", "number"):
            today_v = 0.0  # data stopped arriving: a -100% move worth flagging
        check("all", key, k.label, k.fmt, today_v, hist)

    # Per-source drill-down, only for core metrics reported by 2+ sources
    # (with a single source the blended check above already covers it).
    providers: dict[str, set[str]] = defaultdict(set)
    for (_, src), vals in per_day_src.items():
        for m in vals:
            providers[m].add(src)
    for m in SOURCE_METRICS:
        if len(providers.get(m, ())) < 2:
            continue
        for src in providers[m]:
            hist = [per_day_src[(d, src)][m] for d in baseline_days if m in per_day_src.get((d, src), {})]
            val = per_day_src.get((day, src), {}).get(m, 0.0 if hist else None)
            check(src, m, KPIS[m].label, KPIS[m].fmt, val, hist)
    return findings


def run_anomaly_check(db: Session, client: Client, day: date, notify: bool = True) -> list[Alert]:
    if not client.alerts_enabled:
        return []
    new_alerts = []
    for f in detect(db, client, day):
        exists = db.scalar(select(Alert.id).where(
            Alert.client_id == client.id, Alert.kind == "anomaly", Alert.date == day,
            Alert.source == f["source"], Alert.metric == f["metric"]))
        if exists:
            continue
        where = "" if f["source"] == "all" else f" ({f['source']})"
        msg = (f"{f['label']}{where} was {fmt_value(f['value'], f['format'], client.currency)} on {day}, "
               f"{fmt_change(f['pct_change'])} vs its 7-day average of {fmt_value(f['baseline'], f['format'], client.currency)}.")
        a = Alert(client_id=client.id, kind="anomaly", date=day, source=f["source"], metric=f["metric"],
                  value=f["value"], baseline=f["baseline"], pct_change=f["pct_change"], message=msg)
        db.add(a)
        new_alerts.append(a)
    db.commit()
    to = client.alert_emails or client.report_emails
    if notify and new_alerts and to:
        items = "".join(f"<li>{escape(a.message)}</li>" for a in new_alerts)
        try:
            send_email(to, f"[{client.name}] {len(new_alerts)} unusual change(s) on {day}",
                       f"<p>These metrics moved more than {client.alert_threshold_pct:.0f}% vs their 7-day average:</p>"
                       f"<ul>{items}</ul>")
            for a in new_alerts:
                a.notified = True
            db.commit()
        except Exception:
            log.exception("Failed to send anomaly email")
    return new_alerts
