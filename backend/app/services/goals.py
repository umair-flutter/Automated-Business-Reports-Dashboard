"""Goal tracking: progress and end-of-period projection for any KPI."""
from __future__ import annotations

import calendar
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Client, Goal
from app.services.metrics import KPIS, compute_kpis, period_totals

ADDITIVE_FORMATS = {"currency", "number"}  # ratios are not projected — they're already rates


def period_bounds(period: str, today: date) -> tuple[date, date]:
    if period == "week":
        start = today - timedelta(days=today.weekday())
        return start, start + timedelta(days=6)
    if period == "quarter":
        q = (today.month - 1) // 3
        start = date(today.year, q * 3 + 1, 1)
        end_month = q * 3 + 3
        return start, date(today.year, end_month, calendar.monthrange(today.year, end_month)[1])
    start = today.replace(day=1)
    return start, today.replace(day=calendar.monthrange(today.year, today.month)[1])


def goal_progress(db: Session, client: Client, goal: Goal, today: date) -> dict:
    start, end = period_bounds(goal.period, today)
    # Data is complete through yesterday.
    through = min(today - timedelta(days=1), end)
    k = KPIS.get(goal.metric)
    actual = None
    if through >= start and k:
        actual = compute_kpis(period_totals(db, client.id, start, through))[goal.metric]
    elapsed = max((through - start).days + 1, 0)
    total = (end - start).days + 1
    projected = actual
    if actual is not None and k and k.fmt in ADDITIVE_FORMATS and elapsed:
        projected = actual / elapsed * total
    pct = (actual / goal.target * 100) if actual is not None and goal.target else None
    if projected is None:
        status = "no_data"
    elif goal.direction == "below":
        status = "on_track" if projected <= goal.target else "behind"
    else:
        status = "on_track" if projected >= goal.target else "behind"
    return {
        "id": goal.id, "metric": goal.metric, "label": k.label if k else goal.metric,
        "format": k.fmt if k else "number", "period": goal.period, "direction": goal.direction,
        "target": goal.target, "actual": actual, "projected": projected, "pct_of_target": pct,
        "period_start": start, "period_end": end, "days_elapsed": elapsed, "days_total": total, "status": status,
    }


def all_progress(db: Session, client: Client, today: date) -> list[dict]:
    goals = db.scalars(select(Goal).where(Goal.client_id == client.id).order_by(Goal.id)).all()
    return [goal_progress(db, client, g, today) for g in goals]
