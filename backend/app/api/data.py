"""Dashboard data, reports, alerts, goals and 'ask your data'."""
import csv
import io
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse, Response, StreamingResponse
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import accessible_client, admin_client, current_user, date_range, source_filter
from app.db import get_db
from app.models import Alert, AskLog, Client, Goal, Report, User
from app.services import anomaly, ask as ask_svc, goals as goals_svc, llm, metrics, ratelimit, render
from app.services.jobs import send_weekly
from app.services.report import create_weekly_report, last_full_week, week_bounds
from app.services.sync import client_today

router = APIRouter(prefix="/api/clients/{client_id}", tags=["data"])
ASK_LIMIT_PER_HOUR = 30


# ----------------------------------------------------------------- metrics
@router.get("/summary")
def summary(client: Client = Depends(accessible_client), rng=Depends(date_range),
            sources=Depends(source_filter), db: Session = Depends(get_db)):
    return {**metrics.summary(db, client.id, *rng, sources), "currency": client.currency}


@router.get("/timeseries")
def timeseries(client: Client = Depends(accessible_client), rng=Depends(date_range),
               sources=Depends(source_filter), db: Session = Depends(get_db)):
    return metrics.timeseries(db, client.id, *rng, sources)


@router.get("/by-source")
def by_source(client: Client = Depends(accessible_client), rng=Depends(date_range), db: Session = Depends(get_db)):
    return metrics.by_source(db, client.id, *rng)


@router.get("/export.csv")
def export_csv(client: Client = Depends(accessible_client), rng=Depends(date_range),
               sources=Depends(source_filter), db: Session = Depends(get_db)):
    rows = sorted(metrics.load_rows(db, client.id, *rng, sources))
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["date", "source", "metric", "value"])
    w.writerows([[d.isoformat(), s, m, v] for d, s, m, v in rows])
    name = f"{client.name}-{rng[0]}-{rng[1]}.csv".replace(" ", "_")
    return Response(buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


# ----------------------------------------------------------------- reports
def _report_out(r: Report, full: bool = False) -> dict:
    out = {"id": r.id, "period_start": r.period_start, "period_end": r.period_end, "bullets": r.bullets,
           "generated_by": r.generated_by, "emailed_at": r.emailed_at, "created_at": r.created_at,
           "validation_notes": r.validation_notes}
    if full:
        out["facts"] = r.facts
    return out


def _get_report(db: Session, client: Client, report_id: int) -> Report:
    r = db.get(Report, report_id)
    if not r or r.client_id != client.id:
        raise HTTPException(404, "Report not found")
    return r


@router.get("/reports")
def list_reports(client: Client = Depends(accessible_client), db: Session = Depends(get_db)):
    rs = db.scalars(select(Report).where(Report.client_id == client.id).order_by(Report.period_start.desc())).all()
    return [_report_out(r) for r in rs]


class GenerateIn(BaseModel):
    week_of: date | None = None  # any date inside the week; default = last full week
    regenerate: bool = False


@router.post("/reports")
def generate_report(body: GenerateIn, client: Client = Depends(admin_client), db: Session = Depends(get_db)):
    start, end = week_bounds(body.week_of) if body.week_of else last_full_week(client_today(client))
    r = create_weekly_report(db, client, start, end, regenerate=body.regenerate)
    return _report_out(r, full=True)


@router.get("/reports/{report_id}")
def get_report(report_id: int, client: Client = Depends(accessible_client), db: Session = Depends(get_db)):
    return _report_out(_get_report(db, client, report_id), full=True)


@router.get("/reports/{report_id}/pdf")
def report_pdf(report_id: int, client: Client = Depends(accessible_client), db: Session = Depends(get_db)):
    r = _get_report(db, client, report_id)
    pdf = render.weekly_pdf(db, client.organization, client, r)
    name = f"{client.name}-weekly-{r.period_start}.pdf".replace(" ", "_")
    return StreamingResponse(io.BytesIO(pdf), media_type="application/pdf",
                             headers={"Content-Disposition": f'inline; filename="{name}"'})


@router.get("/reports/{report_id}/email-preview", response_class=HTMLResponse)
def report_preview(report_id: int, client: Client = Depends(accessible_client), db: Session = Depends(get_db)):
    import base64

    r = _get_report(db, client, report_id)
    html = render.weekly_email_html(client.organization, client, r)
    png = render.weekly_chart_png(db, client, r.period_start, r.period_end, client.organization.brand_color)
    return html.replace("cid:chart", "data:image/png;base64," + base64.b64encode(png).decode())


class SendIn(BaseModel):
    to: list[EmailStr] | None = None  # override recipients, e.g. send a test to yourself


@router.post("/reports/{report_id}/send")
def send_report(report_id: int, body: SendIn, client: Client = Depends(admin_client), db: Session = Depends(get_db)):
    r = _get_report(db, client, report_id)
    if not (body.to or client.report_emails):
        raise HTTPException(400, "No recipients — add report emails in client settings")
    return {"result": send_weekly(db, client, r, to=body.to)}


# ----------------------------------------------------------------- alerts
@router.get("/alerts")
def list_alerts(client: Client = Depends(accessible_client), db: Session = Depends(get_db),
                include_acknowledged: bool = False, limit: int = 100):
    q = select(Alert).where(Alert.client_id == client.id)
    if not include_acknowledged:
        q = q.where(Alert.acknowledged.is_(False))
    rows = db.scalars(q.order_by(Alert.date.desc(), Alert.id.desc()).limit(min(limit, 500))).all()
    return [{"id": a.id, "kind": a.kind, "date": a.date, "source": a.source, "metric": a.metric, "value": a.value,
             "baseline": a.baseline, "pct_change": a.pct_change, "message": a.message,
             "acknowledged": a.acknowledged, "created_at": a.created_at} for a in rows]


@router.post("/alerts/{alert_id}/ack")
def ack_alert(alert_id: int, client: Client = Depends(admin_client), db: Session = Depends(get_db)):
    """Admins only: client logins are read-only, and dismissing hides the alert for the agency too."""
    a = db.get(Alert, alert_id)
    if not a or a.client_id != client.id:
        raise HTTPException(404, "Alert not found")
    a.acknowledged = True
    db.commit()
    return {"ok": True}


class CheckIn(BaseModel):
    day: date | None = None


@router.post("/alerts/check")
def run_check(body: CheckIn, client: Client = Depends(admin_client), db: Session = Depends(get_db)):
    day = body.day or client_today(client) - timedelta(days=1)
    created = anomaly.run_anomaly_check(db, client, day)
    return {"day": day, "new_alerts": len(created)}


# ----------------------------------------------------------------- goals
@router.get("/goals")
def list_goals(client: Client = Depends(accessible_client), db: Session = Depends(get_db)):
    return goals_svc.all_progress(db, client, client_today(client))


class GoalIn(BaseModel):
    metric: str
    target: float = Field(gt=0)
    period: str = Field("month", pattern="^(week|month|quarter)$")
    direction: str = Field("above", pattern="^(above|below)$")


@router.post("/goals")
def create_goal(body: GoalIn, client: Client = Depends(admin_client), db: Session = Depends(get_db)):
    if body.metric not in metrics.KPIS:
        raise HTTPException(400, f"Unknown metric. Choose one of: {', '.join(metrics.KPIS)}")
    g = Goal(client_id=client.id, **body.model_dump())
    db.add(g)
    db.commit()
    return goals_svc.goal_progress(db, client, g, client_today(client))


@router.delete("/goals/{goal_id}")
def delete_goal(goal_id: int, client: Client = Depends(admin_client), db: Session = Depends(get_db)):
    g = db.get(Goal, goal_id)
    if not g or g.client_id != client.id:
        raise HTTPException(404, "Goal not found")
    db.delete(g)
    db.commit()
    return {"ok": True}


# ----------------------------------------------------------------- ask your data
class AskIn(BaseModel):
    question: str = Field(min_length=3, max_length=500)


@router.post("/ask")
def ask(body: AskIn, client: Client = Depends(accessible_client), user: User = Depends(current_user),
        db: Session = Depends(get_db)):
    # Each question costs an AI call: cap it per user.
    ratelimit.check(f"ask:{user.id}", ASK_LIMIT_PER_HOUR, 3600)
    try:
        return ask_svc.ask(db, client, body.question, user.id)
    except ask_svc.AskError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get("/ask/history")
def ask_history(client: Client = Depends(accessible_client), db: Session = Depends(get_db)):
    rows = db.scalars(select(AskLog).where(AskLog.client_id == client.id).order_by(AskLog.id.desc()).limit(30)).all()
    return [{"id": r.id, "question": r.question, "sql": r.sql, "answer": r.answer, "error": r.error,
             "created_at": r.created_at} for r in rows]


@router.get("/ai-status")
def ai_status(client: Client = Depends(accessible_client)):
    return {"enabled": llm.ai_enabled()}
