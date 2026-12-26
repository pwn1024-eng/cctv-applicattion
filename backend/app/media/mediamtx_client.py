"""Client for the MediaMTX control API (internal network only)."""
from __future__ import annotations

import asyncio
import logging

import httpx

from app.core.config import get_settings

log = logging.getLogger(__name__)


class MediaGatewayError(Exception):
    pass


_shared: tuple[asyncio.AbstractEventLoop, httpx.AsyncClient] | None = None


def _client() -> httpx.AsyncClient:
    """One client (and its kept-open connections) for the whole process. Building a client per call cost more
    processor time than the call itself, which made a wall of cameras queue up behind each other."""
    global _shared
    loop = asyncio.get_running_loop()
    if _shared is None or _shared[0] is not loop or _shared[1].is_closed:
        _shared = (loop, httpx.AsyncClient(base_url=get_settings().mediamtx_api_url, timeout=5.0, trust_env=False))
    return _shared[1]


async def get_path_config(name: str) -> dict | None:
    try:
        r = await _client().get(f"/v3/config/paths/get/{name}")
    except httpx.HTTPError as e:
        raise MediaGatewayError(f"Media gateway unreachable: {type(e).__name__}") from None
    return r.json() if r.status_code == 200 else None


async def upsert_path(name: str, body: dict) -> None:
    try:
        c = _client()
        r = await c.post(f"/v3/config/paths/replace/{name}", json=body)
        if r.status_code in (400, 404):  # older versions only replace existing paths
            r = await c.post(f"/v3/config/paths/add/{name}", json=body)
    except httpx.HTTPError as e:
        raise MediaGatewayError(f"Media gateway unreachable: {type(e).__name__}") from None
    if r.status_code >= 300:
        # Never include the body: it contains the credentialed source URL.
        raise MediaGatewayError(f"Media gateway rejected path configuration (HTTP {r.status_code})")


async def delete_path(name: str) -> None:
    """Best effort: the path may not exist, or the gateway may be down."""
    try:
        await _client().delete(f"/v3/config/paths/delete/{name}")
    except httpx.HTTPError:
        log.warning("Could not remove media path %s (gateway unreachable)", name)


async def list_config_names(prefix: str) -> set[str]:
    """Names of the configured paths that start with `prefix` (paths made through the control API)."""
    try:
        r = await _client().get("/v3/config/paths/list", params={"itemsPerPage": 1000})
    except httpx.HTTPError as e:
        raise MediaGatewayError(f"Media gateway unreachable: {type(e).__name__}") from None
    if r.status_code != 200:
        raise MediaGatewayError(f"Media gateway error (HTTP {r.status_code})")
    return {p["name"] for p in r.json().get("items", []) if str(p.get("name", "")).startswith(prefix)}


async def list_configs() -> dict[str, dict]:
    """The configuration of every path, by name, in one call (for a wall of cameras opened together)."""
    try:
        r = await _client().get("/v3/config/paths/list", params={"itemsPerPage": 1000})
    except httpx.HTTPError as e:
        raise MediaGatewayError(f"Media gateway unreachable: {type(e).__name__}") from None
    if r.status_code != 200:
        raise MediaGatewayError(f"Media gateway error (HTTP {r.status_code})")
    return {str(p.get("name", "")): p for p in r.json().get("items", [])}


async def list_active_paths(ready_only: bool = False) -> set[str]:
    """Paths that currently hold an upstream connection or have viewers (ready_only: an upstream connection)."""
    try:
        r = await _client().get("/v3/paths/list", params={"itemsPerPage": 1000})
    except httpx.HTTPError as e:
        raise MediaGatewayError(f"Media gateway unreachable: {type(e).__name__}") from None
    if r.status_code != 200:
        raise MediaGatewayError(f"Media gateway error (HTTP {r.status_code})")
    return {p["name"] for p in r.json().get("items", []) if p.get("ready") or (p.get("readers") and not ready_only)}
