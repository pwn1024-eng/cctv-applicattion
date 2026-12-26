"""Hik-Partner Pro cloud: a device is named by its serial number and reached through the vendor's cloud.

Nothing is dialled on the device's own network. A token-protected bridge on Windows runs hpnet-worker
(see /hpnet, which wraps the vendor's Windows-only HPNetSDK). The backend asks the bridge to probe, while
MediaMTX keeps a bridge request open during viewing and the Windows worker publishes RTSP back over Tailscale.

A stream is stored as ``hpnet://{host}/<channel>/<0 main | 1 sub>``, with the serial number as the host.
Recorded playback from the device's own storage adds the time span: ``.../<start>/<stop>`` (see playback_template).
"""
from __future__ import annotations

import asyncio
import re
from datetime import datetime

import httpx

from app.adapters.base import Capability, Channel, DeviceAdapter, ProbeResult, Secret, StreamInfo, Target, form_field
from app.core.config import get_settings

ADAPTER_ID = "hik_partner"
SCHEME = "hpnet://"
PROBE_TIMEOUT = 60.0
STREAM_TYPES = {"main": 0, "sub": 1}
_SERIAL = re.compile(r"^[A-Za-z0-9]{6,32}$")
_SAFE_KEY = re.compile(r"^[A-Za-z0-9]{1,63}$")
_SOURCE = re.compile(r"^hpnet://([A-Za-z0-9]{6,32})/(\d{1,3})/([01])(?:/(\d{8}T\d{6})/(\d{8}T\d{6}))?(?:\?key=([A-Za-z0-9]{1,63}))?$")
_TEMPLATE = re.compile(r"^hpnet://\{host\}/(\d{1,3})/[01]$")
_PLAYBACK_TIME = "%Y%m%dT%H%M%S"

# SDK error codes (HPNetSDK developer guide) -> the wizard's reason codes.
_NOT_AUTHORIZED = {311: "The ARC service is not enabled for this device.",
                   312: "The device's site is not authorized to your ARC company.",
                   316: "The installer is not authorized to your ARC company.",
                   317: "The device does not exist in Hik-Partner Pro or is not authorized to your ARC company.",
                   318: "The device's site does not exist or is not authorized to your ARC company."}
_OFFLINE = {801, 2604, 3121, 320007}
_BAD_SAFE_KEY = {129, 3011, 200006, 305002}


def configured() -> bool:
    s = get_settings()
    return all((s.hpnet_bridge_url, s.hpnet_bridge_token, s.hpnet_publish_token,
                s.hpnet_publish_host, 1 <= s.hpnet_publish_port <= 65535))


def source_url(template: str, serial: str, secret: Secret) -> str:
    """Stored template -> the source handed to the media module. The verification code exists in memory only."""
    url = template.replace("{host}", serial)
    return f"{url}?key={secret.password}" if secret.password else url


def playback_supported(stream_uri: str) -> bool:
    return configured() and _TEMPLATE.match(stream_uri) is not None


def playback_template(stream_uri: str, start: datetime, end: datetime) -> str | None:
    """Source template for the device's own recording of start..end, from a stored stream template.
    The times are sent as the wall-clock time the user picked, i.e. the device's own clock."""
    m = _TEMPLATE.match(stream_uri)
    if not m or not configured():
        return None
    # Live preview channels are 1-based, but HPNet_StartPlayBack expects the channel index
    # (channel 1 -> index 0). Passing the live channel unchanged selects the next camera.
    channel = int(m.group(1)) - 1
    return f"{SCHEME}{{host}}/{channel}/0/{start.strftime(_PLAYBACK_TIME)}/{end.strftime(_PLAYBACK_TIME)}"


def is_playback(source: str) -> bool:
    m = _SOURCE.match(source)
    return bool(m and m.group(4))


def stream_cmd(source: str, transcode: bool) -> str:
    """runOnDemand command for the media gateway's remote Windows bridge client."""
    m = _SOURCE.match(source)
    if not m or not configured():
        raise ValueError("Hik-Partner Pro is not set up on this server")
    serial, channel, stream_type, start, stop, safe_key = m.groups()
    # Shell quoting preserves MediaMTX's runtime $MTX_PATH expansion while all other fields are validated.
    return (f'python3 /srv/app/adapters/cloud/hpnet_remote.py --serial {serial} --channel {channel} '
            f'--stream {stream_type} --path "$MTX_PATH"'
            + (f' --start {start} --stop {stop}' if start else '')
            + (f' --safekey {safe_key}' if safe_key else '')
            + (' --transcode' if transcode else ''))


def run_probe(serial: str, channel: int, safe_key: str | None) -> dict:
    """Ask the Windows bridge to run a probe and return its JSON answer."""
    s = get_settings()
    try:
        response = httpx.post(f"{s.hpnet_bridge_url.rstrip('/')}/probe",
                              headers={"Authorization": f"Bearer {s.hpnet_bridge_token}"},
                              json={"serial": serial, "channel": channel, "safeKey": safe_key}, timeout=PROBE_TIMEOUT)
        response.raise_for_status()
        return response.json()
    except httpx.TimeoutException:
        return {"ok": False, "error": 0, "stage": "timeout"}
    except (httpx.HTTPError, ValueError) as e:
        return {"ok": False, "error": -1, "stage": "setup", "message": f"Windows HPNet bridge unavailable ({type(e).__name__})"}


def _failure(answer: dict) -> ProbeResult:
    code, stage = answer.get("error"), answer.get("stage")
    if stage == "timeout":
        return ProbeResult(False, "TIMEOUT", "Hik-Partner Pro did not answer in time.")
    if stage == "setup":
        return ProbeResult(False, "VENDOR_AUTH_REQUIRED", f"Hik-Partner Pro cannot be used on this server: {answer.get('message')}.")
    if stage == "init":
        return ProbeResult(False, "VENDOR_AUTH_REQUIRED",
                           f"Hik-Partner Pro rejected the server's AK / SK or platform address (SDK error {code}).")
    if stage == "data":
        return ProbeResult(False, "TIMEOUT", "The device accepted the request but sent no video. It may be offline or busy.")
    if code in _NOT_AUTHORIZED:
        return ProbeResult(False, "VENDOR_AUTH_REQUIRED", _NOT_AUTHORIZED[code])
    if code in _OFFLINE:
        return ProbeResult(False, "NETWORK_UNREACHABLE", "The device is offline in Hik-Partner Pro.")
    if code in _BAD_SAFE_KEY:
        return ProbeResult(False, "AUTH_FAILED", "The verification code is missing or wrong. It is printed on the device label "
                                                 "or shown in the device's stream-encryption settings.")
    return ProbeResult(False, "PROTOCOL_UNSUPPORTED", f"Hik-Partner Pro could not start the stream (SDK error {code}). "
                                                      "Check the serial number and the channel number.")


class HikPartnerAdapter(DeviceAdapter):
    id = ADAPTER_ID
    priority = 60
    protocols = ("cloud",)
    requires_vendor_authorization = True
    label = "Hik-Partner Pro cloud (serial number)"
    description = ("For Hikvision / EZVIZ devices registered on Hik-Partner Pro and authorized to your ARC company. "
                   "No IP address is needed: the device is found by its serial number through the vendor's cloud.")
    fields = (form_field("host", "Device serial number", placeholder="L12345678", required=True),
              form_field("port", "Channel number", "number", "1"),
              form_field("password", "Verification code (only if stream encryption is on)", "password"))

    async def can_handle(self, target: Target) -> bool:
        return False   # never part of address detection: a serial number is not a network address

    async def probe(self, target: Target, secret: Secret) -> ProbeResult:
        serial, channel, safe_key = target.host.strip(), target.port or 1, secret.password or None
        if not _SERIAL.match(serial):
            return ProbeResult(False, "PROTOCOL_UNSUPPORTED", "Enter the device serial number (letters and digits only).")
        if not 1 <= channel <= 256:
            return ProbeResult(False, "PROTOCOL_UNSUPPORTED", "The channel number must be between 1 and 256.")
        if safe_key and not _SAFE_KEY.match(safe_key):
            return ProbeResult(False, "AUTH_FAILED", "A verification code has letters and digits only.")
        if not configured():
            return ProbeResult(False, "VENDOR_AUTH_REQUIRED", "Hik-Partner Pro Windows bridge is not configured. Set HPNET_BRIDGE_URL, "
                               "HPNET_BRIDGE_TOKEN, HPNET_PUBLISH_TOKEN, HPNET_PUBLISH_HOST and HPNET_PUBLISH_PORT.")
        answer = await asyncio.to_thread(run_probe, serial, channel, safe_key)
        if not answer.get("ok"):
            return _failure(answer)
        streams = [StreamInfo(s["label"], f"{SCHEME}{{host}}/{channel}/{STREAM_TYPES[s['label']]}", codec=s.get("codec"),
                              audio_codec=s.get("audio")) for s in answer.get("streams", []) if s.get("label") in STREAM_TYPES]
        if not streams:
            return ProbeResult(False, "PROTOCOL_UNSUPPORTED", "The device sent no stream.")
        return ProbeResult(True, "OK", f"Hik-Partner Pro is streaming channel {channel} of {serial}.",
                           Capability("cloud", streams), evidence={"device": {"Manufacturer": "Hikvision"}})

    async def list_channels(self, target: Target, secret: Secret) -> list[Channel]:
        return []   # the SDK cannot list a recorder's channels; each channel is added by its number
