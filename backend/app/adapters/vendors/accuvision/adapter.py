"""Accuvision DVR / NVR (AHB-xxxx series): the ZView OEM recorder platform.

What was verified on an Accuvision AHB-8408HGB-AI and in that platform's own web client (js/main.js, js/class.js):

* Web server "Boa/0.94.14rc21" on the HTTP port. The device API lives beside the web pages and is protected
  with HTTP Basic authentication (``WWW-Authenticate: Basic realm="IP-Camera"``). The client's own calls:
    GET  /System/DeviceInfo        XML with VideoInputChannels, AlarmInputChannels, AlarmOutputChannels, TwoWayAudio
    GET  /Network/Port             XML <Port><Command>6060</Command><Media>6066</Media> ...
    GET  /Pictures/{ch}/OSD        XML OSD/DisplayName/Name = the channel's name (ch is 1-based)
    GET  /Config.json              JSON DeviceType, Channel.IP, Channel.Analog, P2P.UID
    PUT  /PTZ/{ch}/{TurnUp|TurnDown|TurnLeft|TurnRight|ZoomIn|ZoomOut|FocusNear|FocusFar|ApertureBigger|ApertureSmaller}
         body "Param1=1&Param2=<speed 1..10>" starts a movement, "Param1=0&Param2=..." stops it
    Errors come back as <ResponseStatus><statusCode> (0 = OK, -17 = wrong password).
* The web client's own video goes through an ActiveX control ("dvrocx" / VideoPlugNVR.exe) over the private
  protocol on the Command (6060) and Media (6066) ports. Live video is taken from the platform's RTSP server first,
  which streams ``rtsp://host:554/live/{ch-1}/main`` and ``.../sub`` (documented for the Escam PVR008 of the same
  platform); it is only used after the recorder has answered a DESCRIBE for that exact URL. When RTSP is switched off
  on the recorder (the tested unit had port 554 closed) the adapter falls back to ONVIF on the web port and, failing
  that, to the private protocol itself (see p6s.py), which needs nothing switched on at the recorder.
* Snapshots: GET /Snapshot/{ch}/{stream}/RemoteImageCaptureV2?ImageFormat=jpg (platform documented); the answer is
  accepted only when it is a JPEG image.

No recorded-playback URL is known for this platform (its client plays back through the ActiveX control), so the
camera view's Playback tab stays off for these channels.
"""
from __future__ import annotations

import asyncio
import json
import xml.etree.ElementTree as ET

import httpx

from app.adapters.base import (HOST, HTTP_PORTS, AdapterError, Capability, Channel, DeviceAdapter, ProbeResult, Secret,
                               StreamInfo, Target, form_field, fmt_host)
from app.adapters.onvif.adapter import OnvifAdapter, OnvifError, _int, _local, _text
from app.adapters.rtsp_generic.adapter import AUTH_STATUSES, auth_failed, describe_stream
from app.adapters.rtsp_generic.client import RtspError
from app.adapters.vendor_http.adapter import DEFAULT_MAX_CHANNELS, HARD_MAX_CHANNELS
from app.adapters.vendors.accuvision import p6s
from app.core.config import get_settings

ADAPTER_ID = "accuvision"
VENDORS = ("accuvision", "zview")
DEFAULT_RTSP_PORT = 554
_MAX_RESPONSE = 1_000_000
# The platform's RTSP paths for channel `ch` (1-based). Both spellings have been seen on this platform.
_RTSP_PATHS = {"main": ("/live/{c}/main", "/live/{c}/MAIN"), "sub": ("/live/{c}/sub", "/live/{c}/SUB")}
_MODEL_TAGS = ("Model", "model", "DeviceModel", "deviceModel", "DeviceType", "deviceType", "ModelName")
_FIRMWARE_TAGS = ("FirmwareVersion", "firmwareVersion", "SoftwareVersion", "softwareVersion", "Version")
_SERIAL_TAGS = ("SerialNumber", "serialNumber", "DeviceSN", "SN")
# pan / tilt / zoom speed sign -> the platform's PTZ command; speeds are sent as 1..10
_PTZ_COMMANDS = (("pan", "TurnRight", "TurnLeft"), ("tilt", "TurnUp", "TurnDown"), ("zoom", "ZoomIn", "ZoomOut"))
_PTZ_ALL = tuple(cmd for _, pos, neg in _PTZ_COMMANDS for cmd in (pos, neg))
_moving: dict[tuple[str, int], set[str]] = {}   # (host, channel) -> commands started from here and not yet stopped


def _xml(text: str) -> ET.Element | None:
    if "<!doctype" in text.lower() or "<!entity" in text.lower():
        return None
    try:
        return ET.fromstring(text)
    except ET.ParseError:
        return None


def _first_text(root: ET.Element | None, names: tuple[str, ...]) -> str | None:
    if root is None:
        return None
    for name in names:
        value = _text(root, name)
        if value:
            return value
    return None


def parse_device_info(text: str) -> dict | None:
    """/System/DeviceInfo -> device description, or None when the answer is not this platform's XML."""
    root = _xml(text)
    if root is None or _local(root) == "ResponseStatus" or _first(root, "VideoInputChannels") is None:
        return None
    return {"Manufacturer": "Accuvision", "Model": _first_text(root, _MODEL_TAGS),
            "FirmwareVersion": _first_text(root, _FIRMWARE_TAGS), "SerialNumber": _first_text(root, _SERIAL_TAGS),
            "channels": _int(_text(root, "VideoInputChannels")) or 0,
            "alarm_inputs": _int(_text(root, "AlarmInputChannels")) or 0,
            "two_way_audio": (_text(root, "TwoWayAudio") or "").lower() in ("true", "1", "yes")}


def _first(root: ET.Element, name: str) -> ET.Element | None:
    return next((e for e in root.iter() if _local(e) == name), None)


def parse_ports(text: str) -> dict[str, int]:
    """/Network/Port -> {"command": 6060, "media": 6066, "rtsp": 554, ...}: every numeric child of <Port>."""
    root = _xml(text)
    out: dict[str, int] = {}
    for el in (root.iter() if root is not None else ()):
        value = _int((el.text or "").strip())
        if value and not list(el):
            out[_local(el).lower()] = value
    return out


def parse_osd_name(text: str) -> str | None:
    root = _xml(text)
    return _text(_first(root, "DisplayName"), "Name") if root is not None and _first(root, "DisplayName") is not None else None


def parse_config_json(text: str) -> dict:
    """/Config.json -> {"DeviceType", "ip_channels", "analog_channels"} (every field optional)."""
    try:
        data = json.loads(text)
    except ValueError:
        return {}
    if not isinstance(data, dict):
        return {}
    channel = data.get("Channel") if isinstance(data.get("Channel"), dict) else {}
    return {"DeviceType": data.get("DeviceType"), "ip_channels": _int(str(channel.get("IP", "")) or None),
            "analog_channels": _int(str(channel.get("Analog", "")) or None)}


def _speed(value: float) -> int:
    return max(1, min(10, round(abs(value) * 10)))


class AccuvisionAdapter(DeviceAdapter):
    id = ADAPTER_ID
    priority = 16                   # right after the other vendor HTTP APIs; only runs when chosen or hinted
    protocols = ("http_api", "rtsp")
    label = "Accuvision DVR / NVR"
    description = ("Accuvision (ZView platform) recorders: signs in to the recorder's web API for the model, the channel "
                   "count and the channel names, then streams over RTSP (enable RTSP in the recorder's network "
                   "settings; when RTSP and ONVIF are off, its own private protocol on ports 6060 / 6066 is used).")
    fields = (HOST, form_field("port", "Web / API port (optional)", "number", "80"),
              form_field("rtsp_port", "RTSP port (optional)", "number", str(DEFAULT_RTSP_PORT)),
              form_field("username", "Recorder username"), form_field("password", "Recorder password", "password"))

    async def can_handle(self, target: Target) -> bool:
        return target.extra.get("method") == self.id or (target.extra.get("vendor_hint") or "").strip().lower() in VENDORS

    # ---- HTTP API ----

    def _ports(self, target: Target) -> list[int]:
        """The web port entered in the wizard, else the usual HTTP ports that are open (80 first)."""
        open_ports = target.extra.get("open_ports", [])
        ports = [target.port] if target.port else []
        return (ports + [p for p in HTTP_PORTS if p in open_ports and p not in ports])[:3]

    def _client(self, secret: Secret) -> httpx.AsyncClient:
        # Basic is what the recorder asks for (its realm is "IP-Camera"); sent up front so one attempt is one attempt.
        auth = httpx.BasicAuth(secret.username, secret.password or "") if secret.username else None
        return httpx.AsyncClient(timeout=get_settings().probe_timeout_seconds, follow_redirects=False,
                                 trust_env=False, auth=auth)

    @staticmethod
    def _url(target: Target, port: int, path: str) -> str:
        return f"http://{fmt_host(target.host)}:{port}{path}"

    async def _get(self, client: httpx.AsyncClient, target: Target, port: int, path: str) -> httpx.Response:
        return await client.get(self._url(target, port, path), headers={"If-Modified-Since": "0"})

    async def _identify(self, target: Target, secret: Secret) -> tuple[int, dict, dict[str, int]] | ProbeResult:
        """(web port, device info, device ports) or the failed ProbeResult. One sign-in attempt per port."""
        ports = self._ports(target)
        if not ports:
            return ProbeResult(False, "PROTOCOL_UNSUPPORTED", "No web port is open on this device, so its API cannot be reached.")
        failure = ("PROTOCOL_UNSUPPORTED", "The web port answered, but not with the Accuvision recorder API.")
        async with self._client(secret) as client:
            for port in ports:
                try:
                    r = await self._get(client, target, port, "/System/DeviceInfo")
                except httpx.TimeoutException:
                    failure = ("TIMEOUT", "The recorder's web API did not answer in time.")
                    continue
                except httpx.HTTPError:
                    failure = ("NETWORK_UNREACHABLE", "Could not connect to the recorder's web API.")
                    continue
                if r.status_code in AUTH_STATUSES:
                    return auth_failed(secret)   # never retry a rejected credential on another port
                info = parse_device_info(r.text[:_MAX_RESPONSE]) if r.status_code == 200 else None
                if not info:
                    continue
                device_ports: dict[str, int] = {}
                try:   # the rest is optional detail; the device has already accepted the credentials
                    r = await self._get(client, target, port, "/Network/Port")
                    if r.status_code == 200:
                        device_ports = parse_ports(r.text[:_MAX_RESPONSE])
                    if not info.get("Model"):
                        r = await self._get(client, target, port, "/Config.json")
                        if r.status_code == 200:
                            info["Model"] = parse_config_json(r.text[:_MAX_RESPONSE]).get("DeviceType")
                except httpx.HTTPError:
                    pass
                return port, info, device_ports
        return ProbeResult(False, *failure)

    async def _channel_name(self, client: httpx.AsyncClient, target: Target, port: int, ch: int) -> str | None:
        try:
            r = await self._get(client, target, port, f"/Pictures/{ch}/OSD")
        except httpx.HTTPError:
            return None
        return parse_osd_name(r.text[:_MAX_RESPONSE]) if r.status_code == 200 else None

    # ---- video ----

    def _rtsp_port(self, target: Target, device_ports: dict[str, int]) -> int:
        """The RTSP port entered in the wizard, else the one the recorder reports, else the platform default."""
        return int(target.extra.get("rtsp_port") or device_ports.get("rtsp") or DEFAULT_RTSP_PORT)

    async def _rtsp_streams(self, target: Target, secret: Secret, port: int, ch: int) -> tuple[int, list[StreamInfo]]:
        """(status of the main stream, streams) over the platform's RTSP paths. Raises RtspError."""
        streams: list[StreamInfo] = []
        status = 404
        for label, paths in _RTSP_PATHS.items():
            for path in paths:
                try:
                    status, stream = await describe_stream(target, secret, port, path.format(c=ch - 1), label)
                except RtspError:
                    if label == "sub":
                        return 200, streams   # the sub stream is optional
                    raise
                if status in AUTH_STATUSES:
                    return status, []
                if stream:
                    streams.append(stream)
                    break
            if label == "main" and not streams:
                return status, []
        return 200, streams

    async def _onvif(self, target: Target, secret: Secret, port: int, max_channels: int) -> list[Channel]:
        """ONVIF on the web port, when the recorder has it switched on. Empty when it has not."""
        onvif_target = Target(target.host, port, extra={"open_ports": [port]})
        try:
            return (await OnvifAdapter()._discover(onvif_target, secret, max_channels))[1]
        except OnvifError:
            return []

    async def probe(self, target: Target, secret: Secret) -> ProbeResult:
        found = await self._identify(target, secret)
        if isinstance(found, ProbeResult):
            return found
        api_port, info, device_ports = found
        name = " ".join(v for v in (info.get("Manufacturer"), info.get("Model")) if v)
        extra = {"api_port": api_port, "channel_count": info["channels"], "device_ports": device_ports}
        rtsp_port = self._rtsp_port(target, device_ports)
        extra["rtsp_port"] = rtsp_port
        evidence = {"device": {k: v for k, v in info.items() if k in ("Manufacturer", "Model", "FirmwareVersion", "SerialNumber")}}

        rtsp_note = f"RTSP port {rtsp_port} is closed"
        if rtsp_port in target.extra.get("open_ports", []):
            try:
                status, streams = await self._rtsp_streams(target, secret, rtsp_port, 1)
            except RtspError as e:
                return ProbeResult(False, e.reason_code, e.message, evidence=evidence)
            if status in AUTH_STATUSES:
                return auth_failed(secret)
            if streams:
                return ProbeResult(True, "OK", f"{name} detected: {info['channels']} channels, RTSP on port {rtsp_port}.",
                                   Capability("http_api", streams, supports_ptz=True, supports_snapshot=True),
                                   evidence={**evidence, "target_extra": {**extra, "video": "rtsp"}})
            rtsp_note = f"RTSP port {rtsp_port} answered {status} for the platform's stream path /live/0/main"
        channels = await self._onvif(target, secret, api_port, 1)
        if channels:
            return ProbeResult(True, "OK", f"{name} detected: {info['channels']} channels, streams over ONVIF.",
                               Capability("http_api", channels[0].streams, supports_ptz=True, supports_snapshot=True),
                               evidence={**evidence, "target_extra": {**extra, "video": "onvif"}})
        p6s_port = device_ports.get("command") or p6s.COMMAND_PORT
        p6s_note = ""
        if secret.username:   # the recorder's own protocol: nothing has to be switched on for it
            try:
                (await asyncio.to_thread(p6s.sign_in, target.host, p6s_port, secret.username, secret.password or "")).close()
            except p6s.P6sError as e:
                if e.reason == "AUTH_FAILED":
                    return auth_failed(secret)
                p6s_note = f" Its private protocol on port {p6s_port} could not be used: {e.message}"
            else:
                streams = [StreamInfo(label, f"{p6s.SCHEME}{{host}}:{p6s_port}/0/{stream_type}", codec="h264")
                           for label, stream_type in p6s.STREAM_TYPES.items()]
                return ProbeResult(True, "OK", f"{name} detected: {info['channels']} channels, streams over its private "
                                   f"protocol on port {p6s_port}.",
                                   Capability("http_api", streams, supports_ptz=True, supports_snapshot=True),
                                   evidence={**evidence, "target_extra": {**extra, "video": "p6s", "p6s_port": p6s_port}})
        private = " / ".join(str(device_ports[k]) for k in ("command", "media") if k in device_ports) or "6060 / 6066"
        return ProbeResult(False, "PROTOCOL_UNSUPPORTED",
                           f"{name} answered its web API ({info['channels']} channels) but offers no stream this server can "
                           f"pull: {rtsp_note} and ONVIF is off.{p6s_note} Its private protocol uses ports {private}. "
                           "Enable RTSP (and, if offered, ONVIF) in the recorder's network settings, then test again.",
                           evidence=evidence)

    async def list_channels(self, target: Target, secret: Secret) -> list[Channel]:
        api_port, video = target.extra.get("api_port"), target.extra.get("video")
        if not api_port or not video:
            return []
        limit = min(int(target.extra.get("channel_count") or DEFAULT_MAX_CHANNELS),
                    int(target.extra.get("max_channels") or DEFAULT_MAX_CHANNELS), HARD_MAX_CHANNELS)
        channels: list[Channel] = []
        if video == "onvif":
            channels = await self._onvif(target, secret, api_port, limit)
        elif video == "p6s":
            port = int(target.extra.get("p6s_port") or p6s.COMMAND_PORT)
            for ch in range(1, limit + 1):   # the recorder reports every input; which have a camera is not asked here
                streams = [StreamInfo(label, f"{p6s.SCHEME}{{host}}:{port}/{ch - 1}/{stream_type}", codec="h264")
                           for label, stream_type in p6s.STREAM_TYPES.items()]
                channels.append(Channel(ch, f"Channel {ch}", streams, online=True))
        else:
            port = int(target.extra.get("rtsp_port") or DEFAULT_RTSP_PORT)
            for ch in range(1, limit + 1):   # sequential on purpose: recorders have small connection limits
                try:
                    status, streams = await self._rtsp_streams(target, secret, port, ch)
                except RtspError:
                    break
                if status in AUTH_STATUSES:
                    break
                if streams:   # an input without a camera has no stream and is left out
                    channels.append(Channel(ch, f"Channel {ch}", streams, online=True))
        async with self._client(secret) as client:
            for channel in channels:
                # Channel names are optional metadata. A recorder may reject or time out
                # on one OSD request even though its private-protocol streams are valid;
                # never let that remove every discovered channel from the report.
                try:
                    name = await self._channel_name(client, target, api_port, channel.channel_no)
                except Exception:
                    name = None
                if name:
                    channel.name = name
        return channels

    # ---- optional capabilities: snapshot and PTZ over the web API ----

    async def snapshot(self, target: Target, secret: Secret, channel_no: int = 1, stream: int = 1) -> bytes:
        """A JPEG of the channel from the recorder itself. Raises AdapterError."""
        port = target.port or 80
        try:
            async with self._client(secret) as client:
                r = await self._get(client, target, port, f"/Snapshot/{channel_no}/{stream}/RemoteImageCaptureV2?ImageFormat=jpg")
        except httpx.TimeoutException:
            raise AdapterError("TIMEOUT", "The recorder did not send the picture in time.") from None
        except httpx.HTTPError:
            raise AdapterError("NETWORK_UNREACHABLE", "Could not connect to the recorder's web API.") from None
        if r.status_code in AUTH_STATUSES:
            raise AdapterError("AUTH_FAILED", "The recorder rejected the stored credentials.")
        if r.status_code != 200 or not r.content.startswith(b"\xff\xd8"):
            raise AdapterError("PROTOCOL_UNSUPPORTED", f"The recorder sent no JPEG picture for channel {channel_no} (HTTP {r.status_code}).")
        return r.content

    async def ptz_service(self, target: Target, secret: Secret, channel_no: int = 1) -> dict | None:
        """Where this channel is moved: the recorder relays PTZ commands to whatever is on the channel, so nothing
        is asked of the device here (and no sign-in is spent)."""
        return {"port": target.port or 80, "channel": channel_no}

    async def _ptz_put(self, client: httpx.AsyncClient, target: Target, service: dict, cmd: str, start: bool, speed: int) -> None:
        url = self._url(target, service["port"], f"/PTZ/{service['channel']}/{cmd}")
        try:
            r = await client.put(url, content=f"Param1={1 if start else 0}&Param2={speed}".encode(),
                                 headers={"Content-Type": "application/x-www-form-urlencoded", "If-Modified-Since": "0"})
        except httpx.TimeoutException:
            raise AdapterError("TIMEOUT", "The recorder did not answer the PTZ command in time.") from None
        except httpx.HTTPError:
            raise AdapterError("NETWORK_UNREACHABLE", "Could not connect to the recorder's web API.") from None
        if r.status_code in AUTH_STATUSES:
            raise AdapterError("AUTH_FAILED", "The recorder rejected the stored credentials.")
        if r.status_code >= 400:
            raise AdapterError("PROTOCOL_UNSUPPORTED", f"The recorder refused the PTZ command (HTTP {r.status_code}).")

    async def ptz(self, target: Target, secret: Secret, service: dict, pan: float = 0.0, tilt: float = 0.0,
                  zoom: float = 0.0) -> None:
        """Starts the movements for the non-zero speeds (-1..1; right, up and zoom-in are positive); all zero stops
        whatever was started from here (every direction, if that is unknown). Raises AdapterError."""
        key = (target.host, int(service["channel"]))
        wanted = {}
        for axis, positive, negative in _PTZ_COMMANDS:
            value = {"pan": pan, "tilt": tilt, "zoom": zoom}[axis]
            if value:
                wanted[positive if value > 0 else negative] = _speed(value)
        async with self._client(secret) as client:
            if wanted:
                for cmd, speed in wanted.items():
                    await self._ptz_put(client, target, service, cmd, True, speed)
                _moving[key] = _moving.get(key, set()) | set(wanted)
            else:
                for cmd in sorted(_moving.pop(key, set()) or set(_PTZ_ALL)):
                    await self._ptz_put(client, target, service, cmd, False, 1)
