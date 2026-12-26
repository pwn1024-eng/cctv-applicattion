"""Automatic protocol detection and the Connection Report."""
from __future__ import annotations

import asyncio
import time
from dataclasses import asdict, dataclass, field

from app.adapters.base import Channel, Secret, Target
from app.connections.registry import registry
from app.core.config import get_settings
from app.security import ssrf

ADAPTER_PROBE_TIMEOUT = 25.0
CHANNEL_DISCOVERY_TIMEOUT = 90.0
MAX_AUTH_FAILURES_PER_TEST = 2      # ONVIF and RTSP accounts can differ, so allow one second opinion
_PORT_SEMAPHORE_SIZE = 8

REMEDIES = {
    "OK": "",
    "NETWORK_UNREACHABLE": (
        "The server could not reach this address on any known camera port. Check the IP, that the device is "
        "powered on, and that the server is on the same network (or has a route/VPN) as the device. If the "
        "server is hosted in the cloud and the device is on a private LAN, an Edge Connector, VPN, "
        "port-forward with allow-list, or the vendor's cloud service is required."),
    "AUTH_FAILED": (
        "The device rejected the credentials. Verify the username/password in the device's own menu. "
        "Further attempts are limited to avoid locking the device account."),
    "TIMEOUT": "The device accepted a connection but did not answer in time. It may be overloaded or at its connection limit.",
    "PROTOCOL_UNSUPPORTED": (
        "The device is reachable but no standard stream was found. Enable RTSP and ONVIF in the recorder's "
        "network settings, create a dedicated stream user, or enter the exact RTSP path. If the device only "
        "supports a proprietary protocol, a vendor SDK/cloud adapter is required."),
    "VENDOR_AUTH_REQUIRED": "This device needs the vendor's cloud/API authorization. Provide the vendor account authorization.",
    "CONNECTOR_REQUIRED": "This device is on a private network that the server cannot reach. Install an Edge Connector or VPN.",
}


@dataclass
class Attempt:
    adapter: str
    ok: bool
    reason_code: str
    message: str
    duration_ms: int


@dataclass
class ConnectionReport:
    ok: bool
    reason_code: str
    message: str
    remediation: str = ""
    selected: dict | None = None
    attempts: list[Attempt] = field(default_factory=list)
    open_ports: list[int] = field(default_factory=list)
    channels: list[Channel] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    device: dict = field(default_factory=dict)

    def public(self) -> dict:
        """Report for the browser: stream URI templates are stripped."""
        data = asdict(self)
        for ch in data["channels"]:
            for s in ch["streams"]:
                s.pop("uri", None)
        return data


async def _port_open(host: str, port: int, sem: asyncio.Semaphore) -> bool:
    async with sem:
        try:
            _, writer = await asyncio.wait_for(asyncio.open_connection(host, port), timeout=2.0)
        except (OSError, TimeoutError):
            return False
        writer.close()
        return True


async def scan_ports(host: str, ports: list[int]) -> list[int]:
    """Reachability of the allow-listed ports on THIS host only."""
    sem = asyncio.Semaphore(_PORT_SEMAPHORE_SIZE)
    results = await asyncio.gather(*(_port_open(host, p, sem) for p in ports))
    return [p for p, is_open in zip(ports, results) if is_open]


def needs_transcode(codec: str | None) -> bool:
    return bool(codec) and codec.lower() in get_settings().csv(get_settings().transcode_codecs)


async def run_cloud_detection(adapter, serial: str, channel_no: int | None, secret: Secret) -> ConnectionReport:
    """A vendor-cloud method chosen in the wizard. The device is named by its serial number, so there is
    no address to validate or scan: the adapter asks the vendor's cloud for the stream."""
    target = Target(host=serial, port=channel_no, extra={"method": adapter.id})
    started = time.monotonic()
    try:
        result = await adapter.probe(target, secret)
        reason, message = result.reason_code, result.message
    except Exception as e:  # a faulty adapter must not break the wizard
        result, reason, message = None, "PROTOCOL_UNSUPPORTED", f"Adapter error: {type(e).__name__}"
    ok = bool(result and result.ok and result.capability)
    report = ConnectionReport(ok, reason, message)
    report.attempts.append(Attempt(adapter.id, ok, reason, message, int((time.monotonic() - started) * 1000)))
    if ok:
        number = channel_no or 1
        report.selected = {"adapter": adapter.id, "protocol": result.capability.protocol}
        report.channels = [Channel(number, f"Channel {number}", result.capability.streams, online=True)]
        report.device = result.evidence.get("device", {})
        report.warnings = [f"Channel {number} {s.label} stream uses {s.codec.upper()}: transcoding will be enabled."
                           for s in result.capability.streams if needs_transcode(s.codec)]
    return report


async def run_detection(host: str, port: int | None, secret: Secret, *, allowed_cidrs: list[str],
                        extra: dict | None = None, discover_channels: bool = False) -> ConnectionReport:
    """Raises ssrf.TargetRejected / ssrf.PortNotAllowed before any connection is made."""
    extra = dict(extra or {})
    ssrf.check_port(port)
    ssrf.check_port(extra.get("rtsp_port"))
    ip = str(await ssrf.validate_target(host, allowed_cidrs))

    ports = sorted(set(get_settings().probe_port_list) | {p for p in (port, extra.get("rtsp_port")) if p})
    open_ports = await scan_ports(ip, ports)
    if not open_ports:
        return ConnectionReport(False, "NETWORK_UNREACHABLE", "No camera/recorder port is reachable on this host.",
                                REMEDIES["NETWORK_UNREACHABLE"])

    target = Target(host=ip, port=port, extra={**extra, "open_ports": open_ports})
    hint = (extra.get("vendor_hint") or "").lower()
    adapters = registry.ordered()
    # Vendor hint naming an adapter moves it to the front. For recorders without an explicit
    # path the single-URL adapter goes last, since it cannot enumerate channels.
    adapters.sort(key=lambda a: (a.id != hint, discover_channels and a.id == "rtsp_generic" and not extra.get("rtsp_path")))
    if extra.get("method"):   # a connection method chosen in the wizard: only that adapter is tried
        adapters = [a for a in adapters if a.id == extra["method"]]

    report = ConnectionReport(False, "PROTOCOL_UNSUPPORTED", "", open_ports=open_ports)
    selected = None
    auth_failures = 0
    for adapter in adapters:
        if not await adapter.can_handle(target):
            continue
        started = time.monotonic()
        try:
            result = await asyncio.wait_for(adapter.probe(target, secret), ADAPTER_PROBE_TIMEOUT)
        except TimeoutError:
            result = None
            reason, message = "TIMEOUT", "Probe timed out"
        except Exception as e:  # a faulty adapter must not break detection
            result = None
            reason, message = "PROTOCOL_UNSUPPORTED", f"Adapter error: {type(e).__name__}"
        if result is not None:
            reason, message = result.reason_code, result.message
        report.attempts.append(Attempt(adapter.id, bool(result and result.ok), reason, message,
                                       int((time.monotonic() - started) * 1000)))
        if result and result.ok and result.capability:
            selected = (adapter, result)
            break
        if reason == "AUTH_FAILED":
            auth_failures += 1
            if auth_failures >= MAX_AUTH_FAILURES_PER_TEST:
                break

    if not selected:
        reasons = [a.reason_code for a in report.attempts]
        report.reason_code = next((r for r in ("AUTH_FAILED", "VENDOR_AUTH_REQUIRED", "TIMEOUT") if r in reasons),
                                  "PROTOCOL_UNSUPPORTED")
        report.message = next((a.message for a in report.attempts if a.reason_code == report.reason_code),
                              "No supported protocol was detected on this device.")
        report.remediation = REMEDIES.get(report.reason_code, "")
        return report

    adapter, result = selected
    target.extra.update(result.evidence.get("target_extra", {}))
    channels: list[Channel] = []
    if discover_channels:
        try:
            channels = await asyncio.wait_for(adapter.list_channels(target, secret), CHANNEL_DISCOVERY_TIMEOUT)
        except Exception:
            report.warnings.append("Channel discovery did not complete; only the first channel is listed.")
    if not channels:
        channels = [Channel(1, "Channel 1", result.capability.streams, online=True)]

    for ch in channels:
        for s in ch.streams:
            if needs_transcode(s.codec):
                report.warnings.append(
                    f"Channel {ch.channel_no} {s.label} stream uses {s.codec.upper()}: transcoding will be enabled.")
    report.ok, report.reason_code, report.message = True, "OK", result.message
    report.selected = {"adapter": adapter.id, "protocol": result.capability.protocol}
    report.channels = channels
    report.device = result.evidence.get("device", {})
    return report
