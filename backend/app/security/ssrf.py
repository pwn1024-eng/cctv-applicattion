"""SSRF guard: the server only connects to explicitly allowed device networks."""
from __future__ import annotations

import asyncio
import socket
import time
from ipaddress import IPv4Address, IPv6Address, ip_address, ip_network

from app.core.config import get_settings

IPAddress = IPv4Address | IPv6Address

BLOCKED = [ip_network(n) for n in (
    "127.0.0.0/8", "169.254.0.0/16", "::1/128", "fe80::/10", "224.0.0.0/4", "ff00::/8", "0.0.0.0/8",
)]


class TargetRejected(Exception):
    reason_code = "TARGET_BLOCKED"


class TargetBlocked(TargetRejected):
    reason_code = "TARGET_BLOCKED"


class TargetNotAllowed(TargetRejected):
    reason_code = "TARGET_NOT_ALLOWED"


class PortNotAllowed(Exception):
    pass


async def _resolve(host: str) -> list[IPAddress]:
    try:
        return [ip_address(host.strip("[]"))]
    except ValueError:
        pass
    loop = asyncio.get_running_loop()
    try:
        infos = await loop.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except socket.gaierror:
        return []
    return list({ip_address(i[4][0]) for i in infos})


def _normalise(ip: IPAddress) -> IPAddress:
    if isinstance(ip, IPv6Address) and ip.ipv4_mapped:
        return ip.ipv4_mapped
    return ip


_SERVICE_IP_TTL = 60.0
_service_ip_cache: tuple[float, str, set[IPAddress]] | None = None


async def _internal_service_ips() -> set[IPAddress]:
    """IPs of the platform's own services (resolvable only inside the compose network).

    Cached briefly: these lookups fail slowly outside Docker and would otherwise
    be paid on every validation.
    """
    global _service_ip_cache
    names = get_settings().blocked_hostnames
    now = time.monotonic()
    if _service_ip_cache and _service_ip_cache[1] == names and now - _service_ip_cache[0] < _SERVICE_IP_TTL:
        return _service_ip_cache[2]
    answers = await asyncio.gather(*(_resolve(n) for n in get_settings().csv(names)))
    ips = {_normalise(i) for answer in answers for i in answer}
    _service_ip_cache = (now, names, ips)
    return ips


def is_always_blocked(ip: IPAddress) -> bool:
    s = get_settings()
    internal = [ip_network(n, strict=False) for n in s.csv(s.internal_service_nets)]
    return (
        ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_unspecified
        or any(ip.version == n.version and ip in n for n in BLOCKED + internal)
    )


async def validate_target(host: str, allowed_cidrs: list[str]) -> IPAddress:
    """Resolve once, validate every answer, and return the IP to connect to.

    Callers must connect to the returned IP (not the hostname) so a DNS
    rebind between check and use is not possible.
    """
    ips = [_normalise(i) for i in await _resolve(host)]
    if not ips:
        raise TargetBlocked(f"Host '{host}' could not be resolved")
    service_ips = await _internal_service_ips()
    allowed = [ip_network(c, strict=False) for c in allowed_cidrs]
    for ip in ips:  # every answer must be safe, not just the first
        if is_always_blocked(ip) or ip in service_ips:
            raise TargetBlocked("Target address is in a blocked range (loopback, link-local or platform service)")
        if not any(ip.version == n.version and ip in n for n in allowed):
            raise TargetNotAllowed(
                "Target address is not in the allowed device networks. "
                "An admin must add its CIDR to the site policy or ALLOWED_CIDRS."
            )
    return ips[0]


def check_port(port: int | None) -> None:
    if port is not None and port not in get_settings().probe_port_list:
        raise PortNotAllowed(f"Port {port} is not in the probe port allow-list")
