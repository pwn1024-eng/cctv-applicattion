"""Adapter contract. Core code depends only on this module.

Adapters describe streams as *credential-free templates* such as
``rtsp://{host}:554/Streaming/Channels/101``. The core resolver
(app.connections.resolver) re-validates the host, pins the IP and injects the
decrypted credentials only in memory, right before handing the source to
MediaMTX. Adapters never store or return credentials.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import AsyncIterator

HTTP_PORTS = (80, 8000, 8080, 8899)


def form_field(key: str, label: str, type: str = "text", placeholder: str = "", required: bool = False,
          options: list[dict] | None = None, camera_only: bool = False) -> dict:
    """One input of a connection method in the Add Device wizard.
    key: the request field it fills (host, port, rtsp_port, username, password, vendor_hint, rtsp_path, url).
    type: text | number | password | brand (pick or type a brand) | select (options: [{value, label}])."""
    return {"key": key, "label": label, "type": type, "placeholder": placeholder, "required": required,
            "options": options or [], "camera_only": camera_only}


HOST = form_field("host", "IP address or hostname", placeholder="192.168.1.50", required=True)
USERNAME = form_field("username", "Username")
PASSWORD = form_field("password", "Password", "password")
RTSP_PORTS = (554, 8554, 10554, 5544, 7070)


@dataclass
class Target:
    host: str                       # already validated + pinned IP
    port: int | None                # port supplied by the user, if any
    use_tls: bool = False
    extra: dict = field(default_factory=dict)   # open_ports, rtsp_path, vendor_hint, max_channels...


@dataclass
class Secret:                       # only exists in backend memory
    username: str | None = None
    password: str | None = None
    token: str | None = None


@dataclass
class StreamInfo:
    label: str                      # main | sub
    uri: str                        # credential-free template, "{host}" placeholder
    codec: str | None = None
    width: int | None = None
    height: int | None = None
    fps: float | None = None
    audio_codec: str | None = None


@dataclass
class Capability:
    protocol: str                   # rtsp | onvif | http_api | sdk | cloud | push
    streams: list[StreamInfo]
    supports_ptz: bool = False
    supports_playback: bool = False
    supports_snapshot: bool = False
    supports_events: bool = False


@dataclass
class Channel:
    channel_no: int
    name: str
    streams: list[StreamInfo]
    online: bool | None = None


@dataclass
class ProbeResult:
    ok: bool
    reason_code: str                # OK | NETWORK_UNREACHABLE | AUTH_FAILED | TIMEOUT |
                                    # PROTOCOL_UNSUPPORTED | VENDOR_AUTH_REQUIRED |
                                    # CONNECTOR_REQUIRED | CODEC_UNSUPPORTED | RATE_LIMITED
    message: str
    capability: Capability | None = None
    # evidence["target_extra"] (dict) is merged into Target.extra before list_channels().
    evidence: dict = field(default_factory=dict)


@dataclass
class ResolvedSource:
    """Final source for MediaMTX. Contains credentials; in memory only."""
    url: str
    transport: str = "tcp"
    needs_transcode: bool = False
    audio_transcode: bool = False   # the picture plays as it is, the sound needs converting for WebRTC


class AdapterError(Exception):
    """Raised by an adapter's optional capabilities (PTZ, snapshot) with one of the ProbeResult reason codes."""

    def __init__(self, reason_code: str, message: str):
        super().__init__(message)
        self.reason_code, self.message = reason_code, message


class DeviceAdapter(ABC):
    id: str = ""                    # "onvif", "rtsp_generic", "vendor_x"
    priority: int = 100             # lower = tried first
    protocols: tuple[str, ...] = ()
    requires_vendor_authorization: bool = False
    version: str = "1.0"
    # Add Device wizard: an adapter with a label is offered as a connection method, and `fields`
    # lists the inputs it needs, each with its own label (see form_field()).
    label: str = ""
    description: str = ""
    fields: tuple[dict, ...] = (HOST, form_field("port", "Port (optional)", "number"), USERNAME, PASSWORD)
    tests_connection: bool = True   # False: nothing to test, the wizard saves directly (push ingest)

    @abstractmethod
    async def can_handle(self, target: Target) -> bool: ...

    @abstractmethod
    async def probe(self, target: Target, secret: Secret) -> ProbeResult: ...

    @abstractmethod
    async def list_channels(self, target: Target, secret: Secret) -> list[Channel]: ...

    # optional capabilities
    async def snapshot(self, *a, **k) -> bytes: raise NotImplementedError
    async def ptz(self, *a, **k) -> None: raise NotImplementedError
    async def events(self, *a, **k) -> AsyncIterator[dict]: raise NotImplementedError


def fmt_host(host: str) -> str:
    return f"[{host}]" if ":" in host and not host.startswith("[") else host


def rtsp_port_for(target: Target) -> int | None:
    """RTSP port to try: the user's port unless it is clearly an HTTP port, else a well-known open one."""
    if target.port and target.port not in HTTP_PORTS and target.port != 443:
        return target.port
    open_ports = target.extra.get("open_ports", [])
    return next((p for p in RTSP_PORTS if p in open_ports), None)
