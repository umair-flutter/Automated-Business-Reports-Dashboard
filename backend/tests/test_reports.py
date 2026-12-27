from datetime import date, timedelta

from app.connectors import MetricValue
from app.services import anomaly, report
from app.services.report import build_facts, generate_bullets, template_bullets, validate_numbers
from app.services.sync import backfill, upsert_metrics


def _facts(db, client_factory):
    c = client_factory(sources=("stripe", "ga4", "meta_ads", "google_ads"))
    backfill(db, c, 21)
    start, end = report.last_full_week(date.today())
    return c, build_facts(db, c, start, end)


def test_validation_rejects_invented_numbers(db, client_factory):
    _, facts = _facts(db, client_factory)
    rev = next(k for k in facts["kpis"] if k["key"] == "revenue")
    ok = [f"Revenue reached {rev['this_week']} ({rev['change']})."]
    assert validate_numbers(ok, facts) == []
    bad = ["Revenue grew 987654.32% thanks to a 4321 visitor surge."]
    assert set(validate_numbers(bad, facts)) == {"987654.32", "4321"}


def test_template_summary_only_uses_fact_numbers(db, client_factory):
    _, facts = _facts(db, client_factory)
    bullets = template_bullets(facts)
    assert 3 <= len(bullets) <= 5
    assert validate_numbers(bullets, facts) == []


def test_ai_output_with_bad_numbers_falls_back(db, client_factory, monkeypatch):
    _, facts = _facts(db, client_factory)
    monkeypatch.setattr(report.llm, "ai_enabled", lambda: True)
    monkeypatch.setattr(report.llm, "complete", lambda *a, **k: "- Revenue up 999.9%\n- a\n- b\n- c\n- d")
    bullets, by, notes = generate_bullets(facts)
    assert by == "template" and "unsupported numbers" in notes
    assert validate_numbers(bullets, facts) == []


def test_ai_output_with_valid_numbers_is_kept(db, client_factory, monkeypatch):
    _, facts = _facts(db, client_factory)
    rev = next(k for k in facts["kpis"] if k["key"] == "revenue")
    text = "\n".join(f"- Revenue was {rev['this_week']}, {rev['change']} vs last week." for _ in range(5))
    monkeypatch.setattr(report.llm, "ai_enabled", lambda: True)
    monkeypatch.setattr(report.llm, "complete", lambda *a, **k: text)
    bullets, by, _ = generate_bullets(facts)
    assert by != "template" and len(bullets) == 5


def test_weekly_pdf_and_email_render(db, client_factory):
    from app.services import render
    from app.services.jobs import weekly

    c, _ = _facts(db, client_factory)
    r = weekly(db, c, send=True)
    assert r.emailed_at is not None
    pdf = render.weekly_pdf(db, c.organization, c, r)
    assert pdf.startswith(b"%PDF")


def test_anomaly_detected_vs_7_day_average(db, client_factory):
    c = client_factory(sources=())
    day = date(2026, 11, 20)
    for i in range(1, 8):
        upsert_metrics(db, c.id, day - timedelta(days=i), "stripe", [MetricValue("revenue", 1000), MetricValue("orders", 20)])
    upsert_metrics(db, c.id, day, "stripe", [MetricValue("revenue", 1500), MetricValue("orders", 21)])
    db.commit()
    alerts = anomaly.run_anomaly_check(db, c, day)
    keys = {(a.source, a.metric) for a in alerts}
    assert ("all", "revenue") in keys
    assert ("stripe", "revenue") not in keys  # single store source: no duplicate alert
    assert ("all", "orders") not in keys  # +5% is normal
    assert anomaly.run_anomaly_check(db, c, day) == []  # deduplicated


def test_anomaly_flags_data_that_stopped_arriving(db, client_factory):
    c = client_factory(sources=())
    day = date(2026, 11, 20)
    for i in range(1, 8):
        upsert_metrics(db, c.id, day - timedelta(days=i), "stripe", [MetricValue("revenue", 1000)])
        upsert_metrics(db, c.id, day - timedelta(days=i), "shopify", [MetricValue("revenue", 500)])
    upsert_metrics(db, c.id, day, "stripe", [MetricValue("revenue", 1000)])  # shopify went silent
    db.commit()
    found = {(f["source"], f["metric"]): f["pct_change"] for f in anomaly.detect(db, c, day)}
    assert found[("shopify", "revenue")] == -100
