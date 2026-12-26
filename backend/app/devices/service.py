from __future__ import annotations

import re
from ipaddress import ip_network
from urllib.parse import unquote, urlsplit

from sqlalchemy.ext.asyncio import AsyncSession

from app.adapters.base import Channel, Secret
from app.adapters.cloud import hik_partner
from app.adapters.stream_url.adapter import DEFAULT_PORTS
from app.adapters.vendor_http.adapter import playback_supported
from app.connections.detection import needs_transcode
from app.connections.registry import registry
from app.core.errors import api_error
from app.devices.models import Camera, CameraStream, Credential, Recorder, Site
from app.devices.schemas import DeviceTestIn
from app.security.crypto import encrypt_secret

_HOST = re.compile(r"^[A-Za-z0-9.\-:\[\]]{1,253}$")


def normalize_input(body: DeviceTestIn) -> tuple[str, int | None, Secret, dict]:
    """host, port, secret, adapter extras - from separate fields or a pasted RTSP URL."""
    host, port, path = body.host, body.port, body.rtsp_path
    username = body.username or None
    password = body.password.get_secret_value() if body.password else None
    method = body.method if body.method and body.method != "auto" else None
    stream = None
    if body.rtsp_url or body.stream_url:
        try:
            u = urlsplit((body.stream_url or body.rtsp_url).strip())
            url_port = u.port
        except ValueError:
            raise api_error(422, "INVALID_URL", "The RTSP URL is not valid") from None
        scheme = u.scheme.lower()
        if body.stream_url and u.hostname and scheme in DEFAULT_PORTS:
            method, stream = "stream_url", {"scheme": scheme, "port": url_port or DEFAULT_PORTS[scheme], "hostname": u.hostname}
        elif scheme != "rtsp" or not u.hostname:
            raise api_error(422, "INVALID_URL", "Enter a URL that starts with rtsp://, rtmp://, rtmps://, http:// or https://"
                            if body.stream_url else "Enter a URL that starts with rtsp://")
        elif body.stream_url:
            method = "rtsp_generic"
        host, port = u.hostname, (stream or {}).get("port") or url_port or 554
        path = (u.path or "/") + (f"?{u.query}" if u.query else "")
        if u.username:
            username, password = unquote(u.username), unquote(u.password or "")
    host = (host or "").strip()
    if not host or not _HOST.match(host):
        raise api_error(422, "INVALID_HOST", "Enter a valid IP address or hostname")
    if path and not path.startswith("/"):
        path = "/" + path
    if path and re.search(r"[\s{}]", path):
        raise api_error(422, "INVALID_PATH", "The stream path contains invalid characters")
    if method and not registry.get(method):
        raise api_error(422, "UNKNOWN_METHOD", "This connection method is not available on this server")
    extra = {"vendor_hint": body.vendor_hint, "rtsp_path": path or None, "max_channels": body.max_channels,
             "method": method, "stream": stream, "rtsp_port": body.rtsp_port}
    return host, port, Secret(username=username, password=password), extra


def validate_cidrs(cidrs: list[str]) -> list[str]:
    out = []
    for c in cidrs:
        try:
            out.append(str(ip_network(c.strip(), strict=False)))
        except ValueError:
            raise api_error(422, "INVALID_CIDR", f"'{c}' is not a valid CIDR (example: 192.168.1.0/24)") from None
    return out


def store_credential(db: AsyncSession, secret: Secret) -> Credential | None:
    if not (secret.username or secret.password or secret.token):
        return None
    enc = encrypt_secret({"username": secret.username, "password": secret.password, "token": secret.token})
    cred = Credential(ciphertext=enc.ciphertext, nonce=enc.nonce, wrapped_dek=enc.wrapped_dek, key_version=enc.key_version)
    db.add(cred)
    return cred


def rotate_credential(cred: Credential, secret: Secret) -> None:
    """Re-encrypts an existing credential row in place, so every device that shares it keeps its reference."""
    from app.core.db import utcnow

    enc = encrypt_secret({"username": secret.username, "password": secret.password, "token": secret.token})
    cred.ciphertext, cred.nonce, cred.wrapped_dek, cred.key_version = enc.ciphertext, enc.nonce, enc.wrapped_dek, enc.key_version
    cred.rotated_at = utcnow()


def sync_streams(cam: Camera, channel: Channel) -> None:
    """Makes the camera's streams match a detected channel. Existing rows are updated in place
    (media_path is unique per camera + label), new labels are added and vanished ones removed."""
    current = {s.label: s for s in cam.streams}
    cam.needs_transcode = False
    for s in channel.streams:
        row = current.pop(s.label, None)
        if row is None:
            row = CameraStream(label=s.label, media_path=f"cam_{cam.id.replace('-', '')}_{s.label}")
            cam.streams.append(row)
        row.source_uri_template, row.codec, row.width, row.height = s.uri, s.codec, s.width, s.height
        row.fps, row.audio_codec, row.needs_transcode = s.fps, s.audio_codec, needs_transcode(s.codec)
        cam.needs_transcode = cam.needs_transcode or row.needs_transcode
    for row in current.values():
        cam.streams.remove(row)


def build_camera(*, name: str, site_id: str, host: str, port: int | None, channel: Channel, adapter_id: str | None,
                 credential_id: str | None, recorder_id: str | None = None, location_id: str | None = None,
                 verified: bool = True) -> Camera:
    from app.core.db import new_id

    cam = Camera(id=new_id(), name=name, site_id=site_id, host=host, port=port, recorder_id=recorder_id,
                 channel_no=channel.channel_no if recorder_id else None, location_id=location_id,
                 credential_id=credential_id, protocol_profile={"adapter": adapter_id}, verified=verified)
    sync_streams(cam, channel)
    return cam


# ---- response serialisers: explicit whitelists, no credential or source URI fields ----

def site_out(s: Site) -> dict:
    return {"id": s.id, "name": s.name, "address": s.address, "timezone": s.timezone, "allowed_cidrs": s.allowed_cidrs or []}


def camera_out(c: Camera) -> dict:
    return {
        "id": c.id, "name": c.name, "site_id": c.site_id, "recorder_id": c.recorder_id, "channel_no": c.channel_no,
        "location_id": c.location_id, "host": c.host, "port": c.port, "status": c.status, "last_seen_at": c.last_seen_at,
        "needs_transcode": c.needs_transcode, "enabled": c.enabled, "verified": c.verified,
        "adapter": (c.protocol_profile or {}).get("adapter"),
        # recorded playback from the device's own storage is possible (a known playback URL pattern exists)
        "playback": any(s.label == "main" and (playback_supported(s.source_uri_template)
                                               or hik_partner.playback_supported(s.source_uri_template)) for s in c.streams),
        "streams": [{"label": s.label, "codec": s.codec, "width": s.width, "height": s.height, "fps": s.fps,
                     "audio_codec": s.audio_codec, "needs_transcode": s.needs_transcode} for s in c.streams],
    }


def recorder_out(r: Recorder, channel_count: int = 0) -> dict:
    return {"id": r.id, "name": r.name, "site_id": r.site_id, "building_id": r.building_id, "vendor": r.vendor,
            "model": r.model, "host": r.host, "port": r.port, "status": r.status, "last_seen_at": r.last_seen_at,
            "adapter": (r.protocol_profile or {}).get("adapter"),
            "max_concurrent_streams": r.max_concurrent_streams, "channel_count": channel_count}
