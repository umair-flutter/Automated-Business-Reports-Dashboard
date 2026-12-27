from datetime import date, timedelta

from fastapi import Depends, HTTPException, Query, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Client, User
from app.services.metrics import SOURCES

bearer = HTTPBearer(auto_error=False)


def current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer), db: Session = Depends(get_db)
) -> User:
    from app.security import decode_token

    uid = decode_token(creds.credentials) if creds else None
    user = db.get(User, uid) if uid else None
    if not user or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")
    return user


def require_admin(user: User = Depends(current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Admin access required")
    return user


def accessible_client(client_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)) -> Client:
    client = db.get(Client, client_id)
    if not client or client.organization_id != user.organization_id or not client.is_active:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Client not found")
    if user.role == "viewer" and user.client_id != client.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Client not found")
    return client


def admin_client(client: Client = Depends(accessible_client), user: User = Depends(require_admin)) -> Client:
    return client


def date_range(
    start: date | None = Query(None), end: date | None = Query(None)
) -> tuple[date, date]:
    end = end or date.today() - timedelta(days=1)
    start = start or end - timedelta(days=29)
    if start > end:
        raise HTTPException(400, "start must be before end")
    if (end - start).days > 731:
        raise HTTPException(400, "Range is limited to 2 years")
    return start, end


def source_filter(sources: str | None = Query(None, description="Comma separated")) -> list[str] | None:
    if not sources:
        return None
    out = [s.strip() for s in sources.split(",") if s.strip()]
    bad = [s for s in out if s not in SOURCES]
    if bad:
        raise HTTPException(400, f"Unknown source(s): {bad}")
    return out
