from __future__ import annotations

import re
from datetime import timedelta

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import write_audit
from app.auth.models import ROLES, Session, SiteAccess, User
from app.auth.rbac import ADMIN, client_ip, get_current_user, require_roles
from app.auth.service import (LOCK_MINUTES, MAX_FAILED_LOGINS, MIN_PASSWORD_LENGTH, hash_password,
                              revoke_user_sessions, user_out, verify_password)
from app.core.config import get_settings
from app.core.db import as_utc, get_db, utcnow
from app.core.errors import api_error
from app.security.ratelimit import SlidingWindowLimiter
from app.security.tokens import create_access_token, hash_token, new_refresh_token

router = APIRouter(tags=["auth"])

COOKIE = "refresh_token"
COOKIE_PATH = "/api/v1/auth"
login_limiter = SlidingWindowLimiter(20, 60)  # per client IP
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class LoginIn(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=1024)


class UserCreateIn(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(min_length=MIN_PASSWORD_LENGTH, max_length=1024)
    role: str = "viewer"


class UserPatchIn(BaseModel):
    role: str | None = None
    is_active: bool | None = None
    password: str | None = Field(default=None, min_length=MIN_PASSWORD_LENGTH, max_length=1024)


class SiteAccessIn(BaseModel):
    site_ids: list[str]


def _set_cookie(response: Response, token: str) -> None:
    s = get_settings()
    response.set_cookie(COOKIE, token, max_age=s.refresh_token_days * 86400, path=COOKIE_PATH,
                        httponly=True, secure=s.cookie_secure, samesite="strict")


def _token_response(user: User, session: Session) -> dict:
    return {
        "access_token": create_access_token(user.id, user.role, session.id),
        "token_type": "bearer",
        "expires_in": get_settings().access_token_minutes * 60,
        "user": user_out(user),
        "single_user": get_settings().single_user_mode,
    }


@router.post("/auth/login")
async def login(body: LoginIn, request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    ip = client_ip(request)
    if not login_limiter.hit(f"ip:{ip}"):
        raise api_error(429, "RATE_LIMITED", "Too many login attempts, try again shortly")
    email = body.email.strip().lower()
    user = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
    now = utcnow()
    locked = bool(user and user.locked_until and as_utc(user.locked_until) > now)
    password_ok = verify_password(user.password_hash if user else None, body.password)

    if not user or locked or not password_ok or not user.is_active:
        if user and not locked:
            user.failed_logins += 1
            if user.failed_logins >= MAX_FAILED_LOGINS:
                user.locked_until = now + timedelta(minutes=LOCK_MINUTES)
                user.failed_logins = 0
            await db.commit()
        await write_audit(action="auth.login.failure", actor_id=user.id if user else None, actor_ip=ip,
                          outcome="failure", detail={"email": email, "locked": locked})
        # Same message for every cause so accounts cannot be enumerated.
        raise api_error(401, "INVALID_CREDENTIALS", "Invalid email or password, or the account is locked")

    user.failed_logins = 0
    user.locked_until = None
    refresh = new_refresh_token()
    session = Session(user_id=user.id, refresh_hash=hash_token(refresh), ip=ip,
                      user_agent=(request.headers.get("user-agent") or "")[:255],
                      expires_at=now + timedelta(days=get_settings().refresh_token_days))
    db.add(session)
    await db.commit()
    _set_cookie(response, refresh)
    await write_audit(action="auth.login.success", actor_id=user.id, actor_ip=ip, target_type="session", target_id=session.id)
    return _token_response(user, session)


@router.post("/auth/refresh")
async def refresh(request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    token = request.cookies.get(COOKIE)
    if not token:
        raise api_error(401, "UNAUTHENTICATED", "No refresh token")
    h = hash_token(token)
    session = (await db.execute(select(Session).where(Session.refresh_hash == h))).scalar_one_or_none()
    if not session:
        # A rotated-out token being presented again means it was stolen or replayed.
        reused = (await db.execute(select(Session).where(Session.prev_refresh_hash == h))).scalar_one_or_none()
        if reused and reused.revoked_at is None:
            reused.revoked_at = utcnow()
            await db.commit()
            await write_audit(action="session.revoked", actor_id=reused.user_id, actor_ip=client_ip(request),
                              target_type="session", target_id=reused.id, detail={"reason": "refresh_token_reuse"})
        raise api_error(401, "UNAUTHENTICATED", "Invalid refresh token")
    user = await db.get(User, session.user_id)
    if session.revoked_at is not None or as_utc(session.expires_at) <= utcnow() or not user or not user.is_active:
        raise api_error(401, "UNAUTHENTICATED", "Session expired or revoked")
    new = new_refresh_token()
    session.prev_refresh_hash = session.refresh_hash
    session.refresh_hash = hash_token(new)
    await db.commit()
    _set_cookie(response, new)
    return _token_response(user, session)


@router.post("/auth/logout")
async def logout(request: Request, response: Response, user: User = Depends(get_current_user),
                 db: AsyncSession = Depends(get_db)):
    session = await db.get(Session, user.current_session_id)
    session.revoked_at = utcnow()
    await db.commit()
    response.delete_cookie(COOKIE, path=COOKIE_PATH)
    await write_audit(action="auth.logout", actor_id=user.id, actor_ip=client_ip(request),
                      target_type="session", target_id=session.id)
    return {"ok": True}


@router.get("/auth/me")
async def me(user: User = Depends(get_current_user)):
    return user_out(user)


@router.get("/auth/sessions")
async def list_sessions(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(
        select(Session).where(Session.user_id == user.id, Session.revoked_at.is_(None)).order_by(Session.created_at.desc())
    )).scalars().all()
    return [{"id": s.id, "ip": s.ip, "user_agent": s.user_agent, "created_at": s.created_at,
             "expires_at": s.expires_at, "current": s.id == user.current_session_id} for s in rows]


@router.delete("/auth/sessions/{session_id}")
async def revoke_session(session_id: str, request: Request, user: User = Depends(get_current_user),
                         db: AsyncSession = Depends(get_db)):
    session = await db.get(Session, session_id)
    if not session or (session.user_id != user.id and user.role not in ADMIN):
        raise api_error(404, "NOT_FOUND", "Session not found")
    session.revoked_at = session.revoked_at or utcnow()
    await db.commit()
    await write_audit(action="session.revoked", actor_id=user.id, actor_ip=client_ip(request),
                      target_type="session", target_id=session.id)
    return {"ok": True}


# ---- user management (admin) ----

def _check_role_change(actor: User, role: str) -> None:
    if role not in ROLES:
        raise api_error(422, "INVALID_ROLE", f"Role must be one of {', '.join(ROLES)}")
    if role == "super_admin" and actor.role != "super_admin":
        raise api_error(403, "FORBIDDEN", "Only a super_admin can grant super_admin")


@router.get("/users")
async def list_users(_: User = Depends(require_roles(*ADMIN)), db: AsyncSession = Depends(get_db)):
    users = (await db.execute(select(User).order_by(User.email))).scalars().all()
    access = (await db.execute(select(SiteAccess))).scalars().all()
    by_user: dict[str, list[str]] = {}
    for a in access:
        by_user.setdefault(a.user_id, []).append(a.site_id)
    return [{**user_out(u), "site_ids": by_user.get(u.id, [])} for u in users]


@router.post("/users", status_code=201)
async def create_user(body: UserCreateIn, request: Request, actor: User = Depends(require_roles(*ADMIN)),
                      db: AsyncSession = Depends(get_db)):
    if get_settings().single_user_mode:
        raise api_error(403, "SINGLE_USER_MODE", "This installation has a single admin account; users cannot be added")
    email = body.email.strip().lower()
    if not _EMAIL.match(email):
        raise api_error(422, "INVALID_EMAIL", "Enter a valid email address")
    _check_role_change(actor, body.role)
    if (await db.execute(select(User.id).where(User.email == email))).scalar():
        raise api_error(409, "ALREADY_EXISTS", "A user with this email already exists")
    user = User(email=email, password_hash=hash_password(body.password), role=body.role)
    db.add(user)
    await db.commit()
    await write_audit(action="user.created", actor_id=actor.id, actor_ip=client_ip(request),
                      target_type="user", target_id=user.id, detail={"email": email, "role": body.role})
    return user_out(user)


@router.patch("/users/{user_id}")
async def patch_user(user_id: str, body: UserPatchIn, request: Request,
                     actor: User = Depends(require_roles(*ADMIN)), db: AsyncSession = Depends(get_db)):
    user = await db.get(User, user_id)
    if not user:
        raise api_error(404, "NOT_FOUND", "User not found")
    if user.role == "super_admin" and actor.role != "super_admin":
        raise api_error(403, "FORBIDDEN", "Only a super_admin can modify a super_admin")
    ip = client_ip(request)
    events: list[tuple[str, dict]] = []
    if body.role is not None and body.role != user.role:
        _check_role_change(actor, body.role)
        events.append(("user.role_changed", {"from": user.role, "to": body.role}))
        user.role = body.role
    if body.password is not None:
        user.password_hash = hash_password(body.password)
        await revoke_user_sessions(db, user.id)
        events.append(("user.password_changed", {}))
    if body.is_active is not None and body.is_active != user.is_active:
        if user.id == actor.id and not body.is_active:
            raise api_error(422, "INVALID", "You cannot disable your own account")
        if body.is_active and get_settings().single_user_mode:
            raise api_error(403, "SINGLE_USER_MODE", "This installation has a single admin account")
        user.is_active = body.is_active
        if not body.is_active:
            # Instant revocation: the API and the media auth hook both check sessions.
            await revoke_user_sessions(db, user.id)
        events.append(("user.disabled" if not body.is_active else "user.enabled", {}))
    await db.commit()
    for action, detail in events:
        await write_audit(action=action, actor_id=actor.id, actor_ip=ip, target_type="user", target_id=user.id, detail=detail)
    return user_out(user)


@router.put("/users/{user_id}/site-access")
async def set_site_access(user_id: str, body: SiteAccessIn, request: Request,
                          actor: User = Depends(require_roles(*ADMIN)), db: AsyncSession = Depends(get_db)):
    from app.devices.models import Site

    user = await db.get(User, user_id)
    if not user:
        raise api_error(404, "NOT_FOUND", "User not found")
    known = set((await db.execute(select(Site.id).where(Site.id.in_(body.site_ids)))).scalars().all()) if body.site_ids else set()
    if known != set(body.site_ids):
        raise api_error(422, "INVALID_SITE", "One or more sites do not exist")
    await db.execute(delete(SiteAccess).where(SiteAccess.user_id == user_id))
    db.add_all([SiteAccess(user_id=user_id, site_id=s) for s in known])
    # Removing access must take effect on live streams too, so sessions are revoked.
    await revoke_user_sessions(db, user_id)
    await db.commit()
    await write_audit(action="policy.changed", actor_id=actor.id, actor_ip=client_ip(request),
                      target_type="user", target_id=user_id, detail={"site_ids": sorted(known)})
    return {"ok": True, "site_ids": sorted(known)}
