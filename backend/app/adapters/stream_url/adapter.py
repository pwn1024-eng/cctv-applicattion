"""A pasted stream URL that is not RTSP: RTMP(S), HLS (.m3u8) or HTTP MJPEG.

The media gateway pulls the URL as it is, so there is nothing to discover. Used only when the
wizard sends a stream URL, never by auto-detect.

TLS sources (rtmps, https) keep their hostname in the stored template because the certificate is
checked against it; the gateway then resolves the name itself. Plain sources use the pinned-IP
"{host}" placeholder like every other adapter.
"""
from __future__ import annotations

import httpx

from app.adapters.base import Capability, Channel, DeviceAdapter, ProbeResult, Secret, StreamInfo, Target, form_field, fmt_host
from app.adapters.rtsp_generic.adapter import auth_failed
from app.core.config import get_settings

DEFAULT_PORTS = {"rtmp": 1935, "rtmps": 443, "http": 80, "https": 443}
_TLS = ("rtmps", "https")
_HEAD_BYTES = 512


def stream_template(stream: dict, path: str) -> str:
    """Credential-free source template for a parsed URL ({"scheme", "port", "hostname"})."""
    host = fmt_host(stream["hostname"]) if stream["scheme"] in _TLS else "{host}"
    return f"{stream['scheme']}://{host}:{stream['port']}{path}"


class StreamUrlAdapter(DeviceAdapter):
    id = "stream_url"
    priority = 40
    protocols = ("rtsp", "rtmp", "hls", "mjpeg")
    label = "Stream URL"
    description = ("Paste the full stream address: rtsp://, rtmp://, rtmps://, an HLS playlist "
                   "(http(s)://.../index.m3u8) or an HTTP MJPEG stream.")
    fields = (form_field("url", "Stream URL", placeholder="rtsp://…   rtmp://…   https://…/index.m3u8", required=True),
              form_field("username", "Username (if not in the URL)"), form_field("password", "Password (if not in the URL)", "password"))

    async def can_handle(self, target: Target) -> bool:
        return bool(target.extra.get("stream"))

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=get_settings().probe_timeout_seconds, follow_redirects=False, trust_env=False)

    async def _fetch(self, client: httpx.AsyncClient, url: str, headers: dict, auth) -> tuple[int, str, str, bytes]:
        """(status, content type, auth challenge, first bytes). An endless MJPEG body is never read to its end."""
        head = b""
        async with client.stream("GET", url, headers=headers, auth=auth) as r:
            if r.status_code == 200:
                async for chunk in r.aiter_bytes():
                    head += chunk
                    if len(head) >= _HEAD_BYTES:
                        break
            return (r.status_code, r.headers.get("content-type", "").lower(),
                    r.headers.get("www-authenticate", "").lower(), head[:_HEAD_BYTES])

    async def probe(self, target: Target, secret: Secret) -> ProbeResult:
        stream = target.extra["stream"]
        scheme, port = stream["scheme"], stream["port"]
        path = target.extra.get("rtsp_path") or "/"
        if port not in target.extra.get("open_ports", []):
            return ProbeResult(False, "NETWORK_UNREACHABLE", f"Port {port} is not reachable on this host.")
        info = StreamInfo("main", stream_template(stream, path))
        if scheme.startswith("rtmp"):
            return ProbeResult(True, "OK", f"{scheme.upper()} port {port} is reachable. The stream itself is "
                               "checked when it is first viewed.", Capability("rtmp", [info]))

        # https must be addressed by name (certificate); http goes to the validated IP with the original Host.
        host = stream["hostname"] if scheme == "https" else target.host
        url = f"{scheme}://{fmt_host(host)}:{port}{path}"
        headers = {"Host": f"{fmt_host(stream['hostname'])}:{port}"}
        try:
            async with self._client() as client:
                status, ctype, challenge, head = await self._fetch(client, url, headers, None)
                if status == 401 and secret.username:   # one authenticated attempt only (lockout safety)
                    cls = httpx.DigestAuth if "digest" in challenge else httpx.BasicAuth
                    status, ctype, _, head = await self._fetch(client, url, headers, cls(secret.username, secret.password or ""))
        except httpx.TimeoutException:
            return ProbeResult(False, "TIMEOUT", "The stream URL did not answer in time.")
        except httpx.HTTPError:
            return ProbeResult(False, "NETWORK_UNREACHABLE", "Could not connect to the stream URL.")
        if status in (401, 403):
            return auth_failed(secret)
        if status != 200:
            return ProbeResult(False, "PROTOCOL_UNSUPPORTED", f"The stream URL answered HTTP {status}. Check the address "
                               "(redirects are not followed; enter the final URL).")
        if "multipart/x-mixed-replace" in ctype:
            info.codec = "mjpeg"
            return ProbeResult(True, "OK", "HTTP MJPEG stream found.", Capability("mjpeg", [info]))
        if "mpegurl" in ctype or head.lstrip().startswith(b"#EXTM3U"):
            return ProbeResult(True, "OK", "HLS playlist found.", Capability("hls", [info]))
        return ProbeResult(False, "PROTOCOL_UNSUPPORTED",
                           "The URL is reachable but is neither an HLS playlist (.m3u8) nor an MJPEG stream.")

    async def list_channels(self, target: Target, secret: Secret) -> list[Channel]:
        result = await self.probe(target, secret)
        return [Channel(1, "Channel 1", result.capability.streams, online=True)] if result.ok else []
