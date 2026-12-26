"""Tamper-evident audit log: row_hash = SHA256(prev_hash || canonical row)."""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from datetime import datetime

from sqlalchemy import select

from app.audit.models import AuditLog
from app.core.db import SessionLocal, as_utc, utcnow

log = logging.getLogger(__name__)
_lock_state: tuple[asyncio.AbstractEventLoop, asyncio.Lock] | None = None


def _lock() -> asyncio.Lock:
    global _lock_state
    loop = asyncio.get_running_loop()
    if _lock_state is None or _lock_state[0] is not loop:
        _lock_state = (loop, asyncio.Lock())
    return _lock_state[1]


def _row_hash(prev_hash: str, at: datetime, actor_id, actor_ip, action, target_type, target_id, outcome, detail) -> str:
    canonical = json.dumps(
        [as_utc(at).isoformat(), actor_id, actor_ip, action, target_type, target_id, outcome, detail],
        sort_keys=True, separators=(",", ":"), default=str,
    )
    return hashlib.sha256((prev_hash + canonical).encode()).hexdigest()


async def write_audit(*, action: str, actor_id: str | None = None, actor_ip: str | None = None,
                      target_type: str | None = None, target_id: str | None = None,
                      outcome: str = "success", detail: dict | None = None) -> None:
    """Writes in its own transaction so events survive a rolled-back request.

    The in-process lock keeps the chain linear for a single API process; with
    several API replicas use a DB advisory lock instead.
    """
    await write_audit_many([{"action": action, "actor_id": actor_id, "actor_ip": actor_ip, "target_type": target_type,
                             "target_id": target_id, "outcome": outcome, "detail": detail}])


async def write_audit_many(events: list[dict]) -> None:
    """Several events (the arguments of write_audit, as dicts) in one transaction: one row each, chained in the
    order given, with a single commit. A wall of cameras opening together then waits for one write, not twenty."""
    if not events:
        return
    async with _lock():
        async with SessionLocal() as db:
            prev = (await db.execute(select(AuditLog.row_hash).order_by(AuditLog.id.desc()).limit(1))).scalar() or ""
            for e in events:
                detail = json.loads(json.dumps(e.get("detail") or {}, default=str))
                at = utcnow()
                fields = (e.get("actor_id"), e.get("actor_ip"), e["action"], e.get("target_type"), e.get("target_id"),
                          e.get("outcome") or "success")
                row = AuditLog(at=at, actor_id=fields[0], actor_ip=fields[1], action=fields[2], target_type=fields[3],
                               target_id=fields[4], outcome=fields[5], detail=detail, prev_hash=prev,
                               row_hash=_row_hash(prev, at, *fields, detail))
                db.add(row)
                await db.flush()   # one row at a time, so the ids follow the chain
                prev = row.row_hash
            await db.commit()


async def verify_chain() -> dict:
    async with SessionLocal() as db:
        rows = (await db.execute(select(AuditLog).order_by(AuditLog.id))).scalars().all()
    prev = ""
    for r in rows:
        expected = _row_hash(prev, r.at, r.actor_id, r.actor_ip, r.action, r.target_type, r.target_id, r.outcome, r.detail)
        if r.prev_hash != prev or r.row_hash != expected:
            return {"ok": False, "rows": len(rows), "first_bad_id": r.id}
        prev = r.row_hash
    return {"ok": True, "rows": len(rows), "first_bad_id": None}
