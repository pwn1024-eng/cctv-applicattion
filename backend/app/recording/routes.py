"""Recording API: storage profiles (admin), recording settings per device group (admin), status and segments."""
from __future__ import annotations

import asyncio
from typing import Literal

from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import AwareDatetime, BaseModel, Field, SecretStr
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import iterate_in_threadpool

from app.adapters.base import Secret
from app.audit.service import write_audit
from app.auth.models import User
from app.auth.rbac import ADMIN, VIEW, accessible_site_ids, client_ip, ensure_site_access, require_roles
from app.connections.resolver import load_secret
from app.core.db import get_db, utcnow
from app.core.errors import api_error
from app.devices.models import Camera, Credential
from app.devices.service import rotate_credential, store_credential
from app.media import mediamtx_client
from app.recording import service, storage
from app.recording.models import RecordingGroup, RecordingSegment, StorageProfile
from app.security.ratelimit import SlidingWindowLimiter

router = APIRouter(tags=["recording"])

test_limiter = SlidingWindowLimiter(10, 60)       # storage tests per user per minute
download_limiter = SlidingWindowLimiter(30, 60)   # recording downloads per user per minute

# Settings that decide where a stored recording is found: they cannot change once recordings exist.
_MOVABLE = ("region", "path_style", "quota_gb")


class StorageIn(BaseModel):
    """Secret fields are write-only: no response model contains them. A blank one keeps the stored value on edit."""
    name: str = Field(min_length=1, max_length=120)
    kind: Literal["local", "s3", "azure", "gcs"]
    config: dict = {}
    access_key_id: SecretStr | None = None          # s3
    secret_access_key: SecretStr | None = None      # s3
    account_key: SecretStr | None = None            # azure
    sas_token: SecretStr | None = None              # azure (instead of the account key)
    service_account_json: SecretStr | None = None   # gcs


class RecordingGroupIn(BaseModel):
    storage_profile_id: str
    enabled: bool = True
    stream: Literal["main", "sub"] = "main"
    retention_days: int = Field(default=30, ge=0, le=3650)   # 0 = keep until deleted by hand
    backup_storage_profile_id: str | None = None             # a second copy of every recording
    segment_minutes: int | None = Field(default=None, ge=1, le=60)   # None = the server's default length
    record_format: Literal["mp4", "ts"] = "mp4"
    timelapse_speed: Literal[1, 2, 4, 8] = 1


def _value(v: SecretStr | None) -> str | None:
    return v.get_secret_value().strip() or None if v else None


def _secret_in(body: StorageIn, stored: Secret | None = None) -> Secret:
    """The secret a profile of this kind keeps. Fields left blank fall back to the stored ones."""
    stored = stored or Secret()
    if body.kind == "s3":
        return Secret(username=_value(body.access_key_id) or stored.username, password=_value(body.secret_access_key) or stored.password)
    if body.kind == "azure":
        new_key, new_sas = _value(body.account_key), _value(body.sas_token)
        if new_key or new_sas:   # one or the other, never both
            return Secret(password=new_key, token=new_sas)
        return Secret(password=stored.password, token=stored.token)
    if body.kind == "gcs":
        return Secret(token=_value(body.service_account_json) or stored.token)
    return Secret()


def _validated(body: StorageIn, stored: Secret | None = None) -> tuple[dict, Secret]:
    try:
        config = storage.normalize_config(body.kind, body.config)
        secret = _secret_in(body, stored)
        if body.kind != "local":
            storage.check_secret(body.kind, secret)
    except storage.StorageError as e:
        raise api_error(422, e.reason_code, e.message) from None
    return config, secret


def storage_out(p: StorageProfile, totals: dict[str, tuple[int, int]], groups: int = 0) -> dict:
    segments, size = totals.get(p.id, (0, 0))
    folder = str(storage.LocalBackend(p.config).root) if p.kind == "local" and (p.config or {}).get("path") else None
    return {"id": p.id, "name": p.name, "kind": p.kind, "config": p.config or {}, "has_credentials": bool(p.credential_id),
            "folder": folder,   # local storage: the full folder on the server's computer
            "last_error": p.last_error, "last_error_at": p.last_error_at, "segments": segments, "size_bytes": size, "groups": groups}


async def _profile(db: AsyncSession, profile_id: str) -> StorageProfile:
    p = await db.get(StorageProfile, profile_id)
    if not p:
        raise api_error(404, "NOT_FOUND", "Storage not found")
    return p


# ---- storage profiles ----

@router.get("/recording/storage")
async def list_storage(_: User = Depends(require_roles(*ADMIN)), db: AsyncSession = Depends(get_db)):
    totals = await service.storage_totals(db)
    used: dict[str, int] = {}
    for main, backup in (await db.execute(select(RecordingGroup.storage_profile_id, RecordingGroup.backup_storage_profile_id))).all():
        for pid in {main, backup} - {None}:
            used[pid] = used.get(pid, 0) + 1
    profiles = (await db.execute(select(StorageProfile).order_by(StorageProfile.name))).scalars().all()
    return [storage_out(p, totals, used.get(p.id, 0)) for p in profiles]


@router.post("/recording/storage", status_code=201)
async def create_storage(body: StorageIn, request: Request, actor: User = Depends(require_roles(*ADMIN)),
                         db: AsyncSession = Depends(get_db)):
    if (await db.execute(select(StorageProfile.id).where(StorageProfile.name == body.name.strip()))).scalar():
        raise api_error(409, "ALREADY_EXISTS", "A storage with this name already exists")
    config, secret = _validated(body)
    try:
        await service.check_endpoint(config)
    except storage.StorageError as e:
        raise api_error(403, e.reason_code, e.message) from None
    cred = store_credential(db, secret)
    await db.flush()
    p = StorageProfile(name=body.name.strip(), kind=body.kind, config=config, credential_id=cred.id if cred else None)
    db.add(p)
    await db.commit()
    await write_audit(action="recording.storage.created", actor_id=actor.id, actor_ip=client_ip(request), target_type="storage",
                      target_id=p.id, detail={"name": p.name, "kind": p.kind, "config": config})
    return storage_out(p, {})


@router.put("/recording/storage/{profile_id}")
async def update_storage(profile_id: str, body: StorageIn, request: Request, actor: User = Depends(require_roles(*ADMIN)),
                         db: AsyncSession = Depends(get_db)):
    p = await _profile(db, profile_id)
    if body.kind != p.kind:
        raise api_error(409, "KIND_FIXED", "The type of a storage cannot be changed. Create a new storage instead.")
    if (await db.execute(select(StorageProfile.id).where(StorageProfile.name == body.name.strip(), StorageProfile.id != p.id))).scalar():
        raise api_error(409, "ALREADY_EXISTS", "A storage with this name already exists")
    stored = await load_secret(db, p.credential_id)
    config, secret = _validated(body, stored)
    keep = lambda c: {k: v for k, v in c.items() if k not in _MOVABLE}  # noqa: E731
    stored_segments = (await service.storage_totals(db)).get(p.id, (0, 0))[0]
    if stored_segments and keep(config) != keep(p.config or {}):
        raise api_error(409, "STORAGE_IN_USE", "Recordings are already stored here, so its location cannot change. "
                        "Create a new storage and select it for the group instead.")
    try:
        await service.check_endpoint(config)
    except storage.StorageError as e:
        raise api_error(403, e.reason_code, e.message) from None
    cred = await db.get(Credential, p.credential_id) if p.credential_id else None
    if cred:
        rotate_credential(cred, secret)
    elif cred := store_credential(db, secret):
        await db.flush()
        p.credential_id = cred.id
    p.name, p.config = body.name.strip(), config
    await db.commit()
    await write_audit(action="recording.storage.updated", actor_id=actor.id, actor_ip=client_ip(request), target_type="storage",
                      target_id=p.id, detail={"name": p.name, "config": config,
                                              "credentials_changed": (secret.username, secret.password, secret.token)
                                              != (stored.username, stored.password, stored.token)})
    return storage_out(p, await service.storage_totals(db))


@router.delete("/recording/storage/{profile_id}")
async def delete_storage(profile_id: str, request: Request, actor: User = Depends(require_roles(*ADMIN)),
                         db: AsyncSession = Depends(get_db)):
    p = await _profile(db, profile_id)
    used = (await db.execute(select(func.count()).select_from(RecordingGroup).where(
        (RecordingGroup.storage_profile_id == p.id) | (RecordingGroup.backup_storage_profile_id == p.id)))).scalar()
    if used:
        raise api_error(409, "STORAGE_IN_USE", f"{used} device group(s) record to this storage. Select another storage for them first.")
    if (await service.storage_totals(db)).get(p.id, (0, 0))[0]:
        raise api_error(409, "STORAGE_IN_USE", "Recordings are stored here. They are kept in the storage itself; "
                        "this entry is needed to read or expire them.")
    cred_id = p.credential_id
    await db.delete(p)
    await db.flush()
    if cred_id and (cred := await db.get(Credential, cred_id)):
        await db.delete(cred)
    await db.commit()
    await write_audit(action="recording.storage.deleted", actor_id=actor.id, actor_ip=client_ip(request), target_type="storage",
                      target_id=profile_id, detail={"name": p.name})
    return {"ok": True}


@router.post("/recording/storage/{profile_id}/test")
async def test_storage(profile_id: str, request: Request, actor: User = Depends(require_roles(*ADMIN)),
                       db: AsyncSession = Depends(get_db)):
    """Writes, reads back and deletes a small test file. The answer carries a reason code, never an SDK message."""
    p = await _profile(db, profile_id)
    if not test_limiter.hit(actor.id):
        raise api_error(429, "RATE_LIMITED", "Too many storage tests. Wait a minute and try again.")
    try:
        backend = await service.open_backend(db, p)
        await asyncio.to_thread(backend.probe)
        err = None
    except Exception as e:  # noqa: BLE001 - every SDK has its own exception types
        err = storage.describe_error(e)
    p.last_error, p.last_error_at = (None, None) if err is None else (f"{err.reason_code}: {err.message}"[:255], utcnow())
    await db.commit()
    await write_audit(action="recording.storage.tested", actor_id=actor.id, actor_ip=client_ip(request), target_type="storage",
                      target_id=p.id, outcome="success" if err is None else "failure",
                      detail={"reason_code": err.reason_code if err else "OK"})
    return {"ok": err is None, "reason_code": err.reason_code if err else "OK",
            "message": err.message if err else "The storage accepted a test file and returned it."}


# ---- recording settings of a device group ----

async def _layout_group(db: AsyncSession, user: User, group_id: str) -> dict:
    found = (await service.owner_groups(db, user.id)).get(group_id)
    if not found:
        raise api_error(404, "GROUP_NOT_FOUND", "This device group is not saved yet. Save the group first.")
    return found


def _group_out(group_id: str, found: dict, cfg: RecordingGroup | None, plan: dict, skipped: dict) -> dict:
    ids = set(found["camera_ids"])
    out = {"group_id": group_id, "name": found["name"], "cameras": len(ids), "recording": None}
    if cfg is not None:
        reasons: dict[str, int] = {}
        for (rid, _), reason in skipped.items():
            if rid == cfg.id:
                reasons[reason] = reasons.get(reason, 0) + 1
        gs = service.group_settings(cfg)
        out["recording"] = {"storage_profile_id": cfg.storage_profile_id, "enabled": cfg.enabled, "stream": cfg.stream_label,
                            "retention_days": cfg.retention_days, "not_recorded": reasons,
                            "backup_storage_profile_id": gs["backup_id"], "segment_minutes": cfg.segment_minutes,
                            "record_format": gs["format"], "timelapse_speed": gs["speed"],
                            "recorded_cameras": sum(1 for cid, item in plan.items() if cid in ids and item.group.id == cfg.id)}
    return out


@router.get("/recording/groups")
async def list_recording_groups(actor: User = Depends(require_roles(*ADMIN)), db: AsyncSession = Depends(get_db)):
    """The caller's device groups with their recording settings (None = not recorded)."""
    configs = {g.group_id: g for g in (await db.execute(select(RecordingGroup).where(RecordingGroup.owner_id == actor.id))).scalars().all()}
    plan, skipped = await service.build_plan(db)
    return [_group_out(gid, found, configs.get(gid), plan, skipped) for gid, found in (await service.owner_groups(db, actor.id)).items()]


@router.put("/recording/groups/{group_id}")
async def set_recording_group(group_id: str, body: RecordingGroupIn, request: Request, actor: User = Depends(require_roles(*ADMIN)),
                              db: AsyncSession = Depends(get_db)):
    if len(group_id) > 64:
        raise api_error(422, "INVALID_GROUP", "The group id is too long")
    found = await _layout_group(db, actor, group_id)
    await _profile(db, body.storage_profile_id)
    backup_id = body.backup_storage_profile_id or None
    if backup_id == body.storage_profile_id:
        raise api_error(422, "SAME_STORAGE", "The backup storage must be a different storage from the main one.")
    if backup_id:
        await _profile(db, backup_id)
    cfg = (await db.execute(select(RecordingGroup).where(RecordingGroup.owner_id == actor.id, RecordingGroup.group_id == group_id))).scalar_one_or_none()
    if cfg is None:
        cfg = RecordingGroup(owner_id=actor.id, group_id=group_id, storage_profile_id=body.storage_profile_id)
        db.add(cfg)
    cfg.storage_profile_id, cfg.enabled, cfg.stream_label, cfg.retention_days = (
        body.storage_profile_id, body.enabled, body.stream, body.retention_days)
    cfg.backup_storage_profile_id, cfg.segment_minutes, cfg.record_format, cfg.timelapse_speed = (
        backup_id, body.segment_minutes, body.record_format, body.timelapse_speed)
    await db.commit()
    await write_audit(action="recording.group.updated", actor_id=actor.id, actor_ip=client_ip(request), target_type="device_group",
                      target_id=group_id, detail={"name": found["name"], **body.model_dump()})
    plan, skipped = await service.build_plan(db)
    return _group_out(group_id, found, cfg, plan, skipped)


@router.delete("/recording/groups/{group_id}")
async def clear_recording_group(group_id: str, request: Request, actor: User = Depends(require_roles(*ADMIN)),
                                db: AsyncSession = Depends(get_db)):
    """Stops recording this group (what is already stored stays). Also used when the group itself is deleted."""
    cfg = (await db.execute(select(RecordingGroup).where(RecordingGroup.owner_id == actor.id, RecordingGroup.group_id == group_id))).scalar_one_or_none()
    if cfg:
        await db.delete(cfg)
        await db.commit()
        await write_audit(action="recording.group.cleared", actor_id=actor.id, actor_ip=client_ip(request),
                          target_type="device_group", target_id=group_id)
    return {"ok": True}


# ---- status and stored segments ----

@router.get("/recording/status")
async def recording_status(user: User = Depends(require_roles(*VIEW)), db: AsyncSession = Depends(get_db)):
    """Per camera that belongs to a recording group: recording | starting | skipped | unknown (gateway unreachable)."""
    plan, skipped = await service.build_plan(db)
    allowed = await accessible_site_ids(db, user)
    try:
        live = await mediamtx_client.list_active_paths(ready_only=True)
    except mediamtx_client.MediaGatewayError:
        live = None
    pending: dict[str, int] = {}
    for s in service.scan_staging():
        pending[s.camera_id] = pending.get(s.camera_id, 0) + 1
    reasons: dict[str, str] = {}
    for (_, cid), reason in skipped.items():
        reasons.setdefault(cid, reason)
    ids = set(plan) | set(reasons)
    sites = dict((await db.execute(select(Camera.id, Camera.site_id).where(Camera.id.in_(ids)))).all()) if ids else {}
    last = dict((await db.execute(select(RecordingSegment.camera_id, func.max(RecordingSegment.end_at))
                                  .where(RecordingSegment.camera_id.in_(ids)).group_by(RecordingSegment.camera_id))).all()) if ids else {}
    names = {p.id: p.name for p in (await db.execute(select(StorageProfile))).scalars().all()}
    cameras: dict[str, dict] = {}
    for cid in ids:
        if allowed is not None and sites.get(cid) not in allowed:
            continue
        item = plan.get(cid)
        state = (("unknown" if live is None else "recording" if service.rec_path(cid) in live else "starting")
                 if item else "skipped")
        cameras[cid] = {"state": state, "reason": None if item else reasons.get(cid),
                        "group": item.group_name if item else None,
                        "storage": names.get(item.group.storage_profile_id) if item else None,
                        "last_segment_at": last.get(cid), "pending_segments": pending.get(cid, 0)}
    return {"cameras": cameras}


def _segment_out(s: RecordingSegment, names: dict[str, str]) -> dict:
    return {"id": s.id, "camera_id": s.camera_id, "start_at": s.start_at, "end_at": s.end_at, "size_bytes": s.size_bytes,
            "storage": names.get(s.profile_id), "expires_at": s.expires_at,
            "group_id": s.group_id, "group_name": s.group_name, "stream": s.stream_label,
            "format": s.record_format or storage.key_ext(s.object_key), "timelapse_speed": s.timelapse_speed or 1}


@router.get("/recording/segments")
async def list_segments(camera: str | None = None, since: AwareDatetime | None = None, until: AwareDatetime | None = None,
                        limit: int = 200, group: str | None = None,
                        user: User = Depends(require_roles(*VIEW)), db: AsyncSession = Depends(get_db)):
    q = select(RecordingSegment).order_by(RecordingSegment.start_at.desc()).limit(max(1, min(limit, 1000)))
    allowed = await accessible_site_ids(db, user)
    if allowed is not None:
        q = q.where(RecordingSegment.site_id.in_(allowed))
    if camera:
        q = q.where(RecordingSegment.camera_id == camera)
    if group:
        q = q.where(RecordingSegment.group_id == group)
    if since:
        q = q.where(RecordingSegment.end_at >= since)
    if until:
        q = q.where(RecordingSegment.start_at <= until)
    names = {p.id: p.name for p in (await db.execute(select(StorageProfile))).scalars().all()}
    return [_segment_out(s, names) for s in (await db.execute(q)).scalars().all()]


@router.get("/recording/segments/{segment_id}/download")
async def download_segment(segment_id: str, request: Request, user: User = Depends(require_roles(*VIEW)),
                           db: AsyncSession = Depends(get_db)):
    seg = await db.get(RecordingSegment, segment_id)
    if not seg:
        raise api_error(404, "NOT_FOUND", "Recording not found")
    await ensure_site_access(db, user, seg.site_id)
    if not download_limiter.hit(user.id):
        raise api_error(429, "RATE_LIMITED", "Too many downloads. Wait a moment and try again.")
    profile = await _profile(db, seg.profile_id)
    try:
        backend = await service.open_backend(db, profile)
        if isinstance(backend, storage.LocalBackend):
            path = backend._file(seg.object_key)   # noqa: SLF001 - same package; the path is confined to the profile root
            if not path.is_file():
                raise storage.StorageError("NOT_FOUND", "The recording file is missing from its storage.")
    except Exception as e:  # noqa: BLE001
        err = storage.describe_error(e)
        raise api_error(404 if err.reason_code == "NOT_FOUND" else 502, err.reason_code, err.message) from None
    await write_audit(action="recording.downloaded", actor_id=user.id, actor_ip=client_ip(request), target_type="camera",
                      target_id=seg.camera_id, detail={"segment": seg.id, "start": seg.start_at.isoformat()})
    ext = storage.key_ext(seg.object_key)
    speed = f"-x{seg.timelapse_speed}" if (seg.timelapse_speed or 1) > 1 else ""
    name = f"{seg.camera_id[:8]}-{int(seg.start_at.timestamp())}{speed}.{ext}"
    headers = {"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"}
    media_type = storage.MEDIA_TYPES[ext]
    if isinstance(backend, storage.LocalBackend):
        return FileResponse(path, media_type=media_type, headers=headers)
    return StreamingResponse(iterate_in_threadpool(backend.read_chunks(seg.object_key)), media_type=media_type, headers=headers)
