from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from app.services.ask import AskError, run_sql, validate_sql
from app.services.sync import backfill


@pytest.mark.parametrize("sql", [
    "DROP TABLE daily_metrics",
    "SELECT * FROM users",
    "SELECT * FROM daily_metrics",
    "SELECT 1; DELETE FROM metrics",
    "SELECT pg_sleep(10) FROM metrics",
    "WITH metrics AS (SELECT * FROM users) SELECT * FROM metrics",
    "INSERT INTO metrics VALUES (1,2,3,4)",
])
def test_ask_rejects_unsafe_sql(sql):
    with pytest.raises(AskError):
        validate_sql(sql, "sqlite")


def test_ask_sql_is_scoped_to_one_client(db, client_factory):
    a = client_factory(sources=("stripe",), name="A")
    b = client_factory(sources=("stripe",), name="B")
    backfill(db, a, 5)
    backfill(db, b, 5)
    sql = validate_sql("SELECT COUNT(*) AS n FROM metrics", "sqlite")
    _, rows_a = run_sql(a.id, sql)
    _, rows_all = run_sql(-1, sql)
    assert rows_a[0][0] == 25 and rows_all[0][0] == 0


def test_api_end_to_end(db):
    from app.main import app

    api = TestClient(app)
    r = api.post("/api/auth/signup", json={"organization": "Agency", "email": "a@agency.example", "password": "password1"})
    assert r.status_code == 200
    h = {"Authorization": f"Bearer {r.json()['token']}"}
    c = api.post("/api/clients", headers=h, json={"name": "Shop", "timezone": "UTC", "currency": "USD",
                                                  "report_emails": ["o@shop.example"]}).json()
    cid = c["id"]
    assert api.put(f"/api/clients/{cid}/connections/stripe", headers=h,
                   json={"demo_mode": True, "credentials": {"api_key": "rk_test_x"}}).status_code == 200
    conns = api.get(f"/api/clients/{cid}/connections", headers=h).json()
    stripe = next(x for x in conns if x["source"] == "stripe")
    assert stripe["credentials_set"] == ["api_key"] and "rk_test_x" not in str(conns)  # secrets never returned
    assert api.post(f"/api/clients/{cid}/connections/stripe/test", headers=h).json()["ok"]
    assert api.post(f"/api/clients/{cid}/sync", headers=h, json={"days": 30}).status_code == 200

    end = date.today() - timedelta(days=1)
    q = f"start={end - timedelta(days=6)}&end={end}"
    s = api.get(f"/api/clients/{cid}/summary?{q}", headers=h).json()
    assert any(k["key"] == "revenue" and k["value"] > 0 for k in s["kpis"])
    ts = api.get(f"/api/clients/{cid}/timeseries?{q}", headers=h).json()
    assert len(ts) == 7
    assert api.get(f"/api/clients/{cid}/export.csv?{q}", headers=h).text.startswith("date,source,metric,value")
    rep = api.post(f"/api/clients/{cid}/reports", headers=h, json={}).json()
    assert rep["bullets"]
    assert api.get(f"/api/clients/{cid}/reports/{rep['id']}/pdf", headers=h).content.startswith(b"%PDF")
    assert api.post(f"/api/clients/{cid}/goals", headers=h, json={"metric": "revenue", "target": 1000}).status_code == 200

    # Viewer login sees only its own client and cannot change settings
    other = api.post("/api/clients", headers=h, json={"name": "Other"}).json()
    assert api.post("/api/org/users", headers=h, json={"email": "v@shop.example", "password": "password1",
                                                       "role": "viewer", "client_id": cid}).status_code == 200
    vt = api.post("/api/auth/login", json={"email": "v@shop.example", "password": "password1"}).json()["token"]
    vh = {"Authorization": f"Bearer {vt}"}
    assert [x["id"] for x in api.get("/api/clients", headers=vh).json()] == [cid]
    assert api.get(f"/api/clients/{other['id']}/summary", headers=vh).status_code == 404
    assert api.patch(f"/api/clients/{cid}", headers=vh, json={"name": "x"}).status_code == 403
    assert api.get("/api/clients", headers={"Authorization": "Bearer junk"}).status_code == 401
