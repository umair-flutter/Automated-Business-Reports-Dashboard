"""Command line tools.

  python -m app.cli init-db
  python -m app.cli seed-demo                      # demo agency, 2 clients, 90 days of data
  python -m app.cli create-admin --email a@b.com --password secret123 --org "My Agency"
  python -m app.cli backfill --client 1 --days 90 [--sources stripe,ga4]
  python -m app.cli sync --client 1                # nightly job now (lookback window + anomaly check)
  python -m app.cli weekly --client 1 [--send] [--regenerate]
  python -m app.cli anomalies --client 1 [--day 2026-11-30]
  python -m app.cli tick                           # run the scheduler tick once
"""
import argparse
import json
from datetime import date, timedelta

from sqlalchemy import select

from app.db import init_db, session_scope
from app.models import Client, Connection, Goal, Organization, User
from app.security import hash_password


def _client(db, cid: int) -> Client:
    c = db.get(Client, cid)
    if not c:
        raise SystemExit(f"Client {cid} not found")
    return c


def seed_demo(db) -> dict:
    from app.services.anomaly import run_anomaly_check
    from app.services.report import create_weekly_report, last_full_week
    from app.services.sync import backfill, client_today

    if db.scalar(select(User.id).where(User.email == "admin@demo.agency")):
        return {"status": "already seeded", "login": "admin@demo.agency / demo12345"}
    org = Organization(name="Demo Agency", brand_color="#4f46e5", report_footer="Prepared by Demo Agency · demo.agency")
    db.add(org)
    db.flush()
    db.add(User(organization_id=org.id, email="admin@demo.agency", name="Agency Admin",
                password_hash=hash_password("demo12345"), role="admin"))
    specs = [
        ("Acme Outdoor Co.", "America/New_York", "USD", ["stripe", "ga4", "meta_ads", "google_ads"]),
        ("Bloom Skincare", "Europe/London", "GBP", ["shopify", "ga4", "meta_ads"]),
    ]
    out = {}
    ids = []
    for name, tz, cur, sources in specs:
        c = Client(organization_id=org.id, name=name, timezone=tz, currency=cur,
                   report_emails=[f"owner@{name.split()[0].lower()}.example"], alert_threshold_pct=30)
        db.add(c)
        db.flush()
        for s in sources:
            db.add(Connection(client_id=c.id, source=s, demo_mode=True, enabled=True))
        db.add(Goal(client_id=c.id, metric="revenue", target=95000 if cur == "USD" else 60000, period="month"))
        db.add(Goal(client_id=c.id, metric="roas", target=3.0, period="month"))
        db.commit()
        db.refresh(c)
        ids.append(c.id)
        out[name] = backfill(db, c, 90)
        today = client_today(c)
        for i in range(14, 0, -1):  # populate the alerts feed
            run_anomaly_check(db, c, today - timedelta(days=i), notify=False)
        create_weekly_report(db, c, *last_full_week(today))
    db.add(User(organization_id=org.id, email="client@acme.example", name="Acme Owner",
                password_hash=hash_password("demo12345"), role="viewer", client_id=ids[0]))
    db.commit()
    return {"status": "seeded", "login": "admin@demo.agency / demo12345",
            "client_login": "client@acme.example / demo12345", "backfill": out}


def main() -> None:
    p = argparse.ArgumentParser(prog="app.cli")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init-db")
    sub.add_parser("seed-demo")
    sub.add_parser("tick")
    a = sub.add_parser("create-admin")
    a.add_argument("--email", required=True)
    a.add_argument("--password", required=True)
    a.add_argument("--org", required=True)
    for name in ("backfill", "sync", "weekly", "anomalies"):
        sp = sub.add_parser(name)
        sp.add_argument("--client", type=int, required=True)
        if name == "backfill":
            sp.add_argument("--days", type=int, default=90)
            sp.add_argument("--sources")
        if name == "weekly":
            sp.add_argument("--send", action="store_true")
            sp.add_argument("--regenerate", action="store_true")
        if name == "anomalies":
            sp.add_argument("--day", type=date.fromisoformat)
    args = p.parse_args()

    init_db()
    with session_scope() as db:
        if args.cmd == "init-db":
            result = {"ok": True}
        elif args.cmd == "seed-demo":
            result = seed_demo(db)
        elif args.cmd == "tick":
            from app.services.jobs import tick
            result = tick(db)
        elif args.cmd == "create-admin":
            org = Organization(name=args.org)
            db.add(org)
            db.flush()
            db.add(User(organization_id=org.id, email=args.email.lower(), password_hash=hash_password(args.password),
                        role="admin"))
            result = {"ok": True}
        elif args.cmd == "backfill":
            from app.services.sync import backfill
            result = backfill(db, _client(db, args.client), args.days,
                              args.sources.split(",") if args.sources else None)
        elif args.cmd == "sync":
            from app.services.jobs import nightly
            result = nightly(db, _client(db, args.client), trigger="manual")
        elif args.cmd == "weekly":
            from app.services.jobs import send_weekly
            from app.services.report import create_weekly_report, last_full_week
            from app.services.sync import client_today
            c = _client(db, args.client)
            r = create_weekly_report(db, c, *last_full_week(client_today(c)), regenerate=args.regenerate)
            result = {"period": [str(r.period_start), str(r.period_end)], "by": r.generated_by,
                      "bullets": r.bullets, "notes": r.validation_notes}
            if args.send:
                result["sent"] = send_weekly(db, c, r)
        elif args.cmd == "anomalies":
            from app.services.anomaly import run_anomaly_check
            from app.services.sync import client_today
            c = _client(db, args.client)
            day = args.day or client_today(c) - timedelta(days=1)
            result = [a.message for a in run_anomaly_check(db, c, day)]
        print(json.dumps(result, indent=2, default=str))


if __name__ == "__main__":
    main()
