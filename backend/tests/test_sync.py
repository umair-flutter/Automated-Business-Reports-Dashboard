from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import func, select

from app.connectors import ConnectorError
from app.models import Alert, DailyMetric, SyncRun
from app.services import metrics
from app.services.sync import backfill, sync_client


def test_resync_does_not_double_numbers(db, client_factory):
    c = client_factory()
    day = date(2026, 11, 20)
    sync_client(db, c, [day])
    before_rows = db.scalar(select(func.count(DailyMetric.id)))
    before = metrics.period_totals(db, c.id, day, day)
    sync_client(db, c, [day])
    sync_client(db, c, [day])
    assert db.scalar(select(func.count(DailyMetric.id))) == before_rows
    assert metrics.period_totals(db, c.id, day, day) == before


def test_broken_connector_alerts_and_others_keep_working(db, client_factory, monkeypatch, tmp_path):
    c = client_factory(sources=("stripe", "ga4", "meta_ads"))
    from app.services import sync as sync_mod

    real = sync_mod.fetch_one

    def flaky(client, conn, day):
        if conn.source == "ga4":
            raise ConnectorError("invalid credentials")
        return real(client, conn, day)

    monkeypatch.setattr(sync_mod, "fetch_one", flaky)
    day = date(2026, 11, 20)
    runs = sync_client(db, c, [day])
    status = {r.source: r.status for r in runs}
    assert status == {"stripe": "success", "ga4": "failed", "meta_ads": "success"}
    assert metrics.period_totals(db, c.id, day, day).get("revenue", 0) > 0  # stripe data landed
    alert = db.scalar(select(Alert).where(Alert.kind == "connector_error"))
    assert alert and alert.source == "ga4" and alert.notified
    assert list(Path(tmp_path / "outbox").glob("*ga4-connector-failed*.html"))
    # Same failure again the same day: no duplicate alert.
    sync_client(db, c, [day])
    assert db.scalar(select(func.count(Alert.id)).where(Alert.kind == "connector_error")) == 1


def test_backfill_covers_requested_days(db, client_factory):
    c = client_factory(sources=("stripe",))
    res = backfill(db, c, 30)
    assert res["runs"] == 30 and res["failed"] == 0
    assert db.scalar(select(func.count(func.distinct(DailyMetric.date)))) == 30
    assert db.scalar(select(func.count(SyncRun.id))) == 30


def test_kpis_are_ratios_of_sums_not_average_of_ratios(db, client_factory):
    from app.connectors import MetricValue
    from app.services.sync import upsert_metrics

    c = client_factory(sources=())
    d1, d2 = date(2026, 1, 1), date(2026, 1, 2)
    upsert_metrics(db, c.id, d1, "stripe", [MetricValue("revenue", 100), MetricValue("orders", 1)])
    upsert_metrics(db, c.id, d1, "meta_ads", [MetricValue("ad_spend", 10)])
    upsert_metrics(db, c.id, d2, "stripe", [MetricValue("revenue", 100), MetricValue("orders", 1)])
    upsert_metrics(db, c.id, d2, "meta_ads", [MetricValue("ad_spend", 90)])
    db.commit()
    k = metrics.compute_kpis(metrics.period_totals(db, c.id, d1, d2))
    assert k["roas"] == 2.0  # 200 / 100, not mean(10, 1.11)
    assert k["aov"] == 100


def test_tick_runs_nightly_once_per_day(db, client_factory):
    from app.services.jobs import tick

    c = client_factory(sources=("stripe",), tz="UTC")
    now = datetime(2026, 11, 25, 3, 5, tzinfo=timezone.utc)  # Wednesday 03:05 UTC
    assert tick(db, now) == [f"nightly:{c.id}"]
    assert tick(db, now + timedelta(hours=1)) == []
    # Monday 08:05 → nightly + weekly
    monday = datetime(2026, 11, 30, 8, 5, tzinfo=timezone.utc)
    assert tick(db, monday) == [f"nightly:{c.id}", f"weekly:{c.id}"]


def test_nightly_catches_up_missed_days_after_downtime(db, client_factory):
    """If the server slept for 10 days, the next nightly run fills every missed day, not just the last 3."""
    from datetime import timedelta

    from sqlalchemy import func, select

    from app.models import DailyMetric
    from app.services.jobs import nightly
    from app.services.sync import client_today, sync_client

    c = client_factory(sources=("stripe",))
    today = client_today(c)
    sync_client(db, c, [today - timedelta(days=12)], trigger="backfill")
    nightly(db, c, trigger="manual")
    dates = set(db.scalars(select(DailyMetric.date).where(DailyMetric.client_id == c.id).distinct()))
    expected = {today - timedelta(days=i) for i in range(1, 13)}
    assert expected <= dates


def test_non_fernet_encryption_key_still_works(monkeypatch):
    from app.config import get_settings
    from app.security import decrypt_json, encrypt_json

    monkeypatch.setattr(get_settings(), "encryption_key", "some-random-host-generated-secret+/=")
    assert decrypt_json(encrypt_json({"k": "v"})) == {"k": "v"}
