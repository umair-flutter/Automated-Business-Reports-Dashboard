"""High-level jobs used by the scheduler, the CLI and the API."""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Client, JobLock, Report, utcnow
from app.security import decrypt_str
from app.services import anomaly, goals, render
from app.services.fmt import fmt_change, fmt_value
from app.services.metrics import KPIS, compute_kpis, pct_change, period_totals
from app.services.notify import send_email, send_slack
from app.services.report import create_weekly_report, last_full_week
from app.services.sync import client_today, nightly_days, sync_client

log = logging.getLogger(__name__)


def acquire_lock(db: Session, job: str, client_id: int, run_key: str) -> bool:
    db.add(JobLock(job=job, client_id=client_id, run_key=run_key))
    try:
        db.commit()
        return True
    except IntegrityError:
        db.rollback()
        return False


def _catchup_days(db: Session, client: Client, lookback: int, max_days: int) -> list[date]:
    """The usual lookback window, widened to cover every day missed while the server was down/asleep."""
    from sqlalchemy import func, select

    from app.models import DailyMetric

    days = nightly_days(client, lookback)
    last = db.scalar(select(func.max(DailyMetric.date)).where(DailyMetric.client_id == client.id))
    if last is None or not client.connections:
        return days
    yesterday = days[-1]
    gap = (yesterday - last).days
    if gap > lookback:
        start = max(last + timedelta(days=1), yesterday - timedelta(days=max_days - 1))
        days = [start + timedelta(days=i) for i in range((yesterday - start).days + 1)]
    return days


def nightly(db: Session, client: Client, trigger: str = "scheduled") -> dict:
    s = get_settings()
    days = _catchup_days(db, client, s.lookback_days, s.max_catchup_days)
    runs = sync_client(db, client, days, trigger=trigger)
    yesterday = days[-1]
    alerts = anomaly.run_anomaly_check(db, client, yesterday)
    digest_sent = False
    if client.slack_digest_enabled:
        try:
            digest_sent = slack_digest(db, client, yesterday)
        except Exception:
            log.exception("Slack digest failed for client %s", client.id)
    return {"synced_days": [d.isoformat() for d in days], "runs": len(runs),
            "failed": sum(r.status == "failed" for r in runs), "alerts": len(alerts), "slack": digest_sent}


def send_weekly(db: Session, client: Client, report: Report, to: list[str] | None = None) -> str:
    org = client.organization
    html = render.weekly_email_html(org, client, report)
    chart = render.weekly_chart_png(db, client, report.period_start, report.period_end, org.brand_color)
    attachments = [{"filename": "chart.png", "content": chart, "content_id": "chart"}]
    try:
        pdf = render.weekly_pdf(db, org, client, report)
        attachments.append({"filename": f"{client.name}-weekly-{report.period_start}.pdf", "content": pdf})
    except Exception:
        log.exception("PDF rendering failed; sending email without it")
    result = send_email(to or client.report_emails,
                        f"{client.name}: weekly report {report.period_start:%b %d} – {report.period_end:%b %d}",
                        html, attachments)
    if not to:
        report.emailed_at = utcnow()
        db.commit()
    return result


def weekly(db: Session, client: Client, send: bool = True) -> Report:
    start, end = last_full_week(client_today(client))
    report = create_weekly_report(db, client, start, end)
    if send and client.weekly_report_enabled and client.report_emails and not report.emailed_at:
        send_weekly(db, client, report)
    return report


def slack_digest(db: Session, client: Client, day: date) -> bool:
    webhook = decrypt_str(client.slack_webhook_encrypted)
    if not webhook:
        return False
    today_k = compute_kpis(period_totals(db, client.id, day, day))
    week_k = compute_kpis(period_totals(db, client.id, day - timedelta(days=7), day - timedelta(days=1)))
    lines = []
    for key in ("revenue", "orders", "ad_spend", "roas", "sessions", "conversion_rate"):
        k = KPIS[key]
        v = today_k[key]
        if v is None:
            continue
        # Compare a day against the average day of the prior week.
        base = week_k[key] / 7 if (week_k[key] is not None and k.fmt in ("currency", "number")) else week_k[key]
        lines.append(f"• *{k.label}:* {fmt_value(v, k.fmt, client.currency)} ({fmt_change(pct_change(v, base))} vs 7-day avg)")
    prog = [g for g in goals.all_progress(db, client, day + timedelta(days=1)) if g["status"] != "no_data"]
    for g in prog[:3]:
        lines.append(f"• Goal {g['label']} ({g['period']}): {g['status'].replace('_', ' ')}")
    text = f"*{client.name} — daily digest for {day:%a %b %d}*\n" + "\n".join(lines or ["No data for yesterday."])
    return send_slack(webhook, text)


def tick(db: Session, now_utc: datetime | None = None) -> list[str]:
    """Called hourly. Each client runs its jobs at its own local time, exactly once per period."""
    s = get_settings()
    done = []
    now_utc = now_utc or datetime.now(ZoneInfo("UTC"))
    clients = db.query(Client).filter(Client.is_active.is_(True)).all()
    for client in clients:
        try:
            local = now_utc.astimezone(ZoneInfo(client.timezone))
            yesterday = local.date() - timedelta(days=1)
            if local.hour >= s.sync_hour_local and acquire_lock(db, "nightly", client.id, yesterday.isoformat()):
                nightly(db, client)
                done.append(f"nightly:{client.id}")
            if local.weekday() == 0 and local.hour >= s.weekly_report_hour_local:
                week_start, _ = last_full_week(local.date())
                if acquire_lock(db, "weekly", client.id, week_start.isoformat()):
                    weekly(db, client)
                    done.append(f"weekly:{client.id}")
        except Exception:
            db.rollback()
            log.exception("Scheduled job failed for client %s", client.id)
    return done
