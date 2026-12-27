"""Clients, their data connections and sync controls."""
from datetime import timedelta
from zoneinfo import available_timezones

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import accessible_client, admin_client, current_user, require_admin
from app.config import get_settings
from app.connectors import REGISTRY
from app.db import get_db, session_scope
from app.models import Client, Connection, DailyMetric, User
from app.security import decrypt_json, decrypt_str, encrypt_json, encrypt_str
from app.services import sync as sync_svc
from app.services.jobs import nightly

router = APIRouter(prefix="/api/clients", tags=["clients"])


class ClientIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    timezone: str = "UTC"
    currency: str = Field("USD", min_length=3, max_length=3)
    report_emails: list[EmailStr] = []
    alert_emails: list[EmailStr] = []
    alert_threshold_pct: float = Field(30.0, gt=0, le=1000)
    alerts_enabled: bool = True
    weekly_report_enabled: bool = True
    slack_webhook_url: str | None = None
    slack_digest_enabled: bool = False

    @field_validator("timezone")
    @classmethod
    def _tz(cls, v: str | None) -> str | None:
        if v is not None and v not in available_timezones():
            raise ValueError("Unknown timezone")
        return v

    @field_validator("slack_webhook_url")
    @classmethod
    def _slack(cls, v: str | None) -> str | None:
        if v and not v.startswith("https://hooks.slack.com/"):
            raise ValueError("Slack webhook must start with https://hooks.slack.com/")
        return v


class ClientPatch(ClientIn):
    name: str | None = None  # type: ignore[assignment]
    timezone: str | None = None  # type: ignore[assignment]
    currency: str | None = None  # type: ignore[assignment]


def client_out(c: Client, db: Session | None = None) -> dict:
    out = {
        "id": c.id, "name": c.name, "timezone": c.timezone, "currency": c.currency,
        "report_emails": c.report_emails or [], "alert_emails": c.alert_emails or [],
        "alert_threshold_pct": c.alert_threshold_pct, "alerts_enabled": c.alerts_enabled,
        "weekly_report_enabled": c.weekly_report_enabled, "slack_digest_enabled": c.slack_digest_enabled,
        "slack_webhook_set": bool(c.slack_webhook_encrypted),
        "connections": [{"source": x.source, "status": x.status, "demo_mode": x.demo_mode, "enabled": x.enabled,
                         "last_synced_at": x.last_synced_at} for x in c.connections],
    }
    if db is not None:
        first, last = db.execute(select(func.min(DailyMetric.date), func.max(DailyMetric.date))
                                 .where(DailyMetric.client_id == c.id)).one()
        out["data_range"] = {"first": first, "last": last}
    return out


@router.get("")
def list_clients(user: User = Depends(current_user), db: Session = Depends(get_db)):
    q = select(Client).where(Client.organization_id == user.organization_id, Client.is_active.is_(True))
    if user.role == "viewer":
        q = q.where(Client.id == user.client_id)
    return [client_out(c) for c in db.scalars(q.order_by(Client.name)).all()]


@router.get("/archived")
def list_archived(user: User = Depends(require_admin), db: Session = Depends(get_db)):
    q = select(Client).where(Client.organization_id == user.organization_id, Client.is_active.is_(False))
    return [client_out(c) for c in db.scalars(q.order_by(Client.name)).all()]


@router.post("/{client_id}/restore")
def restore_client(client_id: int, user: User = Depends(require_admin), db: Session = Depends(get_db)):
    c = db.get(Client, client_id)
    if not c or c.organization_id != user.organization_id:
        raise HTTPException(404, "Client not found")
    c.is_active = True
    db.commit()
    return client_out(c, db)


@router.post("")
def create_client(body: ClientIn, user: User = Depends(require_admin), db: Session = Depends(get_db)):
    data = body.model_dump()
    webhook = data.pop("slack_webhook_url")
    c = Client(organization_id=user.organization_id, **data, slack_webhook_encrypted=encrypt_str(webhook))
    c.currency = c.currency.upper()
    db.add(c)
    db.commit()
    return client_out(c, db)


@router.get("/{client_id}")
def get_client(client: Client = Depends(accessible_client), db: Session = Depends(get_db)):
    return client_out(client, db)


@router.patch("/{client_id}")
def update_client(body: ClientPatch, client: Client = Depends(admin_client), db: Session = Depends(get_db)):
    data = body.model_dump(exclude_unset=True)
    if "slack_webhook_url" in data:
        client.slack_webhook_encrypted = encrypt_str(data.pop("slack_webhook_url"))
    for k, v in data.items():
        if v is not None:
            setattr(client, k, v.upper() if k == "currency" else v)
    db.commit()
    return client_out(client, db)


@router.delete("/{client_id}")
def archive_client(client: Client = Depends(admin_client), db: Session = Depends(get_db)):
    client.is_active = False  # soft delete keeps history
    db.commit()
    return {"ok": True}


# ----------------------------------------------------------------- connections
@router.get("/{client_id}/connections")
def list_connections(client: Client = Depends(accessible_client)):
    existing = {c.source: c for c in client.connections}
    out = []
    for source, conn in REGISTRY.items():
        c = existing.get(source)
        creds = decrypt_json(c.credentials_encrypted) if c else {}
        out.append({
            "source": source, "label": conn.label, "fields": conn.credential_fields, "metrics": conn.metrics,
            "connected": c is not None,
            "config": c.config if c else {},
            "credentials_set": sorted(k for k, v in creds.items() if v),  # never return secrets
            "demo_mode": c.demo_mode if c else False, "enabled": c.enabled if c else False,
            "status": c.status if c else "not_connected", "last_error": c.last_error if c else None,
            "last_synced_at": c.last_synced_at if c else None,
        })
    return out


class ConnectionIn(BaseModel):
    config: dict = {}
    credentials: dict = {}  # blank values keep the stored secret
    demo_mode: bool = False
    enabled: bool = True


@router.put("/{client_id}/connections/{source}")
def upsert_connection(source: str, body: ConnectionIn, client: Client = Depends(admin_client),
                      db: Session = Depends(get_db)):
    if source not in REGISTRY:
        raise HTTPException(404, "Unknown source")
    conn = next((c for c in client.connections if c.source == source), None)
    if not conn:
        conn = Connection(client_id=client.id, source=source)
        db.add(conn)
    merged = decrypt_json(conn.credentials_encrypted)
    merged.update({k: v for k, v in body.credentials.items() if v not in (None, "")})
    conn.credentials_encrypted = encrypt_json(merged)
    conn.config = {k: v for k, v in body.config.items() if v not in (None, "")}
    conn.demo_mode, conn.enabled = body.demo_mode, body.enabled
    conn.status = "pending"
    db.commit()
    return {"ok": True}


@router.delete("/{client_id}/connections/{source}")
def delete_connection(source: str, purge_data: bool = False, client: Client = Depends(admin_client),
                      db: Session = Depends(get_db)):
    conn = next((c for c in client.connections if c.source == source), None)
    if not conn:
        raise HTTPException(404, "Not connected")
    db.delete(conn)
    if purge_data:
        db.query(DailyMetric).filter(DailyMetric.client_id == client.id, DailyMetric.source == source).delete()
    db.commit()
    return {"ok": True}


@router.post("/{client_id}/connections/{source}/test")
def test_connection(source: str, client: Client = Depends(admin_client)):
    """Fetch yesterday's data without saving it — validates credentials."""
    conn = next((c for c in client.connections if c.source == source), None)
    if not conn:
        raise HTTPException(404, "Save the connection first")
    day = sync_svc.client_today(client) - timedelta(days=1)
    try:
        values = sync_svc.fetch_one(client, conn, day)
    except Exception as exc:
        return {"ok": False, "error": str(exc)[:1000]}
    return {"ok": True, "date": day, "metrics": [{"metric": v.metric, "value": v.value} for v in values]}


# ----------------------------------------------------------------------- sync
class SyncIn(BaseModel):
    days: int = Field(3, ge=1, le=730)
    sources: list[str] | None = None


def _bg_sync(client_id: int, days: int, sources: list[str] | None) -> None:
    with session_scope() as db:
        client = db.get(Client, client_id)
        if days <= get_settings().lookback_days and not sources:
            nightly(db, client, trigger="manual")
        else:
            sync_svc.backfill(db, client, days, sources)


@router.post("/{client_id}/sync")
def trigger_sync(body: SyncIn, tasks: BackgroundTasks, client: Client = Depends(admin_client)):
    if not client.connections:
        raise HTTPException(400, "Connect at least one data source first")
    tasks.add_task(_bg_sync, client.id, body.days, body.sources)
    return {"queued": True, "days": body.days}


@router.get("/{client_id}/sync-runs")
def sync_runs(client: Client = Depends(accessible_client), db: Session = Depends(get_db), limit: int = 100):
    runs = sync_svc.recent_runs(db, client.id, min(limit, 500))
    return [{"id": r.id, "source": r.source, "date": r.date, "trigger": r.trigger, "status": r.status,
             "rows": r.rows, "error": r.error, "duration_ms": r.duration_ms, "started_at": r.started_at} for r in runs]


@router.get("/{client_id}/slack-webhook")
def slack_webhook_hint(client: Client = Depends(admin_client)):
    url = decrypt_str(client.slack_webhook_encrypted)
    return {"set": bool(url), "hint": (url[:34] + "…") if url else None}
