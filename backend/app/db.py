"""Database engine, session factory and schema bootstrap.

Works on Postgres (Supabase) and SQLite (local dev / tests).
"""
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings


class Base(DeclarativeBase):
    pass


def _make_engine(url: str) -> Engine:
    if url.startswith("postgres://"):  # Supabase/Heroku style URL
        url = url.replace("postgres://", "postgresql+psycopg://", 1)
    elif url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+psycopg://", 1)
    kwargs: dict = {"pool_pre_ping": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    eng = create_engine(url, **kwargs)
    if url.startswith("sqlite"):
        @event.listens_for(eng, "connect")
        def _fk_on(dbapi_conn, _):  # noqa: ANN001
            dbapi_conn.execute("PRAGMA foreign_keys=ON")
    return eng


engine = _make_engine(get_settings().database_url)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def reset_engine(url: str) -> None:
    """Point the app at another database (used by tests)."""
    global engine
    engine = _make_engine(url)
    SessionLocal.configure(bind=engine)


def is_postgres() -> bool:
    return engine.dialect.name == "postgresql"


@contextmanager
def session_scope() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def get_db() -> Iterator[Session]:
    """FastAPI dependency."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# Portable views. Postgres-only views (week-over-week) live in sql/schema.sql.
VIEWS = {
    "v_daily_totals": """
        CREATE VIEW v_daily_totals AS
        SELECT client_id, date, metric, SUM(value) AS value
        FROM daily_metrics
        GROUP BY client_id, date, metric
    """,
}

PG_VIEWS = {
    "v_weekly_metrics": """
        CREATE OR REPLACE VIEW v_weekly_metrics AS
        SELECT client_id, date_trunc('week', date)::date AS week_start, source, metric, SUM(value) AS value
        FROM daily_metrics
        GROUP BY client_id, date_trunc('week', date), source, metric
    """,
    "v_wow_change": """
        CREATE OR REPLACE VIEW v_wow_change AS
        SELECT cur.client_id, cur.week_start, cur.source, cur.metric,
               cur.value AS this_week, prev.value AS last_week,
               CASE WHEN prev.value IS NULL OR prev.value = 0 THEN NULL
                    ELSE ROUND(((cur.value - prev.value) / prev.value * 100)::numeric, 2) END AS pct_change
        FROM v_weekly_metrics cur
        LEFT JOIN v_weekly_metrics prev
          ON prev.client_id = cur.client_id AND prev.source = cur.source AND prev.metric = cur.metric
         AND prev.week_start = cur.week_start - INTERVAL '7 days'
    """,
}


def init_db() -> None:
    from app import models  # noqa: F401  (register tables)

    Base.metadata.create_all(engine)
    with engine.begin() as conn:
        for name, ddl in VIEWS.items():
            if engine.dialect.name == "postgresql":
                conn.execute(text(ddl.replace("CREATE VIEW", "CREATE OR REPLACE VIEW")))
            else:
                conn.execute(text(f"DROP VIEW IF EXISTS {name}"))
                conn.execute(text(ddl))
        if engine.dialect.name == "postgresql":
            for ddl in PG_VIEWS.values():
                conn.execute(text(ddl))
