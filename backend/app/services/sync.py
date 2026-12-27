"""Runs connectors and writes into daily_metrics.

Guarantees:
* Idempotent — rows are upserted on (client_id, date, source, metric), so
  re-running a day replaces values instead of doubling them.
* Isolated — each connector runs in its own try/except; one broken source
  never stops the others. Failures are logged in sync_runs and alerted once
  per connection per day.
"""
from __future__ import annotations

import logging
import time
import traceback
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.connectors import ConnectorContext, ConnectorError, MetricValue, get_connector
from app.connectors.demo import demo_fetch
from app.db import is_postgres
from app.models import Alert, Client, Connection, DailyMetric, SyncRun, utcnow
from app.security import decrypt_json
from app.services.notify import send_email

log = logging.getLogger(__name__)


def client_today(client: Client) -> date:
    return datetime.now(ZoneInfo(client.timezone)).date()


def build_context(client: Client, conn: Connection) -> ConnectorContext:
    return ConnectorContext(
        client_id=client.id,
        timezone=client.timezone,
        currency=client.currency,
        config=conn.config or {},
        credentials=decrypt_json(conn.credentials_encrypted),
    )


def fetch_one(client: Client, conn: Connection, day: date) -> list[MetricValue]:
    ctx = build_context(client, conn)
    if conn.demo_mode:
        return demo_fetch(ctx, conn.source, day)
    return get_connector(conn.source).fetch(ctx, day)


def upsert_metrics(db: Session, client_id: int, day: date, source: str, values: list[MetricValue]) -> int:
    if not values:
        return 0
    rows = [
        {"client_id": client_id, "date": day, "source": source, "metric": v.metric,
         "value": round(float(v.value), 4), "updated_at": utcnow()}
        for v in values
    ]
    if is_postgres():
        from sqlalchemy.dialects.postgresql import insert
    else:
        from sqlalchemy.dialects.sqlite import insert
    stmt = insert(DailyMetric).values(rows)
    stmt = stmt.on_conflict_do_update(
        index_elements=["client_id", "date", "source", "metric"],
        set_={"value": stmt.excluded.value, "updated_at": stmt.excluded.updated_at},
    )
    db.execute(stmt)
    return len(rows)


def sync_connection(db: Session, client: Client, conn: Connection, day: date, trigger: str = "scheduled") -> SyncRun:
    started = time.monotonic()
    run = SyncRun(client_id=client.id, connection_id=conn.id, source=conn.source, date=day, trigger=trigger)
    try:
        values = fetch_one(client, conn, day)
        run.rows = upsert_metrics(db, client.id, day, conn.source, values)
        run.status = "success"
        conn.status, conn.last_error, conn.last_synced_at = "ok", None, utcnow()
    except Exception as exc:  # isolate every connector
        db.rollback()
        msg = str(exc) if isinstance(exc, ConnectorError) else f"{type(exc).__name__}: {exc}"
        log.error("Connector %s failed for client %s on %s: %s\n%s",
                  conn.source, client.id, day, msg, traceback.format_exc())
        run.status, run.error = "failed", msg[:2000]
        conn = db.merge(conn)
        conn.status, conn.last_error = "error", msg[:2000]
    run.duration_ms = int((time.monotonic() - started) * 1000)
    db.add(run)
    db.commit()
    if run.status == "failed" and trigger != "backfill":
        _alert_connector_failure(db, client, conn, day, run.error or "")
    return run


def _alert_connector_failure(db: Session, client: Client, conn: Connection, day: date, error: str) -> None:
    exists = db.scalar(select(Alert.id).where(
        Alert.client_id == client.id, Alert.kind == "connector_error",
        Alert.date == day, Alert.source == conn.source))
    if exists:
        return
    alert = Alert(client_id=client.id, kind="connector_error", date=day, source=conn.source, metric="",
                  message=f"{conn.source} sync failed for {day}: {error[:500]}")
    db.add(alert)
    db.commit()
    to = client.alert_emails or client.report_emails
    if client.alerts_enabled and to:
        try:
            send_email(
                to, f"[{client.name}] {conn.source} connector failed",
                f"<p>The <b>{conn.source}</b> connector failed while syncing <b>{day}</b>.</p>"
                f"<pre style='white-space:pre-wrap'>{_esc(error[:1500])}</pre>"
                "<p>Other data sources kept syncing normally. Check the credentials in Settings → Connections.</p>",
            )
            alert.notified = True
            db.commit()
        except Exception:  # never let alerting break the sync
            log.exception("Failed to send connector failure email")


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def sync_client(
    db: Session, client: Client, days: list[date], trigger: str = "scheduled", sources: list[str] | None = None
) -> list[SyncRun]:
    conns = [c for c in client.connections if c.enabled and (not sources or c.source in sources)]
    runs = []
    for conn in conns:
        for day in days:
            runs.append(sync_connection(db, client, conn, day, trigger))
    return runs


def nightly_days(client: Client, lookback: int) -> list[date]:
    """Yesterday plus a few earlier days: ad platforms restate conversions for ~72h."""
    today = client_today(client)
    return [today - timedelta(days=i) for i in range(lookback, 0, -1)]


def backfill(db: Session, client: Client, days: int, sources: list[str] | None = None) -> dict:
    today = client_today(client)
    dates = [today - timedelta(days=i) for i in range(days, 0, -1)]
    runs = sync_client(db, client, dates, trigger="backfill", sources=sources)
    failed = [r for r in runs if r.status == "failed"]
    return {"days": days, "runs": len(runs), "failed": len(failed),
            "errors": sorted({f"{r.source}: {r.error}" for r in failed})[:10]}


def recent_runs(db: Session, client_id: int, limit: int = 50) -> list[SyncRun]:
    return list(db.scalars(
        select(SyncRun).where(SyncRun.client_id == client_id).order_by(SyncRun.id.desc()).limit(limit)))


def now_utc() -> datetime:
    return datetime.now(timezone.utc)
