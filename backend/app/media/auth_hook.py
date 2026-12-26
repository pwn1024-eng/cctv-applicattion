"""MediaMTX HTTP authentication callback (authMethod: http).

MediaMTX calls this for every read/publish. It is not routed through the public
proxy. A 2xx answer allows the action, anything else denies it.
"""
from __future__ import annotations

import hmac
from ipaddress import ip_address
from urllib.parse import parse_qs

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.rbac import load_active_session
from app.connections.resolver import load_secret
from app.core.config import get_settings
from app.core.db import get_db
from app.devices.models import Camera, CameraStream
from app.security.tokens import decode_token

router = APIRouter(tags=["internal"])


def _is_loopback(ip: str | None) -> bool:
    try:
        return ip_address((ip or "").strip("[]")).is_loopback
    except ValueError:
        return False


async def _push_key_ok(db: AsyncSession, path: str | None, body: dict) -> bool:
    """The key arrives as ?key= (RTMP, WHIP) or as the password (RTSP, SRT)."""
    key = (parse_qs(body.get("query") or "").get("key") or [None])[0] or body.get("password")
    if not key or not path:
        return False
    camera = (await db.execute(select(Camera).join(CameraStream, CameraStream.camera_id == Camera.id)
                               .where(CameraStream.media_path == path))).scalars().first()
    if not camera or not camera.enabled or (camera.protocol_profile or {}).get("adapter") != "push":
        return False
    stored = (await load_secret(db, camera.credential_id)).token
    return bool(stored) and hmac.compare_digest(stored.encode(), str(key).encode())


async def _hpnet_key_ok(db: AsyncSession, path: str | None, body: dict) -> bool:
    """The Windows HPNet bridge may publish only to an enabled Hik-Partner stream path."""
    key = (parse_qs(body.get("query") or "").get("key") or [None])[0] or body.get("password")
    if not key or not path:
        return False
    camera = (await db.execute(select(Camera).join(CameraStream, CameraStream.camera_id == Camera.id)
                               .where(CameraStream.media_path == path))).scalars().first()
    if not camera or not camera.enabled or (camera.protocol_profile or {}).get("adapter") != "hik_partner":
        return False
    expected = get_settings().hpnet_publish_token
    return bool(expected) and hmac.compare_digest(expected.encode(), str(key).encode())


@router.post("/internal/media/auth")
async def media_auth(request: Request, db: AsyncSession = Depends(get_db)):
    try:
        body = await request.json()
    except ValueError:
        return Response(status_code=400)
    action, path = body.get("action"), body.get("path")

    # On-demand FFmpeg transcodes publish from loopback. Remote publishers must be either an
    # authorized push-camera key for its path or the HPNet bridge key for a Hik-Partner path.
    if action == "publish":
        allowed = (_is_loopback(body.get("ip")) or await _push_key_ok(db, path, body)
                   or await _hpnet_key_ok(db, path, body))
        return Response(status_code=200 if allowed else 401)
    if action != "read":
        return Response(status_code=401)

    token = body.get("token") or (parse_qs(body.get("query") or "").get("token") or [None])[0] or body.get("password")
    claims = decode_token(token, "playback") if token else None
    if not claims or claims.get("path") != path or claims.get("act") != "read":
        return Response(status_code=401)
    # Revocation: a disabled user or revoked session fails here even with an unexpired token.
    if not await load_active_session(db, claims["sid"], claims["sub"]):
        return Response(status_code=401)
    return Response(status_code=200)
