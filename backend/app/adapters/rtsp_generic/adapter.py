from __future__ import annotations

from app.adapters.base import (Capability, Channel, DeviceAdapter, ProbeResult, Secret, StreamInfo, Target,
                               rtsp_port_for)
from app.adapters.rtsp_generic.client import RtspError, describe, parse_sdp
from app.core.config import get_settings

AUTH_STATUSES = (401, 403)


def template(port: int, path: str) -> str:
    return "rtsp://{host}:" + f"{port}{path}"


async def describe_stream(target: Target, secret: Secret, port: int, path: str, label: str) -> tuple[int, StreamInfo | None]:
    """Returns (rtsp_status, StreamInfo when status is 200). Raises RtspError on transport problems."""
    resp = await describe(target.host, port, path, secret.username, secret.password,
                          timeout=get_settings().probe_timeout_seconds)
    if resp.status != 200:
        return resp.status, None
    sdp = parse_sdp(resp.body)
    return 200, StreamInfo(label=label, uri=template(port, path), codec=sdp["codec"], width=sdp["width"],
                           height=sdp["height"], fps=sdp["fps"], audio_codec=sdp["audio_codec"])


def auth_failed(secret: Secret) -> ProbeResult:
    msg = ("The device rejected the username/password." if secret.username
           else "The device requires a username and password.")
    return ProbeResult(False, "AUTH_FAILED", msg)


class RtspGenericAdapter(DeviceAdapter):
    """A single RTSP URL: the path the user supplied, or the server root."""
    id = "rtsp_generic"
    priority = 20
    protocols = ("rtsp",)

    async def can_handle(self, target: Target) -> bool:
        return rtsp_port_for(target) is not None

    async def probe(self, target: Target, secret: Secret) -> ProbeResult:
        port = rtsp_port_for(target)
        path = target.extra.get("rtsp_path") or "/"
        try:
            status, stream = await describe_stream(target, secret, port, path, "main")
        except RtspError as e:
            return ProbeResult(False, e.reason_code, e.message)
        if status in AUTH_STATUSES:
            return auth_failed(secret)
        if not stream:
            return ProbeResult(False, "PROTOCOL_UNSUPPORTED",
                               f"RTSP answered {status} for path '{path}'. Check the stream path.")
        return ProbeResult(True, "OK", f"RTSP stream found at '{path}'", Capability("rtsp", [stream]),
                           evidence={"rtsp_port": port})

    async def list_channels(self, target: Target, secret: Secret) -> list[Channel]:
        result = await self.probe(target, secret)
        return [Channel(1, "Channel 1", result.capability.streams, online=True)] if result.ok else []
