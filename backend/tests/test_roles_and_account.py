"""Permission matrix for every user type, plus account / team / password-reset flows."""
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

PW = "password1"


@pytest.fixture()
def world(db):
    """Agency A (admin + second admin + viewer on client 1) and a separate agency B."""
    from app.main import app

    api = TestClient(app)

    def signup(org, email):
        r = api.post("/api/auth/signup", json={"organization": org, "email": email, "password": PW})
        assert r.status_code == 200, r.text
        return {"Authorization": f"Bearer {r.json()['token']}"}

    def login(email, pw=PW):
        r = api.post("/api/auth/login", json={"email": email, "password": pw})
        assert r.status_code == 200, r.text
        return {"Authorization": f"Bearer {r.json()['token']}"}

    admin = signup("Agency A", "admin@a.example")
    c1 = api.post("/api/clients", headers=admin, json={"name": "Client One", "report_emails": ["o@one.example"]}).json()
    c2 = api.post("/api/clients", headers=admin, json={"name": "Client Two"}).json()
    for cid in (c1["id"], c2["id"]):
        api.put(f"/api/clients/{cid}/connections/stripe", headers=admin, json={"demo_mode": True})
        api.post(f"/api/clients/{cid}/sync", headers=admin, json={"days": 12})
    api.post(f"/api/clients/{c1['id']}/reports", headers=admin, json={})
    api.patch(f"/api/clients/{c1['id']}", headers=admin, json={"alert_threshold_pct": 0.5})
    api.post(f"/api/clients/{c1['id']}/alerts/check", headers=admin, json={})
    r = api.post("/api/org/users", headers=admin, json={"email": "viewer@one.example", "password": PW,
                                                         "role": "viewer", "client_id": c1["id"]})
    viewer_id = r.json()["id"]
    viewer = login("viewer@one.example")
    other = signup("Agency B", "admin@b.example")
    return {"api": api, "admin": admin, "viewer": viewer, "other": other, "anon": {},
            "c1": c1["id"], "c2": c2["id"], "viewer_id": viewer_id, "login": login}


# (method, path, body) — {c1} is the viewer's own client, {c2} another client of the same agency.
READ = [
    ("GET", "/api/clients/{c1}", None),
    ("GET", "/api/clients/{c1}/summary", None),
    ("GET", "/api/clients/{c1}/timeseries", None),
    ("GET", "/api/clients/{c1}/by-source", None),
    ("GET", "/api/clients/{c1}/export.csv", None),
    ("GET", "/api/clients/{c1}/reports", None),
    ("GET", "/api/clients/{c1}/alerts", None),
    ("GET", "/api/clients/{c1}/goals", None),
    ("GET", "/api/clients/{c1}/sync-runs", None),
    ("GET", "/api/clients/{c1}/connections", None),
    ("GET", "/api/clients/{c1}/ask/history", None),
]
ADMIN_ONLY = [
    ("PATCH", "/api/clients/{c1}", {"name": "Renamed"}),
    ("PUT", "/api/clients/{c1}/connections/ga4", {"demo_mode": True}),
    ("POST", "/api/clients/{c1}/connections/stripe/test", None),
    ("POST", "/api/clients/{c1}/sync", {"days": 1}),
    ("POST", "/api/clients/{c1}/reports", {}),
    ("POST", "/api/clients/{c1}/alerts/check", {}),
    ("POST", "/api/clients/{c1}/goals", {"metric": "revenue", "target": 100}),
    ("GET", "/api/clients/{c1}/slack-webhook", None),
    ("POST", "/api/clients", {"name": "New"}),
    ("GET", "/api/clients/archived", None),
    ("GET", "/api/overview", None),
    ("GET", "/api/org/users", None),
    ("POST", "/api/org/users", {"email": "n@x.example", "password": PW, "role": "admin"}),
    ("PATCH", "/api/org", {"brand_color": "#112233"}),
]


def call(w, who, method, path, body):
    path = path.format(c1=w["c1"], c2=w["c2"])
    if body and "email" in body:  # unique email per caller so creates don't collide
        body = {**body, "email": f"{who}-{body['email']}"}
    return w["api"].request(method, path, headers=w[who], json=body)


@pytest.mark.parametrize("method,path,body", READ)
def test_read_endpoints_by_role(world, method, path, body):
    assert call(world, "admin", method, path, body).status_code == 200
    assert call(world, "viewer", method, path, body).status_code == 200            # own client
    assert call(world, "viewer", method, path.replace("{c1}", "{c2}"), body).status_code == 404  # sibling client
    assert call(world, "other", method, path, body).status_code == 404             # other agency
    assert call(world, "anon", method, path, body).status_code == 401


@pytest.mark.parametrize("method,path,body", ADMIN_ONLY)
def test_admin_only_endpoints_by_role(world, method, path, body):
    assert call(world, "viewer", method, path, body).status_code == 403
    assert call(world, "anon", method, path, body).status_code == 401
    other = call(world, "other", method, path, body).status_code
    assert other in (200, 404)  # org-level routes act on B's own org; client routes are hidden
    if "{c1}" in path:
        assert other == 404
    assert call(world, "admin", method, path, body).status_code == 200


def test_viewer_cannot_dismiss_alerts_but_admin_can(world):
    api, c1 = world["api"], world["c1"]
    alerts = api.get(f"/api/clients/{c1}/alerts", headers=world["admin"]).json()
    assert alerts, "a 0.5% threshold on demo data must produce alerts"
    aid = alerts[0]["id"]
    assert api.post(f"/api/clients/{c1}/alerts/{aid}/ack", headers=world["viewer"]).status_code == 403
    assert api.post(f"/api/clients/{c1}/alerts/{aid}/ack", headers=world["admin"]).status_code == 200


def test_viewer_sees_only_own_client_and_reports(world):
    api = world["api"]
    assert [c["id"] for c in api.get("/api/clients", headers=world["viewer"]).json()] == [world["c1"]]
    reports = api.get(f"/api/clients/{world['c1']}/reports", headers=world["viewer"]).json()
    rid = reports[0]["id"]
    assert api.get(f"/api/clients/{world['c1']}/reports/{rid}/pdf", headers=world["viewer"]).content.startswith(b"%PDF")
    assert api.get(f"/api/clients/{world['c2']}/reports/{rid}", headers=world["viewer"]).status_code == 404
    assert api.post(f"/api/clients/{world['c1']}/reports/{rid}/send", headers=world["viewer"], json={}).status_code == 403


def test_overview_lists_every_client_with_kpis(world):
    data = world["api"].get("/api/overview?days=7", headers=world["admin"]).json()
    names = [c["name"] for c in data["clients"]]
    assert names == ["Client One", "Client Two"]
    assert data["clients"][0]["kpis"]["revenue"]["value"] > 0
    assert data["clients"][0]["health"] == "ok"
    assert world["api"].get("/api/overview", headers=world["other"]).json()["clients"] == []


def test_archive_and_restore_client(world):
    api, admin, c2 = world["api"], world["admin"], world["c2"]
    assert api.delete(f"/api/clients/{c2}", headers=admin).status_code == 200
    assert api.get(f"/api/clients/{c2}/summary", headers=admin).status_code == 404
    assert [c["id"] for c in api.get("/api/clients/archived", headers=admin).json()] == [c2]
    assert api.post(f"/api/clients/{c2}/restore", headers=world["other"]).status_code == 404
    assert api.post(f"/api/clients/{c2}/restore", headers=admin).status_code == 200
    assert api.get(f"/api/clients/{c2}/summary", headers=admin).status_code == 200


def test_profile_and_password_change(world):
    api, viewer = world["api"], world["viewer"]
    assert api.patch("/api/auth/me", headers=viewer, json={"name": "Vee"}).json()["name"] == "Vee"
    assert api.post("/api/auth/password", headers=viewer,
                    json={"current_password": "wrong", "new_password": "newpass123"}).status_code == 400
    assert api.post("/api/auth/password", headers=viewer,
                    json={"current_password": PW, "new_password": "short"}).status_code == 422
    assert api.post("/api/auth/password", headers=viewer,
                    json={"current_password": PW, "new_password": "newpass123"}).status_code == 200
    world["login"]("viewer@one.example", "newpass123")


def test_team_management_rules(world):
    api, admin, vid = world["api"], world["admin"], world["viewer_id"]
    me = api.get("/api/auth/me", headers=admin).json()
    # Can't lock yourself out, and the org always keeps one active admin.
    assert api.patch(f"/api/org/users/{me['id']}", headers=admin, json={"is_active": False}).status_code == 400
    assert api.patch(f"/api/org/users/{me['id']}", headers=admin, json={"role": "viewer", "client_id": world["c1"]}).status_code == 400
    # Deactivate the viewer → their token and login stop working.
    assert api.patch(f"/api/org/users/{vid}", headers=admin, json={"is_active": False}).status_code == 200
    assert api.get("/api/clients", headers=world["viewer"]).status_code == 401
    r = api.post("/api/auth/login", json={"email": "viewer@one.example", "password": PW})
    assert r.status_code == 403
    # Reactivate with a reset password, and move them to the other client.
    assert api.patch(f"/api/org/users/{vid}", headers=admin,
                     json={"is_active": True, "password": "reset1234", "client_id": world["c2"]}).status_code == 200
    vh = world["login"]("viewer@one.example", "reset1234")
    assert [c["id"] for c in api.get("/api/clients", headers=vh).json()] == [world["c2"]]
    # Viewer must be linked to a client of the same agency.
    assert api.patch(f"/api/org/users/{vid}", headers=world["other"], json={"name": "x"}).status_code == 404
    assert api.post("/api/org/users", headers=admin, json={"email": "z@x.example", "password": PW,
                                                           "role": "viewer"}).status_code == 400


def test_forgot_and_reset_password(world, tmp_path):
    from app.config import get_settings

    api = world["api"]
    # Unknown emails get the same answer (no account enumeration) and no email.
    r = api.post("/api/auth/forgot-password", json={"email": "nobody@x.example"})
    assert r.status_code == 200
    outbox = Path(get_settings().outbox_dir)
    before = set(outbox.glob("*.html")) if outbox.exists() else set()
    assert api.post("/api/auth/forgot-password", json={"email": "viewer@one.example"}).status_code == 200
    new = [p for p in outbox.glob("*.html") if p not in before]
    assert len(new) == 1
    token = re.search(r"reset-password\?token=([\w-]+)", new[0].read_text(encoding="utf-8")).group(1)
    assert api.post("/api/auth/reset-password", json={"token": "x" * 20, "new_password": "brandnew1"}).status_code == 400
    r = api.post("/api/auth/reset-password", json={"token": token, "new_password": "brandnew1"})
    assert r.status_code == 200 and r.json()["token"]
    world["login"]("viewer@one.example", "brandnew1")
    # Single use.
    assert api.post("/api/auth/reset-password", json={"token": token, "new_password": "another12"}).status_code == 400


def test_login_is_rate_limited(world):
    api = world["api"]
    codes = [api.post("/api/auth/login", json={"email": "admin@a.example", "password": "bad"}).status_code
             for _ in range(11)]
    assert codes[:10] == [401] * 10 and codes[10] == 429
    # Even the right password is refused while locked.
    assert api.post("/api/auth/login", json={"email": "admin@a.example", "password": PW}).status_code == 429


def test_public_meta_and_security_headers(world):
    r = world["api"].get("/api/meta/public")
    assert r.status_code == 200 and r.json() == {"demo": False, "ai": False}
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-frame-options"] == "DENY"
