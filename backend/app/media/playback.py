"""Playback sessions: the browser gets a short-lived token, never a camera URL."""
from __future__ import annotations

import asyncio
import logging
from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import AwareDatetime, BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.adapters.cloud import hik_partner
from app.adapters.vendor_http.adapter import playback_template
from app.audit.service import write_audit, write_audit_many
from app.auth.models import User
from app.auth.rbac import VIEW, client_ip, ensure_site_access, require_roles
from app.connections.resolver import resolve_camera_source
from app.core.config import get_settings
from app.core.db import get_db, utcnow
from app.core.errors import api_error
from app.devices.models import Camera, CameraStream, Recorder
from app.adapters.base import ResolvedSource
from app.media import mediamtx_client, paths
from app.recording.service import rec_path
from app.security import ssrf
from app.security.tokens import create_playback_token

router = APIRouter(tags=["media"])
log = logging.getLogger(__name__)


class MediaSessionIn(BaseModel):
    camera_id: str
    quality: Literal["auto", "high", "low", "main", "sub"] = "auto"


def pick_stream(camera: Camera, quality: str) -> CameraStream | None:
    """Auto/Low -> sub stream (grid tiles), High -> main (full screen). Falls back to whatever exists."""
    by_label = {s.label: s for s in camera.streams}
    order = ("main", "sub") if quality in ("high", "main") else ("sub", "main")
    return next((by_label[label] for label in order if label in by_label), None)


async def _check_recorder_budget(db: AsyncSession, camera: Camera, stream: CameraStream,
                                 active: set[str] | None = None) -> None:
    """active: the gateway's active paths when the caller has just read them (a wall of cameras opened together)."""
    recorder = await db.get(Recorder, camera.recorder_id)
    if not recorder:
        return
    if active is None:
        active = await mediamtx_client.list_active_paths()
    if stream.media_path in active:
        return  # joining an existing upstream connection costs the recorder nothing
    recorder_paths = set((await db.execute(
        select(CameraStream.media_path).join(Camera, Camera.id == CameraStream.camera_id)
        .where(Camera.recorder_id == recorder.id))).scalars().all())
    in_use = len(active & recorder_paths)
    if in_use >= recorder.max_concurrent_streams:
        raise api_error(409, "RECORDER_BUDGET_EXCEEDED",
                        f"Recorder '{recorder.name}' is already serving {in_use} streams "
                        f"(limit {recorder.max_concurrent_streams}). Close another view of this recorder first.")


async def recorded_path(camera: Camera, source: ResolvedSource, known: dict[str, dict] | None = None) -> str | None:
    """The gateway path that already records exactly this stream, if there is one. Live view then watches that picture
    instead of opening a second connection to the recorder for the same channel (and converting the picture twice).
    known: the gateway's path configurations when the caller has just read them all."""
    if not camera.recorder_id or source.url == "publisher":   # only recorder channels are recorded
        return None
    name = rec_path(camera.id)
    existing = known.get(name) if known is not None else await mediamtx_client.get_path_config(name)
    if not existing:
        return None
    try:
        live = paths.path_config(source)
    except ValueError:
        return None
    upstream = live.get("runOnDemand") or live.get("source")
    return name if upstream and upstream in (existing.get("runOnInit"), existing.get("source")) else None


async def prewarm_live(db: AsyncSession) -> dict[str, str]:
    """Keeps the wall stream of every enabled camera connected in the media gateway (see Settings.live_prewarm).
    Returns the state of each camera: warm | skipped | over_budget | blocked | error. Raises MediaGatewayError when
    the gateway cannot be reached. Also repeats a changed address or credential into the gateway."""
    if not get_settings().live_prewarm:
        return {}
    existing = await mediamtx_client.list_config_names("cam_")
    cameras = (await db.execute(select(Camera).order_by(Camera.created_at, Camera.id))).scalars().all()
    state: dict[str, str] = {}
    caps: dict[str, int] = {}     # warm streams a recorder may hold: one connection stays free for a camera opened full screen
    held: dict[str, int] = {}
    # A path left behind by a camera that no longer exists would dial its old address for ever.
    known = {s.media_path for cam in cameras for s in cam.streams}
    for name in sorted(existing - known):
        await mediamtx_client.delete_path(name)
    for cam in cameras:
        if not cam.enabled or not cam.verified:   # no one can open it: release the camera
            for s in cam.streams:
                if s.media_path in existing:
                    await mediamtx_client.delete_path(s.media_path)
            continue
        stream = pick_stream(cam, "auto")
        if stream is None or cam.status == "offline":   # an offline camera is picked up again when it is back
            continue
        try:   # a channel that is being recorded is already connected: the wall watches the recording's picture
            if cam.recorder_id and await recorded_path(cam, await resolve_camera_source(db, cam, stream)):
                if stream.media_path in existing:
                    await mediamtx_client.delete_path(stream.media_path)
                state[cam.id] = "warm"
                continue
        except (ssrf.TargetRejected, ValueError):
            pass   # reported below
        if cam.recorder_id:
            if cam.recorder_id not in caps:
                recorder = await db.get(Recorder, cam.recorder_id)
                caps[cam.recorder_id] = max(1, recorder.max_concurrent_streams - 1) if recorder else 0
            if held.get(cam.recorder_id, 0) >= caps[cam.recorder_id]:
                state[cam.id] = "over_budget"
                continue
        try:
            source = await resolve_camera_source(db, cam, stream)
            if not paths.prewarm_wanted(source):
                state[cam.id] = "skipped"
                continue
            await paths.ensure_path(stream.media_path, source, warm=True)
        except ssrf.TargetRejected as e:
            state[cam.id] = "blocked"
            log.warning("Live view of camera %s not kept connected: %s", cam.id, e.reason_code)
            continue
        except (ValueError, mediamtx_client.MediaGatewayError):   # e.g. a vendor-cloud stream that is not set up here
            state[cam.id] = "error"
            continue
        state[cam.id] = "warm"
        if cam.recorder_id:
            held[cam.recorder_id] = held.get(cam.recorder_id, 0) + 1
    return state


async def _open_session(db: AsyncSession, user: User, camera: Camera | None, quality: str,
                        known: dict[str, dict] | None = None, active: set[str] | None = None) -> tuple[dict, dict]:
    """Makes the camera's stream watchable. Returns (the answer for the browser, the audit event to write).
    known / active: the gateway's state when the caller has just read it for several cameras at once."""
    if not camera:
        raise api_error(404, "NOT_FOUND", "Camera not found")
    await ensure_site_access(db, user, camera.site_id)
    if not camera.enabled:
        raise api_error(409, "CAMERA_DISABLED", "This camera is disabled")
    stream = pick_stream(camera, quality)
    if not stream:
        raise api_error(409, "NO_STREAM", "This camera has no configured stream")

    try:
        source = await resolve_camera_source(db, camera, stream)
        path = await recorded_path(camera, source, known) or stream.media_path
        if path == stream.media_path:   # joining the recording's connection costs the recorder nothing
            if camera.recorder_id:
                await _check_recorder_budget(db, camera, stream, active)
            wall = pick_stream(camera, "auto")   # the stream a wall tile plays is kept connected; the main stream is not
            await paths.ensure_path(path, source, warm=bool(wall and wall.id == stream.id), known=known)
            if active is not None:
                active.add(path)   # counts against the recorder's limit for the cameras opened after it
    except ssrf.TargetRejected as e:
        raise api_error(403, e.reason_code, str(e)) from None
    except mediamtx_client.MediaGatewayError as e:
        raise api_error(503, "MEDIA_GATEWAY_UNAVAILABLE", str(e)) from None

    s = get_settings()
    token = create_playback_token(user.id, user.current_session_id, path)
    return {
        "whep_url": f"{s.media_webrtc_base}/{path}/whep?token={token}",
        "hls_url": f"{s.media_hls_base}/{path}/index.m3u8?token={token}",
        "token": token,
        "expires_in": s.playback_token_seconds,
        "quality": stream.label,
        "needs_transcode": stream.needs_transcode,
    }, {"action": "stream.session.created", "actor_id": user.id, "target_type": "camera", "target_id": camera.id,
        "detail": {"quality": stream.label}}


@router.post("/media/sessions")
async def create_media_session(body: MediaSessionIn, request: Request, user: User = Depends(require_roles(*VIEW)),
                               db: AsyncSession = Depends(get_db)):
    session, event = await _open_session(db, user, await db.get(Camera, body.camera_id), body.quality)
    await write_audit(**event, actor_ip=client_ip(request))
    return session


class MediaSessionBatchIn(BaseModel):
    camera_ids: list[str] = Field(min_length=1, max_length=64)
    quality: Literal["auto", "high", "low", "main", "sub"] = "auto"


@router.post("/media/sessions/batch")
async def create_media_sessions(body: MediaSessionBatchIn, request: Request, user: User = Depends(require_roles(*VIEW)),
                                db: AsyncSession = Depends(get_db)):
    """The streams of a whole camera wall in one request: the gateway is read once and the audit rows are written
    together, so twenty tiles do not wait behind each other. Every camera gets its own answer:
    {"sessions": {camera id: the answer of POST /media/sessions, or {"error": {status, reason_code, message}}}}."""
    ids = list(dict.fromkeys(body.camera_ids))
    cameras = {c.id: c for c in (await db.execute(select(Camera).where(Camera.id.in_(ids)))).scalars().all()}
    try:
        known, active = await asyncio.gather(mediamtx_client.list_configs(), mediamtx_client.list_active_paths())
    except mediamtx_client.MediaGatewayError as e:
        raise api_error(503, "MEDIA_GATEWAY_UNAVAILABLE", str(e)) from None
    sessions: dict[str, dict] = {}
    events: list[dict] = []
    ip = client_ip(request)
    for cid in ids:
        try:
            sessions[cid], event = await _open_session(db, user, cameras.get(cid), body.quality, known, active)
            events.append({**event, "actor_ip": ip})
        except HTTPException as e:
            detail = e.detail if isinstance(e.detail, dict) else {"reason_code": "ERROR", "message": str(e.detail)}
            sessions[cid] = {"error": {"status": e.status_code, **detail}}
    await write_audit_many(events)
    return {"sessions": sessions}


# ---- recorded playback from the device's own storage (nothing is recorded by this application) ----

PLAYBACK_WINDOW = timedelta(hours=1)     # one request plays at most this much; the viewer then asks for the next part


class PlaybackSessionIn(BaseModel):
    camera_id: str
    start: AwareDatetime


def playback_path(camera: Camera, user: User) -> str:
    """One gateway path per signed-in session and camera: seeking replaces it, so paths cannot pile up."""
    return f"pb_{camera.id.replace('-', '')}_{user.current_session_id.replace('-', '')[:12]}"


@router.post("/media/playback")
async def create_playback_session(body: PlaybackSessionIn, request: Request, user: User = Depends(require_roles(*VIEW)),
                                  db: AsyncSession = Depends(get_db)):
    camera = await db.get(Camera, body.camera_id)
    if not camera:
        raise api_error(404, "NOT_FOUND", "Camera not found")
    await ensure_site_access(db, user, camera.site_id)
    if not camera.enabled:
        raise api_error(409, "CAMERA_DISABLED", "This camera is disabled")
    if body.start >= utcnow():
        raise api_error(422, "INVALID_TIME", "Pick a time in the past")
    stream = next((s for s in camera.streams if s.label == "main"), None)
    end = body.start + PLAYBACK_WINDOW
    template = (playback_template(stream.source_uri_template, body.start, end)
                or hik_partner.playback_template(stream.source_uri_template, body.start, end)) if stream else None
    if not template:
        raise api_error(409, "PLAYBACK_UNSUPPORTED", "No playback method is known for this device. Recorded video can "
                        "be played from recorders whose brand has a playback URL pattern.")

    path = playback_path(camera, user)
    try:
        await paths.ensure_path(path, await resolve_camera_source(db, camera, stream, template))
    except ssrf.TargetRejected as e:
        raise api_error(403, e.reason_code, str(e)) from None
    except mediamtx_client.MediaGatewayError as e:
        raise api_error(503, "MEDIA_GATEWAY_UNAVAILABLE", str(e)) from None

    s = get_settings()
    token = create_playback_token(user.id, user.current_session_id, path)
    await write_audit(action="stream.playback.created", actor_id=user.id, actor_ip=client_ip(request),
                      target_type="camera", target_id=camera.id, detail={"start": body.start.isoformat()})
    return {
        "whep_url": f"{s.media_webrtc_base}/{path}/whep?token={token}",
        "hls_url": f"{s.media_hls_base}/{path}/index.m3u8?token={token}",
        "token": token,
        "expires_in": s.playback_token_seconds,
        "quality": "recorded",
        "needs_transcode": stream.needs_transcode,
    }


@router.delete("/media/playback/{camera_id}")
async def close_playback_session(camera_id: str, user: User = Depends(require_roles(*VIEW)),
                                 db: AsyncSession = Depends(get_db)):
    """Releases the recorder connection (and the credentialed gateway path) when the viewer leaves playback."""
    camera = await db.get(Camera, camera_id)
    if not camera:
        raise api_error(404, "NOT_FOUND", "Camera not found")
    await mediamtx_client.delete_path(playback_path(camera, user))
    return {"ok": True}
