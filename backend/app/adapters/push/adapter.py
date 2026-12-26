"""Push ingest: the camera or encoder publishes to the media gateway; the server never dials out.

For devices with no reachable address (behind NAT, on 4G, or relayed by an on-site ffmpeg). There is
nothing to probe: saving the camera creates a stream key, the gateway's auth hook
(app.media.auth_hook) accepts a publish to the camera's path only with that key, and the health
monitor reports the camera online while something is publishing.
"""
from __future__ import annotations

from app.adapters.base import Channel, DeviceAdapter, ProbeResult, Secret, Target


class PushAdapter(DeviceAdapter):
    id = "push"
    priority = 50
    protocols = ("push", "rtmp", "rtsp", "srt", "webrtc")
    label = "Push from camera (no IP needed)"
    description = ("For cameras the server cannot reach: behind a router, on 4G, or relayed from the site. Saving gives you "
                   "a stream key and RTMP / RTSP / SRT / WHIP addresses to enter in the camera or encoder.")
    fields = ()
    tests_connection = False

    async def can_handle(self, target: Target) -> bool:
        return False   # never part of detection: there is no device address to try

    async def probe(self, target: Target, secret: Secret) -> ProbeResult:
        return ProbeResult(False, "PROTOCOL_UNSUPPORTED", "A push camera connects to the server, so it cannot be tested from here.")

    async def list_channels(self, target: Target, secret: Secret) -> list[Channel]:
        return []
