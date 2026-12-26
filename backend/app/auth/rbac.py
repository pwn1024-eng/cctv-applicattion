from __future__ import annotations

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import write_audit
from app.auth.models import Session, SiteAccess, User
from app.core.db import as_utc, get_db, utcnow
from app.core.errors import api_error
from app.security.tokens import decode_token

_bearer = HTTPBearer(auto_error=False)

ADMIN = ("super_admin", "admin")
OPERATE = ADMIN + ("operator",)
VIEW = OPERATE + ("viewer",)
AUDIT = ADMIN + ("auditor",)


def client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


async def load_active_session(db: AsyncSession, session_id: str, user_id: str) -> tuple[Session, User] | None:
    """Session not revoked/expired and user still active. Used by the API and the media auth hook."""
    session = await db.get(Session, session_id)
    if not session or session.user_id != user_id or session.revoked_at is not None:
        return None
    if as_utc(session.expires_at) <= utcnow():
        return None
    user = await db.get(User, user_id)
    if not user or not user.is_active:
        return None
    return session, user


async def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: AsyncSession = Depends(get_db),
) -> User:
    claims = decode_token(creds.credentials, "access") if creds else None
    found = await load_active_session(db, claims["sid"], claims["sub"]) if claims else None
    if not found:
        raise api_error(401, "UNAUTHENTICATED", "Authentication required")
    session, user = found
    user.current_session_id = session.id  # transient, not a column
    return user


def require_roles(*roles: str):
    async def dep(request: Request, user: User = Depends(get_current_user)) -> User:
        if user.role not in roles:
            await write_audit(action="permission.denied", actor_id=user.id, actor_ip=client_ip(request),
                              outcome="denied", detail={"path": request.url.path, "method": request.method})
            raise api_error(403, "FORBIDDEN", "Your role does not allow this action")
        return user
    return dep


async def accessible_site_ids(db: AsyncSession, user: User) -> set[str] | None:
    """None means every site (admins). Other roles only see sites they were granted."""
    if user.role in ADMIN:
        return None
    rows = await db.execute(select(SiteAccess.site_id).where(SiteAccess.user_id == user.id))
    return set(rows.scalars().all())


async def ensure_site_access(db: AsyncSession, user: User, site_id: str) -> None:
    sites = await accessible_site_ids(db, user)
    if sites is not None and site_id not in sites:
        raise api_error(403, "FORBIDDEN", "You do not have access to this site")
