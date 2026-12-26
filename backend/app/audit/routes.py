from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.models import AuditLog
from app.audit.service import verify_chain
from app.auth.models import User
from app.auth.rbac import AUDIT, require_roles
from app.core.db import get_db

router = APIRouter(tags=["audit"])


@router.get("/audit")
async def search_audit(
    actor: str | None = None,
    action: str | None = None,
    from_: datetime | None = Query(default=None, alias="from"),
    to: datetime | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    _: User = Depends(require_roles(*AUDIT)),
    db: AsyncSession = Depends(get_db),
):
    q = select(AuditLog).order_by(AuditLog.id.desc()).limit(limit).offset(offset)
    if actor:
        q = q.where(AuditLog.actor_id == actor)
    if action:
        q = q.where(AuditLog.action.like(f"{action}%"))
    if from_:
        q = q.where(AuditLog.at >= from_)
    if to:
        q = q.where(AuditLog.at <= to)
    rows = (await db.execute(q)).scalars().all()
    return [{"id": r.id, "at": r.at, "actor_id": r.actor_id, "actor_ip": r.actor_ip, "action": r.action,
             "target_type": r.target_type, "target_id": r.target_id, "outcome": r.outcome, "detail": r.detail}
            for r in rows]


@router.get("/audit/verify")
async def verify(_: User = Depends(require_roles(*AUDIT))):
    """Recompute the hash chain; reports the first tampered row if any."""
    return await verify_chain()
