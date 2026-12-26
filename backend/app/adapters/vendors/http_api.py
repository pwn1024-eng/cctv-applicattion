"""Vendor HTTP APIs: Hikvision ISAPI, Dahua HTTP API, Axis VAPIX.

The API supplies what RTSP cannot: the device model and the real channel list with names.
Video is still pulled over RTSP with the brand's URL pattern from vendor_http/profiles.
Used only when chosen in the wizard, so auto-detect never spends a login attempt here.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET

import httpx

from app.adapters.base import (HOST, HTTP_PORTS, PASSWORD, RTSP_PORTS, USERNAME, Capability, Channel, DeviceAdapter,
                               ProbeResult, Secret, Target, form_field, fmt_host)
from app.adapters.onvif.adapter import _int, _local, _text
from app.adapters.rtsp_generic.adapter import AUTH_STATUSES, auth_failed
from app.adapters.rtsp_generic.client import RtspError
from app.adapters.vendor_http.adapter import DEFAULT_MAX_CHANNELS, HARD_MAX_CHANNELS, VendorProfileAdapter, load_profiles
from app.core.config import get_settings

_MAX_RESPONSE = 1_000_000
_profiles = VendorProfileAdapter()


def _xml(text: str) -> ET.Element | None:
    if "<!doctype" in text.lower() or "<!entity" in text.lower():
        return None
    try:
        return ET.fromstring(text)
    except ET.ParseError:
        return None


def _kv(text: str) -> dict[str, str]:
    """key=value lines, as the Dahua and Axis APIs answer."""
    return dict(line.strip().split("=", 1) for line in text.splitlines() if "=" in line)


def _isapi_info(text: str) -> dict | None:
    root = _xml(text)
    if root is None or _local(root) != "DeviceInfo":
        return None
    return {"Manufacturer": "Hikvision", "Model": _text(root, "model"), "FirmwareVersion": _text(root, "firmwareVersion")}


def _isapi_channels(text: str) -> list[tuple[int, str]]:
    """Stream ids are channel * 100 + stream number (101 = channel 1 main)."""
    root, found = _xml(text), {}
    for el in (root.iter() if root is not None else ()):
        if _local(el) == "StreamingChannel":
            sid = _int(_text(el, "id")) or 0
            if sid >= 100 and sid % 100 == 1:
                found[sid // 100] = _text(el, "channelName") or ""
    return sorted(found.items())


def _dahua_info(text: str) -> dict | None:
    kv = _kv(text)
    if "deviceType" not in kv and "serialNumber" not in kv:
        return None
    return {"Manufacturer": "Dahua", "Model": kv.get("deviceType"), "FirmwareVersion": None}


def _dahua_channels(text: str) -> list[tuple[int, str]]:
    return sorted((int(n) + 1, name.strip()) for n, name in re.findall(r"ChannelTitle\[(\d+)\]\.Name=(.*)", text))


def _axis_info(text: str) -> dict | None:
    kv = _kv(text)
    if "root.Brand.Brand" not in kv:
        return None
    return {"Manufacturer": kv["root.Brand.Brand"], "Model": kv.get("root.Brand.ProdNbr"), "FirmwareVersion": None}


def _axis_channels(text: str) -> list[tuple[int, str]]:
    return sorted((int(n) + 1, name.strip()) for n, name in re.findall(r"root\.ImageSource\.I(\d+)\.Name=(.*)", text))


# "profile" is the RTSP pattern (vendor_http/profiles) the dialect's devices stream with.
DIALECTS = (
    {"id": "isapi", "name": "Hikvision ISAPI", "vendors": ("hikvision", "hik", "hilook"), "profile": "generic_dvr_pattern_a",
     "info": ("/ISAPI/System/deviceInfo", _isapi_info), "channels": ("/ISAPI/Streaming/channels", _isapi_channels)},
    {"id": "dahua", "name": "Dahua HTTP API", "vendors": ("dahua", "amcrest", "cpplus", "cp plus"), "profile": "generic_dvr_pattern_b",
     "info": ("/cgi-bin/magicBox.cgi?action=getSystemInfo", _dahua_info),
     "channels": ("/cgi-bin/configManager.cgi?action=getConfig&name=ChannelTitle", _dahua_channels)},
    {"id": "vapix", "name": "Axis VAPIX", "vendors": ("axis",), "profile": "axis_media",
     "info": ("/axis-cgi/param.cgi?action=list&group=root.Brand", _axis_info),
     "channels": ("/axis-cgi/param.cgi?action=list&group=root.ImageSource", _axis_channels)},
)


class VendorApiAdapter(DeviceAdapter):
    id = "vendor_api"
    priority = 15
    protocols = ("http_api", "rtsp")
    label = "Vendor HTTP API"
    description = ("Hikvision ISAPI, Dahua HTTP API or Axis VAPIX: reads the model and the real channel list "
                   "from the device's own API, then streams over RTSP. Pick the brand, or leave it blank to try each.")
    fields = (form_field("vendor_hint", "API type", "select", options=[{"value": "", "label": "Detect automatically"}] + [
                  {"value": d["vendors"][0], "label": d["name"]} for d in DIALECTS]),
              HOST, form_field("port", "API port (HTTP, optional)", "number", "80"),
              form_field("rtsp_port", "RTSP port (optional)", "number", "554"),
              form_field("username", "API username"), form_field("password", "API password", "password"))

    async def can_handle(self, target: Target) -> bool:
        return target.extra.get("method") == self.id

    def _ports(self, target: Target) -> list[int]:
        """The API port entered in the wizard, then the usual HTTP ports that are open."""
        open_ports = target.extra.get("open_ports", [])
        ports = [target.port] if target.port else []
        return (ports + [p for p in HTTP_PORTS if p in open_ports and p not in ports])[:3]

    def _rtsp_port(self, target: Target) -> int | None:
        """The RTSP port entered in the wizard, else a well-known one that is open."""
        return target.extra.get("rtsp_port") or next((p for p in RTSP_PORTS if p in target.extra.get("open_ports", [])), None)

    def _client(self, secret: Secret) -> httpx.AsyncClient:
        auth = httpx.DigestAuth(secret.username, secret.password or "") if secret.username else None
        return httpx.AsyncClient(timeout=get_settings().probe_timeout_seconds, follow_redirects=False,
                                 trust_env=False, auth=auth)

    async def _identify(self, target: Target, secret: Secret) -> tuple[dict, int, dict] | ProbeResult:
        """(dialect, API port, device info) of the first vendor API that answers."""
        ports = self._ports(target)
        if not ports:
            return ProbeResult(False, "PROTOCOL_UNSUPPORTED", "No HTTP port is open on this device, so its API cannot be reached.")
        hint = (target.extra.get("vendor_hint") or "").strip().lower()
        failure = ("PROTOCOL_UNSUPPORTED", "No known vendor API answered (Hikvision ISAPI, Dahua HTTP API, Axis VAPIX).")
        async with self._client(secret) as client:
            for port in ports:
                for dialect in sorted(DIALECTS, key=lambda d: hint not in d["vendors"]):
                    path, parse = dialect["info"]
                    try:
                        r = await client.get(f"http://{fmt_host(target.host)}:{port}{path}")
                    except httpx.TimeoutException:
                        failure = ("TIMEOUT", "The device API did not answer in time.")
                        break
                    except httpx.HTTPError:
                        failure = ("NETWORK_UNREACHABLE", "Could not connect to the device API.")
                        break
                    if r.status_code in AUTH_STATUSES:
                        return auth_failed(secret)  # never retry a rejected credential on another API
                    info = parse(r.text[:_MAX_RESPONSE]) if r.status_code == 200 else None
                    if info:
                        return dialect, port, info
        return ProbeResult(False, *failure)

    async def probe(self, target: Target, secret: Secret) -> ProbeResult:
        found = await self._identify(target, secret)
        if isinstance(found, ProbeResult):
            return found
        dialect, api_port, info = found
        port = self._rtsp_port(target)
        profile = next((p for p in load_profiles() if p["id"] == dialect["profile"]), None)
        if port is None or not profile:
            return ProbeResult(False, "PROTOCOL_UNSUPPORTED", f"{dialect['name']} answered, but no RTSP port is open. "
                               "Enable RTSP on the device.", evidence={"device": info})
        try:
            status, streams = await _profiles._streams(target, secret, port, profile, 1)
        except RtspError as e:
            return ProbeResult(False, e.reason_code, e.message)
        if status in AUTH_STATUSES:
            return auth_failed(secret)
        if not streams:
            return ProbeResult(False, "PROTOCOL_UNSUPPORTED", f"{dialect['name']} answered, but no RTSP stream was found. "
                               "Enable RTSP on the device.", evidence={"device": info})
        name = " ".join(v for v in (info.get("Manufacturer"), info.get("Model")) if v)
        return ProbeResult(True, "OK", f"{dialect['name']} device detected: {name}", Capability("http_api", streams),
                           evidence={"device": info, "target_extra": {"profile_id": profile["id"], "api_dialect": dialect["id"],
                                                                      "api_port": api_port}})

    async def list_channels(self, target: Target, secret: Secret) -> list[Channel]:
        dialect = next((d for d in DIALECTS if d["id"] == target.extra.get("api_dialect")), None)
        profile = next((p for p in load_profiles() if p["id"] == target.extra.get("profile_id")), None)
        port = self._rtsp_port(target)
        if not dialect or not profile or port is None:
            return []
        path, parse = dialect["channels"]
        names: list[tuple[int, str]] = []
        try:
            async with self._client(secret) as client:
                r = await client.get(f"http://{fmt_host(target.host)}:{target.extra.get('api_port')}{path}")
            if r.status_code == 200:
                names = parse(r.text[:_MAX_RESPONSE])
        except httpx.HTTPError:
            pass
        limit = min(int(target.extra.get("max_channels") or DEFAULT_MAX_CHANNELS), HARD_MAX_CHANNELS)
        channels: list[Channel] = []
        for no, name in (names or [(1, "")])[:limit]:  # sequential on purpose: recorders have small connection limits
            try:
                status, streams = await _profiles._streams(target, secret, port, profile, no)
            except RtspError:
                break
            if status in AUTH_STATUSES:
                break
            if streams:   # a channel the API lists but that has no video is left out
                channels.append(Channel(no, name or f"Channel {no}", streams, online=True))
        return channels
