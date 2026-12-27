"""Agency portfolio view: every client's headline numbers and health on one screen."""
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import require_admin
from app.db import get_db
from app.models import Alert, Client, User
from app.services.metrics import KPIS, summary
from app.services.sync import client_today

router = APIRouter(prefix="/api", tags=["overview"])

OVERVIEW_KPIS = ["revenue", "orders", "ad_spend", "roas", "conversion_rate"]


@router.get("/overview")
def overview(days: int = Query(7, ge=1, le=90), user: User = Depends(require_admin), db: Session = Depends(get_db)):
    clients = db.scalars(select(Client).where(
        Client.organization_id == user.organization_id, Client.is_active.is_(True)).order_by(Client.name)).all()
    if not clients:
        return {"days": days, "clients": [], "kpis": []}
    open_alerts = dict(db.execute(
        select(Alert.client_id, func.count(Alert.id))
        .where(Alert.client_id.in_([c.id for c in clients]), Alert.acknowledged.is_(False))
        .group_by(Alert.client_id)).all())
    rows = []
    for c in clients:
        end = client_today(c) - timedelta(days=1)
        start = end - timedelta(days=days - 1)
        s = summary(db, c.id, start, end)
        by_key = {k["key"]: k for k in s["kpis"]}
        failing = [x.source for x in c.connections if x.status == "error"]
        last_sync = max((x.last_synced_at for x in c.connections if x.last_synced_at), default=None)
        if not c.connections:
            health = "setup"
        elif failing:
            health = "error"
        else:
            health = "ok"
        rows.append({
            "id": c.id, "name": c.name, "currency": c.currency, "timezone": c.timezone,
            "period": {"start": start, "end": end},
            "kpis": {k: {"value": by_key[k]["value"], "pct_change": by_key[k]["pct_change"]}
                     for k in OVERVIEW_KPIS if k in by_key},
            "open_alerts": open_alerts.get(c.id, 0), "failing_sources": failing,
            "sources": [x.source for x in c.connections], "last_synced_at": last_sync, "health": health,
        })
    return {"days": days, "clients": rows,
            "kpis": [{"key": k, "label": KPIS[k].label, "format": KPIS[k].fmt,
                      "higher_is_better": KPIS[k].higher_is_better} for k in OVERVIEW_KPIS]}
