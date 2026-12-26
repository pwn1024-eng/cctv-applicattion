"""Recording worker: keeps the media gateway recording the planned cameras, and moves finished segments to storage.
It also keeps the live-view streams connected in the gateway (Settings.live_prewarm), so a tile opens instantly.

Independent loops, so a slow upload never delays the gateway reconcile (and a gateway outage never stops uploads).
"""
from __future__ import annotations

import asyncio
import logging
import random

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.media import mediamtx_client
from app.media.playback import prewarm_live
from app.recording import service

log = logging.getLogger(__name__)


async def reconcile_once() -> dict[str, str]:
    async with SessionLocal() as db:
        return await service.reconcile_gateway(db)


async def prewarm_once() -> dict[str, str]:
    async with SessionLocal() as db:
        return await prewarm_live(db)


async def ship_once() -> dict[str, int]:
    async with SessionLocal() as db:
        result = await service.ship_staged(db)
        result["expired"] = await service.sweep_expired(db)
        result["over_limit"] = await service.enforce_quotas(db)
        return result


async def _forever(name: str, step, interval: int) -> None:
    while True:
        try:
            await step()
        except asyncio.CancelledError:
            raise
        except mediamtx_client.MediaGatewayError as e:
            log.warning("Recording %s: %s", name, e)
        except Exception:
            log.exception("Recording %s pass failed", name)
        await asyncio.sleep(interval + random.uniform(0, interval * 0.2))


async def run_forever() -> None:
    s = get_settings()
    log.info("Recording worker started (staging %s)", s.recordings_dir)
    await asyncio.gather(_forever("reconcile", reconcile_once, s.recording_reconcile_seconds),
                         _forever("storage", ship_once, s.recording_ship_seconds),
                         _forever("live view", prewarm_once, max(s.live_prewarm_seconds, 5)))
