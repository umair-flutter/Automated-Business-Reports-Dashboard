"""FastAPI application entry point."""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.api import auth, clients, data, overview
from app.config import get_settings
from app import db as dbmod
from app.db import init_db
from app.services import llm
from app.services.metrics import KPIS

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


log = logging.getLogger("app")


def _seed_demo_background() -> None:
    """Runs once per boot; seed_demo() is a no-op when the demo agency already exists."""
    from app.cli import seed_demo
    from app.db import session_scope

    try:
        with session_scope() as db:
            result = seed_demo(db)
        log.info("Demo seed: %s", result.get("status"))
    except Exception:
        log.exception("Demo seed failed")


@asynccontextmanager
async def lifespan(_: FastAPI):
    s = get_settings()
    if s.jwt_secret in ("", "change-me-in-production"):
        log.warning("JWT_SECRET is the default value — set a long random secret before going live")
    if not s.encryption_key:
        log.warning("ENCRYPTION_KEY is empty — connector secrets use a key derived from JWT_SECRET")
    init_db()
    if s.seed_demo_on_start:
        import threading

        threading.Thread(target=_seed_demo_background, daemon=True, name="seed-demo").start()
    if get_settings().enable_scheduler:
        from app.scheduler import start_scheduler, stop_scheduler

        start_scheduler()
        yield
        stop_scheduler()
    else:
        yield


app = FastAPI(title="Automated Business Reports API", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    return response


app.include_router(auth.router)
app.include_router(clients.router)
app.include_router(data.router)
app.include_router(overview.router)


@app.get("/api/health")
def health():
    with dbmod.engine.connect() as conn:
        conn.execute(text("SELECT 1"))
    return {"ok": True, "database": dbmod.engine.dialect.name, "ai": llm.ai_enabled(),
            "email": "resend" if get_settings().resend_api_key else "outbox"}


@app.get("/api/meta/kpis")
def kpi_catalog():
    return [{"key": k.key, "label": k.label, "format": k.fmt, "higher_is_better": k.higher_is_better,
             "description": k.description} for k in KPIS.values()]


@app.get("/api/meta/public")
def public_info():
    """Unauthenticated: tells the login page whether the demo accounts exist (shows one-click demo buttons)."""
    from sqlalchemy import select

    from app.models import User

    with dbmod.SessionLocal() as db:
        demo = db.scalar(select(User.id).where(User.email == "admin@demo.agency", User.is_active.is_(True))) is not None
    return {"demo": demo, "ai": llm.ai_enabled()}
