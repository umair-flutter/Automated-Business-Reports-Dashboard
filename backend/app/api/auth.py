"""Auth, account, organization (agency branding) and team management."""
import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from html import escape

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import current_user, require_admin
from app.config import get_settings
from app.db import get_db
from app.models import Client, Organization, PasswordResetToken, User
from app.security import create_token, hash_password, verify_password
from app.services import ratelimit
from app.services.notify import send_email

router = APIRouter(prefix="/api", tags=["auth"])

LOGIN_LIMIT, LOGIN_WINDOW = 10, 15 * 60        # failed logins per email+IP
SIGNUP_LIMIT, SIGNUP_WINDOW = 5, 60 * 60       # signups per IP
RESET_LIMIT, RESET_WINDOW = 5, 60 * 60         # reset emails per IP
RESET_TOKEN_TTL = timedelta(hours=1)


def _ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for")
    return fwd.split(",")[0].strip() if fwd else (request.client.host if request.client else "unknown")


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(max_length=200)


class SignupIn(BaseModel):
    organization: str = Field(min_length=2, max_length=200)
    name: str | None = Field(None, max_length=200)
    email: EmailStr
    password: str = Field(min_length=8, max_length=200)


def user_out(u: User) -> dict:
    org = u.organization
    return {
        "id": u.id, "email": u.email, "name": u.name, "role": u.role, "client_id": u.client_id,
        "organization": {"id": org.id, "name": org.name, "logo_url": org.logo_url,
                         "brand_color": org.brand_color, "report_footer": org.report_footer},
    }


@router.post("/auth/login")
def login(body: LoginIn, request: Request, db: Session = Depends(get_db)):
    email = body.email.lower()
    key = f"login:{email}:{_ip(request)}"
    ratelimit.check(key, LOGIN_LIMIT, LOGIN_WINDOW, record=False)
    user = db.scalar(select(User).where(User.email == email))
    if not user or not verify_password(body.password, user.password_hash):
        ratelimit.hit(key)
        raise HTTPException(401, "Invalid email or password")
    if not user.is_active:
        raise HTTPException(403, "This login has been deactivated — contact your account manager")
    ratelimit.clear(key)
    return {"token": create_token(user.id), "user": user_out(user)}


@router.post("/auth/signup")
def signup(body: SignupIn, request: Request, db: Session = Depends(get_db)):
    ratelimit.check(f"signup:{_ip(request)}", SIGNUP_LIMIT, SIGNUP_WINDOW)
    if db.scalar(select(User.id).where(User.email == body.email.lower())):
        raise HTTPException(409, "An account with this email already exists")
    org = Organization(name=body.organization.strip())
    db.add(org)
    db.flush()
    user = User(organization_id=org.id, email=body.email.lower(), name=body.name,
                password_hash=hash_password(body.password), role="admin")
    db.add(user)
    db.commit()
    return {"token": create_token(user.id), "user": user_out(user)}


@router.get("/auth/me")
def me(user: User = Depends(current_user)):
    return user_out(user)


class ProfileIn(BaseModel):
    name: str | None = Field(None, max_length=200)


@router.patch("/auth/me")
def update_me(body: ProfileIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    user.name = (body.name or "").strip() or None
    db.commit()
    return user_out(user)


class PasswordIn(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8, max_length=200)


@router.post("/auth/password")
def change_password(body: PasswordIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(400, "Current password is wrong")
    user.password_hash = hash_password(body.new_password)
    db.commit()
    return {"ok": True}


# ----------------------------------------------------------------- forgot password
class ForgotIn(BaseModel):
    email: EmailStr


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


@router.post("/auth/forgot-password")
def forgot_password(body: ForgotIn, request: Request, db: Session = Depends(get_db)):
    """Always answers the same way so the endpoint can't be used to discover which emails exist."""
    ratelimit.check(f"reset:{_ip(request)}", RESET_LIMIT, RESET_WINDOW)
    user = db.scalar(select(User).where(User.email == body.email.lower()))
    if user and user.is_active:
        token = secrets.token_urlsafe(32)
        db.add(PasswordResetToken(user_id=user.id, token_hash=_hash_token(token),
                                  expires_at=datetime.now(timezone.utc) + RESET_TOKEN_TTL))
        db.commit()
        link = f"{get_settings().app_base_url.rstrip('/')}/reset-password?token={token}"
        org = user.organization
        send_email(
            [user.email], f"Reset your {org.name} password",
            f"<p>Hi {escape(user.name or '')},</p>"
            f"<p>Someone asked to reset the password for <b>{escape(user.email)}</b>. "
            f"The link below works once and expires in 1 hour.</p>"
            f"<p><a href='{escape(link)}' style='background:{escape(org.brand_color)};color:#fff;padding:10px 16px;"
            f"border-radius:8px;text-decoration:none;display:inline-block'>Choose a new password</a></p>"
            f"<p style='color:#64748b;font-size:13px'>If you didn't ask for this, you can ignore this email.</p>",
        )
    return {"ok": True, "message": "If that email has an account, a reset link is on its way."}


class ResetIn(BaseModel):
    token: str = Field(min_length=10, max_length=200)
    new_password: str = Field(min_length=8, max_length=200)


@router.post("/auth/reset-password")
def reset_password(body: ResetIn, db: Session = Depends(get_db)):
    row = db.scalar(select(PasswordResetToken).where(PasswordResetToken.token_hash == _hash_token(body.token)))
    expires = row.expires_at if row else None
    if expires is not None and expires.tzinfo is None:  # SQLite returns naive datetimes
        expires = expires.replace(tzinfo=timezone.utc)
    if not row or row.used_at or expires < datetime.now(timezone.utc):
        raise HTTPException(400, "This reset link is invalid or has expired — request a new one")
    user = db.get(User, row.user_id)
    if not user or not user.is_active:
        raise HTTPException(400, "This reset link is invalid or has expired — request a new one")
    user.password_hash = hash_password(body.new_password)
    row.used_at = datetime.now(timezone.utc)
    db.commit()
    return {"token": create_token(user.id), "user": user_out(user)}


# ----------------------------------------------------------------- organization
class OrgIn(BaseModel):
    name: str | None = Field(None, min_length=2, max_length=200)
    logo_url: str | None = Field(None, max_length=500, pattern=r"^https?://")
    brand_color: str | None = Field(None, pattern=r"^#[0-9a-fA-F]{6}$")
    report_footer: str | None = Field(None, max_length=500)


@router.patch("/org")
def update_org(body: OrgIn, user: User = Depends(require_admin), db: Session = Depends(get_db)):
    org = db.get(Organization, user.organization_id)
    for k, v in body.model_dump(exclude_unset=True).items():
        if k == "name" and not v:
            continue
        setattr(org, k, v)
    db.commit()
    return user_out(user)["organization"]


class UserIn(BaseModel):
    email: EmailStr
    name: str | None = Field(None, max_length=200)
    password: str = Field(min_length=8, max_length=200)
    role: str = Field("viewer", pattern="^(admin|viewer)$")
    client_id: int | None = None


def _team_out(u: User) -> dict:
    return {"id": u.id, "email": u.email, "name": u.name, "role": u.role, "client_id": u.client_id,
            "is_active": u.is_active, "created_at": u.created_at}


@router.get("/org/users")
def list_users(user: User = Depends(require_admin), db: Session = Depends(get_db)):
    users = db.scalars(select(User).where(User.organization_id == user.organization_id).order_by(User.id)).all()
    return [_team_out(u) for u in users]


def _check_viewer_client(db: Session, admin: User, client_id: int | None) -> None:
    client = db.get(Client, client_id) if client_id else None
    if not client or client.organization_id != admin.organization_id or not client.is_active:
        raise HTTPException(400, "Client logins must be linked to one of your clients")


@router.post("/org/users")
def create_user(body: UserIn, user: User = Depends(require_admin), db: Session = Depends(get_db)):
    if db.scalar(select(User.id).where(User.email == body.email.lower())):
        raise HTTPException(409, "Email already in use")
    if body.role == "viewer":
        _check_viewer_client(db, user, body.client_id)
    u = User(organization_id=user.organization_id, email=body.email.lower(), name=body.name,
             password_hash=hash_password(body.password), role=body.role,
             client_id=body.client_id if body.role == "viewer" else None)
    db.add(u)
    db.commit()
    return {"id": u.id}


class UserPatch(BaseModel):
    name: str | None = Field(None, max_length=200)
    role: str | None = Field(None, pattern="^(admin|viewer)$")
    client_id: int | None = None
    is_active: bool | None = None
    password: str | None = Field(None, min_length=8, max_length=200)


def _get_team_user(db: Session, admin: User, user_id: int) -> User:
    u = db.get(User, user_id)
    if not u or u.organization_id != admin.organization_id:
        raise HTTPException(404, "User not found")
    return u


def _active_admins(db: Session, org_id: int) -> int:
    return db.scalar(select(func.count(User.id)).where(
        User.organization_id == org_id, User.role == "admin", User.is_active.is_(True))) or 0


@router.patch("/org/users/{user_id}")
def update_user(user_id: int, body: UserPatch, user: User = Depends(require_admin), db: Session = Depends(get_db)):
    u = _get_team_user(db, user, user_id)
    data = body.model_dump(exclude_unset=True)
    if u.id == user.id and (data.get("is_active") is False or data.get("role") == "viewer"):
        raise HTTPException(400, "You cannot deactivate or demote yourself")
    losing_admin = u.role == "admin" and u.is_active and (
        data.get("role") == "viewer" or data.get("is_active") is False)
    if losing_admin and _active_admins(db, user.organization_id) <= 1:
        raise HTTPException(400, "Your organization needs at least one active admin")
    role = data.get("role", u.role)
    if role == "viewer":
        cid = data.get("client_id", u.client_id)
        _check_viewer_client(db, user, cid)
        u.client_id = cid
    else:
        u.client_id = None
    u.role = role
    if "name" in data:
        u.name = (data["name"] or "").strip() or None
    if data.get("is_active") is not None:
        u.is_active = data["is_active"]
    if data.get("password"):
        u.password_hash = hash_password(data["password"])
    db.commit()
    return _team_out(u)


@router.delete("/org/users/{user_id}")
def delete_user(user_id: int, user: User = Depends(require_admin), db: Session = Depends(get_db)):
    u = _get_team_user(db, user, user_id)
    if u.id == user.id:
        raise HTTPException(400, "You cannot remove yourself")
    db.delete(u)
    db.commit()
    return {"ok": True}
