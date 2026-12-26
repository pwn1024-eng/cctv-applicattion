"""Health monitor: lightweight TCP reachability checks with flap damping.

It never authenticates, so it cannot lock a device account.
State machine: unknown -> online -> degraded -> offline (after N consecutive failures).
"""
from __future__ import annotations

import asyncio
import logging
import random
from urllib.parse import urlsplit

from sqlalchemy import select

from app.connections.models import ConnectionEvent
from app.connections.resolver import site_cidrs
from app.core.config import get_settings
from app.core.db import SessionLocal, utcnow
from app.devices.models import Camera, Recorder
from app.media import mediamtx_client
from app.security import ssrf

log = logging.getLogger(__name__)
_failures: dict[tuple[str, int], int] = {}
_CONCURRENCY = 16


def next_state(consecutive_failures: int, offline_after: int) -> str:
    if consecutive_failures == 0:
        return "online"
    return "offline" if consecutive_failures >= offline_after else "degraded"


def stream_port(camera: Camera) -> int:
    """The port the stream is actually pulled from (taken from the stored template)."""
    for s in camera.streams:
        try:
            port = urlsplit(s.source_uri_template.replace("{host}", "h")).port
        except ValueError:
            port = None
        if port:
            return port
    return camera.port or 554


async def _reachable(ip: str, port: int, sem: asyncio.Semaphore) -> bool:
    async with sem:
        try:
            _, writer = await asyncio.wait_for(asyncio.open_connection(ip, port), timeout=3.0)
        except (OSError, TimeoutError):
            return False
        writer.close()
        return True


async def run_once() -> dict[str, int]:
    """One pass over all enabled cameras. Returns a summary of resulting states."""
    offline_after = get_settings().health_offline_after
    sem = asyncio.Semaphore(_CONCURRENCY)
    async with SessionLocal() as db:
        cameras = (await db.execute(select(Camera).where(Camera.enabled))).scalars().all()
        # Recorder channels share one host:port, so each endpoint is checked once.
        endpoints: dict[tuple[str, int], list[Camera]] = {}
        push: list[Camera] = []   # push cameras have no address: online means "publishing to the gateway"
        cloud: list[Camera] = []  # vendor-cloud cameras have no address either: only "streaming now" can be seen
        for cam in cameras:
            if (cam.protocol_profile or {}).get("adapter") == "push":
                push.append(cam)
                continue
            if any(s.source_uri_template.startswith("hpnet://") for s in cam.streams):
                cloud.append(cam)
                continue
            endpoints.setdefault((cam.host, stream_port(cam)), []).append(cam)

        # Validate sequentially (one DB session), then connect concurrently.
        validated: dict[tuple[str, int], str | None] = {}
        rejected: dict[tuple[str, int], str] = {}
        for key, cams in endpoints.items():
            try:
                validated[key] = str(await ssrf.validate_target(key[0], await site_cidrs(db, cams[0].site_id)))
            except ssrf.TargetRejected as e:
                rejected[key] = e.reason_code

        async def check(key: tuple[str, int], ip: str) -> tuple[tuple[str, int], bool, str | None]:
            ok = await _reachable(ip, key[1], sem)
            return key, ok, None if ok else "NETWORK_UNREACHABLE"

        results = list(await asyncio.gather(*(check(k, ip) for k, ip in validated.items())))
        results += [(key, False, reason) for key, reason in rejected.items()]
        if push or cloud:
            try:
                publishing = await mediamtx_client.list_active_paths(ready_only=True)
            except mediamtx_client.MediaGatewayError:
                publishing = None   # gateway unreachable: leave the push cameras' state as it is
            for cam in push if publishing is not None else []:
                ok = any(s.media_path in publishing for s in cam.streams)
                endpoints[(cam.id, 0)] = [cam]
                results.append(((cam.id, 0), ok, None if ok else "NOT_PUBLISHING"))
            # A cloud camera streams only while watched, so "not streaming" says nothing: its state is left alone.
            for cam in cloud if publishing is not None else []:
                if any(s.media_path in publishing for s in cam.streams):
                    endpoints[(cam.id, 0)] = [cam]
                    results.append(((cam.id, 0), True, None))

        now = utcnow()
        summary: dict[str, int] = {}
        recorder_state: dict[str, str] = {}
        for key, ok, reason in results:
            _failures[key] = 0 if ok else _failures.get(key, 0) + 1
            state = next_state(_failures[key], offline_after)
            for cam in endpoints[key]:
                summary[state] = summary.get(state, 0) + 1
                if ok:
                    cam.last_seen_at = now
                if cam.status != state:
                    cam.status = state
                    db.add(ConnectionEvent(device_id=cam.id, state=state, reason=reason))
                if cam.recorder_id:
                    recorder_state[cam.recorder_id] = state
        for recorder_id, state in recorder_state.items():
            rec = await db.get(Recorder, recorder_id)
            if rec:
                rec.status = state
                if state == "online":
                    rec.last_seen_at = now
        await db.commit()
    return summary


async def run_forever() -> None:
    interval = get_settings().health_interval_seconds
    log.info("Health monitor started (interval %ss)", interval)
    while True:
        try:
            await run_once()
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("Health monitor pass failed")
        await asyncio.sleep(interval + random.uniform(0, interval * 0.2))  # jitter
