import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["ENABLE_SCHEDULER"] = "false"
os.environ["ANTHROPIC_API_KEY"] = ""
os.environ["RESEND_API_KEY"] = ""


@pytest.fixture()
def db(tmp_path, monkeypatch):
    from app.config import get_settings
    from app import db as dbmod

    monkeypatch.setattr(get_settings(), "outbox_dir", str(tmp_path / "outbox"))
    dbmod.reset_engine(f"sqlite:///{tmp_path / 'test.db'}")
    dbmod.Base.metadata.drop_all(dbmod.engine)
    dbmod.init_db()
    s = dbmod.SessionLocal()
    yield s
    s.close()


@pytest.fixture()
def client_factory(db):
    from app.models import Client, Connection, Organization

    def make(sources=("stripe", "ga4", "meta_ads"), tz="UTC", name="Test Co", emails=("owner@test.example",)):
        org = Organization(name="Org")
        db.add(org)
        db.flush()
        c = Client(organization_id=org.id, name=name, timezone=tz, currency="USD", report_emails=list(emails))
        db.add(c)
        db.flush()
        for s in sources:
            db.add(Connection(client_id=c.id, source=s, demo_mode=True))
        db.commit()
        db.refresh(c)
        return c

    return make


@pytest.fixture(autouse=True)
def _reset_rate_limits():
    from app.services import ratelimit

    ratelimit.reset_all()
    yield
    ratelimit.reset_all()
