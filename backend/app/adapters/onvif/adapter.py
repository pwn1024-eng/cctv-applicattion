"""ONVIF (Profile S) adapter using plain SOAP over httpx - no WSDL toolkit needed.

Flow: GetDeviceInformation -> GetCapabilities (media service address) ->
GetProfiles -> GetStreamUri. Profiles are grouped by video source, so a
recorder's channels appear as separate channels with main/sub streams.
"""
from __future__ import annotations

import base64
import hashlib
import os
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from urllib.parse import urlsplit
from xml.sax.saxutils import escape

import httpx

from app.adapters.base import (HOST, HTTP_PORTS, AdapterError, Capability, Channel, DeviceAdapter, ProbeResult, Secret,
                               StreamInfo, Target, form_field, fmt_host)
from app.adapters.rtsp_generic.client import RtspError, describe, parse_sdp
from app.core.config import get_settings

_ENVELOPE = (
    '<?xml version="1.0" encoding="UTF-8"?>'
    '<s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope" '
    'xmlns:tds="http://www.onvif.org/ver10/device/wsdl" xmlns:trt="http://www.onvif.org/ver10/media/wsdl" '
    'xmlns:tt="http://www.onvif.org/ver10/schema"><s:Header>{header}</s:Header><s:Body>{body}</s:Body></s:Envelope>'
)
_WSSE = "http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss"
_AUTH_MARKERS = ("notauthorized", "failedauthentication", "unauthorized", "not authorized", "sender not authorized")
_MAX_RESPONSE = 1_000_000
DEFAULT_MAX_CHANNELS = 16
HARD_MAX_CHANNELS = 64
_PTZ_NS = 'xmlns:tptz="http://www.onvif.org/ver20/ptz/wsdl"'
PTZ_MOVE_SECONDS = 5    # a move ends by itself after this long, in case the stop command never arrives


class OnvifError(AdapterError):
    pass


def _security_header(secret: Secret) -> str:
    if not secret.username:
        return ""
    nonce = os.urandom(16)
    created = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    digest = base64.b64encode(hashlib.sha1(nonce + created.encode() + (secret.password or "").encode()).digest()).decode()
    return (
        f'<wsse:Security s:mustUnderstand="1" xmlns:wsse="{_WSSE}-wssecurity-secext-1.0.xsd" '
        f'xmlns:wsu="{_WSSE}-wssecurity-utility-1.0.xsd"><wsse:UsernameToken>'
        f"<wsse:Username>{escape(secret.username)}</wsse:Username>"
        f'<wsse:Password Type="{_WSSE}-username-token-profile-1.0#PasswordDigest">{digest}</wsse:Password>'
        f'<wsse:Nonce EncodingType="{_WSSE}-soap-message-security-1.0#Base64Binary">{base64.b64encode(nonce).decode()}</wsse:Nonce>'
        f"<wsu:Created>{created}</wsu:Created></wsse:UsernameToken></wsse:Security>"
    )


def _local(el: ET.Element) -> str:
    return el.tag.rsplit("}", 1)[-1]


def _first(el: ET.Element | None, name: str) -> ET.Element | None:
    if el is None:
        return None
    return next((e for e in el.iter() if e is not el and _local(e) == name), None)


def _text(el: ET.Element | None, name: str) -> str | None:
    found = _first(el, name)
    return found.text.strip() if found is not None and found.text else None


def _int(value: str | None) -> int | None:
    try:
        return int(float(value)) if value else None
    except ValueError:
        return None


def parse_profiles(root: ET.Element) -> list[dict]:
    profiles = []
    for p in root.iter():
        if _local(p) != "Profiles" or not p.get("token"):
            continue
        encoder = _first(p, "VideoEncoderConfiguration")
        resolution = _first(encoder, "Resolution")
        profiles.append({
            "token": p.get("token"),
            "name": _text(p, "Name") or p.get("token"),
            "source": _text(_first(p, "VideoSourceConfiguration"), "SourceToken") or "default",
            "codec": {"h264": "h264", "h265": "h265", "jpeg": "mjpeg", "mpeg4": "mpeg4"}.get(
                (_text(encoder, "Encoding") or "").lower()),
            "width": _int(_text(resolution, "Width")),
            "height": _int(_text(resolution, "Height")),
            "fps": _int(_text(encoder, "FrameRateLimit")),
            "ptz": _first(p, "PTZConfiguration") is not None,
        })
    return profiles


def group_channels(profiles: list[dict]) -> list[list[dict]]:
    """One channel per video source; highest resolution first (main), next is sub."""
    by_source: dict[str, list[dict]] = {}
    for p in profiles:
        by_source.setdefault(p["source"], []).append(p)
    return [sorted(group, key=lambda p: (p["width"] or 0) * (p["height"] or 0), reverse=True)[:2]
            for group in by_source.values()]


def uri_to_template(uri: str) -> tuple[str, int, str] | None:
    """Device-reported stream URI -> (template, port, path). The host is discarded on
    purpose: we always connect to the validated target, never to an address the device names."""
    u = urlsplit(uri.strip())
    if u.scheme.lower() != "rtsp":
        return None
    try:
        port = u.port or 554
    except ValueError:
        return None
    path = (u.path or "/") + (f"?{u.query}" if u.query else "")
    return "rtsp://{host}:" + f"{port}{path}", port, path


class OnvifAdapter(DeviceAdapter):
    id = "onvif"
    priority = 10
    protocols = ("onvif", "rtsp")
    label = "ONVIF"
    description = ("The open standard most IP cameras and recorders support (Profile S/T). "
                   "ONVIF must be enabled on the device, often with its own ONVIF user.")
    fields = (HOST, form_field("port", "ONVIF port (optional)", "number", "80, 8000, 8080 or 8899"),
              form_field("username", "ONVIF username"), form_field("password", "ONVIF password", "password"))

    def _ports(self, target: Target) -> list[int]:
        open_ports = target.extra.get("open_ports", [])
        ports = [target.port] if target.port in HTTP_PORTS else []
        ports += [p for p in HTTP_PORTS if p in open_ports and p not in ports]
        return ports[:3]

    async def can_handle(self, target: Target) -> bool:
        return bool(self._ports(target))

    async def _call(self, client: httpx.AsyncClient, url: str, body: str, secret: Secret) -> ET.Element:
        payload = _ENVELOPE.format(header=_security_header(secret), body=body)
        try:
            r = await client.post(url, content=payload.encode(),
                                  headers={"Content-Type": "application/soap+xml; charset=utf-8"})
        except httpx.TimeoutException:
            raise OnvifError("TIMEOUT", "ONVIF service did not answer in time") from None
        except httpx.HTTPError:
            raise OnvifError("NETWORK_UNREACHABLE", "Could not connect to the ONVIF service") from None
        text = r.text[:_MAX_RESPONSE]
        lowered = text.lower()
        if r.status_code in (401, 403) or (r.status_code >= 400 and any(m in lowered for m in _AUTH_MARKERS)):
            raise OnvifError("AUTH_FAILED", "The device rejected the ONVIF credentials "
                             "(ONVIF users are often separate from web users; also check the device clock).")
        if r.status_code != 200 or "<!doctype" in lowered or "<!entity" in lowered:
            raise OnvifError("PROTOCOL_UNSUPPORTED", f"No ONVIF service at this address (HTTP {r.status_code})")
        try:
            return ET.fromstring(text)
        except ET.ParseError:
            raise OnvifError("PROTOCOL_UNSUPPORTED", "The device did not return a valid ONVIF response") from None

    def _client(self, secret: Secret) -> httpx.AsyncClient:
        auth = httpx.DigestAuth(secret.username, secret.password or "") if secret.username else None
        return httpx.AsyncClient(timeout=get_settings().probe_timeout_seconds, follow_redirects=False,
                                 trust_env=False, auth=auth)

    async def _discover(self, target: Target, secret: Secret, max_channels: int) -> tuple[dict, list[Channel]]:
        last: OnvifError | None = None
        async with self._client(secret) as client:
            for port in self._ports(target):
                base = f"http://{fmt_host(target.host)}:{port}"
                try:
                    info_root = await self._call(client, f"{base}/onvif/device_service", "<tds:GetDeviceInformation/>", secret)
                    if _first(info_root, "GetDeviceInformationResponse") is None:
                        raise OnvifError("PROTOCOL_UNSUPPORTED", "Unexpected ONVIF response")
                    info = {k: _text(info_root, k) for k in ("Manufacturer", "Model", "FirmwareVersion")}
                    caps = await self._call(client, f"{base}/onvif/device_service",
                                            "<tds:GetCapabilities><tds:Category>Media</tds:Category></tds:GetCapabilities>", secret)
                    xaddr = _text(_first(caps, "Media"), "XAddr") or ""
                    media_url = base + (urlsplit(xaddr).path or "/onvif/media_service")
                    profiles = parse_profiles(await self._call(client, media_url, "<trt:GetProfiles/>", secret))
                    channels: list[Channel] = []
                    for no, group in enumerate(group_channels(profiles)[:max_channels], start=1):
                        streams = []
                        for label, p in zip(("main", "sub"), group):
                            root = await self._call(
                                client, media_url,
                                "<trt:GetStreamUri><trt:StreamSetup><tt:Stream>RTP-Unicast</tt:Stream>"
                                "<tt:Transport><tt:Protocol>RTSP</tt:Protocol></tt:Transport></trt:StreamSetup>"
                                f"<trt:ProfileToken>{escape(p['token'])}</trt:ProfileToken></trt:GetStreamUri>", secret)
                            parsed = uri_to_template(_text(root, "Uri") or "")
                            if not parsed:
                                continue
                            tpl, rtsp_port, path = parsed
                            stream = StreamInfo(label, tpl, p["codec"], p["width"], p["height"], p["fps"])
                            await self._refine_with_sdp(target, secret, rtsp_port, path, stream)
                            streams.append(stream)
                        if streams:
                            channels.append(Channel(no, group[0]["name"] or f"Channel {no}", streams, online=True))
                    if not channels:
                        raise OnvifError("PROTOCOL_UNSUPPORTED", "ONVIF answered but exposes no RTSP media profiles")
                    return {**info, "onvif_port": port}, channels
                except OnvifError as e:
                    last = e
                    if e.reason_code == "AUTH_FAILED":
                        raise  # never retry a rejected credential on another port
        raise last or OnvifError("PROTOCOL_UNSUPPORTED", "No ONVIF service found")

    async def _refine_with_sdp(self, target: Target, secret: Secret, port: int, path: str, stream: StreamInfo) -> None:
        """ONVIF Media1 cannot report H.265; the SDP is the source of truth for codecs."""
        try:
            resp = await describe(target.host, port, path, secret.username, secret.password,
                                  timeout=get_settings().probe_timeout_seconds)
        except RtspError:
            return
        if resp.status == 200:
            sdp = parse_sdp(resp.body)
            stream.codec = sdp["codec"] or stream.codec
            stream.audio_codec = sdp["audio_codec"]

    async def probe(self, target: Target, secret: Secret) -> ProbeResult:
        try:
            info, channels = await self._discover(target, secret, max_channels=1)
        except OnvifError as e:
            return ProbeResult(False, e.reason_code, e.message)
        name = " ".join(v for v in (info.get("Manufacturer"), info.get("Model")) if v) or "ONVIF device"
        return ProbeResult(True, "OK", f"ONVIF device detected: {name}",
                           Capability("onvif", channels[0].streams), evidence={"device": info})

    async def list_channels(self, target: Target, secret: Secret) -> list[Channel]:
        limit = min(int(target.extra.get("max_channels") or DEFAULT_MAX_CHANNELS), HARD_MAX_CHANNELS)
        try:
            return (await self._discover(target, secret, max_channels=limit))[1]
        except OnvifError:
            return []

    async def ptz_service(self, target: Target, secret: Secret, channel_no: int = 1) -> dict | None:
        """Where a channel's pan / tilt / zoom is controlled: {"port", "path", "profile"}, or None when the
        device answers ONVIF but this channel cannot be moved. Raises OnvifError when ONVIF cannot be used."""
        last: OnvifError | None = None
        async with self._client(secret) as client:
            for port in self._ports(target):
                base = f"http://{fmt_host(target.host)}:{port}"
                try:
                    caps = await self._call(client, f"{base}/onvif/device_service",
                                            "<tds:GetCapabilities><tds:Category>All</tds:Category></tds:GetCapabilities>", secret)
                    if _first(caps, "GetCapabilitiesResponse") is None:
                        raise OnvifError("PROTOCOL_UNSUPPORTED", "Unexpected ONVIF response")
                    ptz_addr = _text(_first(caps, "PTZ"), "XAddr")
                    if not ptz_addr:
                        return None
                    media_addr = _text(_first(caps, "Media"), "XAddr") or ""
                    media_url = base + (urlsplit(media_addr).path or "/onvif/media_service")
                    profiles = parse_profiles(await self._call(client, media_url, "<trt:GetProfiles/>", secret))
                    sources = list(dict.fromkeys(p["source"] for p in profiles))   # channel order, as in group_channels()
                    if not 1 <= channel_no <= len(sources):
                        return None
                    token = next((p["token"] for p in profiles if p["source"] == sources[channel_no - 1] and p["ptz"]), None)
                    # As with stream URIs, only the path of the device-reported address is used.
                    return {"port": port, "path": urlsplit(ptz_addr).path or "/onvif/ptz_service", "profile": token} if token else None
                except OnvifError as e:
                    last = e
                    if e.reason_code == "AUTH_FAILED":
                        raise  # never retry a rejected credential on another port
        raise last or OnvifError("PROTOCOL_UNSUPPORTED", "No ONVIF service found")

    async def ptz(self, target: Target, secret: Secret, service: dict, pan: float = 0.0, tilt: float = 0.0,
                  zoom: float = 0.0) -> None:
        """Moves at the given speeds (-1..1; right, up and zoom-in are positive) until stopped, for at most
        PTZ_MOVE_SECONDS. All zero stops the movement. `service` comes from ptz_service(). Raises OnvifError."""
        token = f"<tptz:ProfileToken>{escape(service['profile'])}</tptz:ProfileToken>"
        if pan or tilt or zoom:
            velocity = (f'<tt:PanTilt x="{pan:.2f}" y="{tilt:.2f}"/>' if pan or tilt else "") + (
                f'<tt:Zoom x="{zoom:.2f}"/>' if zoom else "")
            body = (f"<tptz:ContinuousMove {_PTZ_NS}>{token}<tptz:Velocity>{velocity}</tptz:Velocity>"
                    f"<tptz:Timeout>PT{PTZ_MOVE_SECONDS}S</tptz:Timeout></tptz:ContinuousMove>")
        else:
            body = f"<tptz:Stop {_PTZ_NS}>{token}<tptz:PanTilt>true</tptz:PanTilt><tptz:Zoom>true</tptz:Zoom></tptz:Stop>"
        async with self._client(secret) as client:
            await self._call(client, f"http://{fmt_host(target.host)}:{service['port']}{service['path']}", body, secret)
