"""Turns a stored camera stream into a ResolvedSource (credentials in memory only).

This is the only place where device credentials are decrypted for streaming.
The media module calls it and never reads the credentials table itself.
"""
from __future__ import annotations

from urllib.parse import quote

from sqlalchemy.ext.asyncio import AsyncSession

from app.adapters.base import ResolvedSource, Secret, fmt_host
from app.adapters.cloud import hik_partner
from app.core.config import get_settings
from app.devices.models import Camera, CameraStream, Credential, Site
from app.security import ssrf
from app.security.crypto import EncryptedSecret, decrypt_secret


async def site_cidrs(db: AsyncSession, site_id: str | None) -> list[str]:
    """Effective allow-list: global ALLOWED_CIDRS plus the site's own policy."""
    s = get_settings()
    cidrs = s.csv(s.allowed_cidrs)
    site = await db.get(Site, site_id) if site_id else None
    if site:
        cidrs += list(site.allowed_cidrs or [])
    return cidrs


async def load_secret(db: AsyncSession, credential_id: str | None) -> Secret:
    cred = await db.get(Credential, credential_id) if credential_id else None
    if not cred:
        return Secret()
    data = decrypt_secret(EncryptedSecret(cred.ciphertext, cred.nonce, cred.wrapped_dek, cred.key_version))
    return Secret(username=data.get("username"), password=data.get("password"), token=data.get("token"))


def build_source_url(template: str, ip: str, secret: Secret) -> str:
    url = template.replace("{host}", fmt_host(ip))
    if secret.username:
        userinfo = quote(secret.username, safe="") + ":" + quote(secret.password or "", safe="") + "@"
        scheme, rest = url.split("://", 1)
        url = f"{scheme}://{userinfo}{rest}"
    return url


async def resolve_camera_source(db: AsyncSession, camera: Camera, stream: CameraStream,
                                template: str | None = None) -> ResolvedSource:
    """template: another credential-free URL on the same device (recorded playback) instead of the live stream."""
    if (camera.protocol_profile or {}).get("adapter") == "push":
        return ResolvedSource(url="publisher")   # the camera publishes to the gateway; there is no address to dial
    if (template or stream.source_uri_template).startswith(hik_partner.SCHEME):
        # Reached through the vendor's cloud by serial number: no address on the device's network is dialled.
        secret = await load_secret(db, camera.credential_id)
        return ResolvedSource(url=hik_partner.source_url(template or stream.source_uri_template, camera.host, secret),
                              needs_transcode=stream.needs_transcode)
    # Re-validated on every resolve: the allow-list or DNS may have changed since onboarding.
    ip = await ssrf.validate_target(camera.host, await site_cidrs(db, camera.site_id))
    secret = await load_secret(db, camera.credential_id)
    s = get_settings()
    # Live main stream only: it is the one listened to (the camera view); wall tiles are silent sub streams.
    audio = (template is None and stream.label == "main"
             and (stream.audio_codec or "").lower() in s.csv(s.transcode_audio_codecs))
    return ResolvedSource(url=build_source_url(template or stream.source_uri_template, str(ip), secret),
                          transport="tcp", needs_transcode=stream.needs_transcode, audio_transcode=audio)
