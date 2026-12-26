"""MediaMTX path lifecycle and transcoding policy."""
from __future__ import annotations

from app.adapters.base import ResolvedSource
from app.adapters.cloud import hik_partner
from app.adapters.vendors.accuvision import p6s
from app.core.config import get_settings
from app.media import mediamtx_client


def ffmpeg_cmd(source_url: str, copy_video: bool = False) -> str:
    """On-demand transcode to browser-safe H.264/Opus. $RTSP_PORT and $MTX_PATH are set by MediaMTX.
    For hardware encoding replace libx264 with h264_nvenc / h264_vaapi / h264_qsv.
    copy_video: the picture is already browser-safe and only the sound is converted (cheap)."""
    transport = "-rtsp_transport tcp " if source_url.startswith("rtsp") else ""   # an RTSP-only input option
    video = "-c:v copy " if copy_video else (
        "-c:v libx264 -preset veryfast -tune zerolatency -profile:v baseline -pix_fmt yuv420p -g 30 ")
    return (
        f"ffmpeg -hide_banner -loglevel error {transport}"
        f"-i {source_url} "
        f"{video}"
        "-c:a libopus -f rtsp rtsp://localhost:$RTSP_PORT/$MTX_PATH"
    )


def path_config(src: ResolvedSource) -> dict:
    if src.url == "publisher":   # push ingest: the camera connects to the gateway, nothing is pulled
        return {"source": "publisher"}
    if src.url.startswith(hik_partner.SCHEME):   # vendor cloud: the worker pulls the stream and publishes it here
        # a recording is not restarted when the worker stops: it would play from its beginning again
        return {"runOnDemand": hik_partner.stream_cmd(src.url, src.needs_transcode),
                "runOnDemandRestart": not hik_partner.is_playback(src.url),
                "runOnDemandStartTimeout": "30s", "runOnDemandCloseAfter": "20s"}
    if src.url.startswith(p6s.SCHEME):   # recorder's private protocol: the worker pulls the channel and publishes it here
        return {"runOnDemand": p6s.stream_cmd(src.url, src.needs_transcode), "runOnDemandRestart": True,
                "runOnDemandStartTimeout": "30s", "runOnDemandCloseAfter": "20s"}
    if src.needs_transcode or src.audio_transcode:
        return {"runOnDemand": ffmpeg_cmd(src.url, copy_video=not src.needs_transcode), "runOnDemandRestart": True,
                "runOnDemandCloseAfter": "20s"}
    return {
        "source": src.url,                 # contains credentials; internal call only
        "sourceOnDemand": True,            # pull only while someone is watching
        "sourceOnDemandStartTimeout": "15s",
        "sourceOnDemandCloseAfter": "20s",
        "rtspTransport": src.transport,    # tcp is the reliable choice for Wi-Fi cameras
    }


def prewarm_wanted(src: ResolvedSource) -> bool:
    """Whether a live-view stream is kept connected all the time. A picture that FFmpeg must convert is only kept
    running when LIVE_PREWARM_TRANSCODE is on: it uses processor time for as long as it runs."""
    s = get_settings()
    return s.live_prewarm and src.url != "publisher" and (s.live_prewarm_transcode or not src.needs_transcode)


def warm_config(cfg: dict) -> dict:
    """The same path, connected to the camera all the time instead of when the first viewer arrives: a tile then opens
    on a picture that is already flowing, without waiting for the camera (or FFmpeg) to start."""
    if "runOnDemand" in cfg:
        return {"runOnInit": cfg["runOnDemand"], "runOnInitRestart": True}
    return {**cfg, "sourceOnDemand": False}


def _is_current(existing: dict | None, desired: dict) -> bool:
    if not existing:
        return False
    if "source" in desired:
        return existing.get("source") == desired["source"] and (
            desired.get("sourceOnDemand") is not False or existing.get("sourceOnDemand") is False)
    if "runOnInit" in desired:
        return existing.get("runOnInit") == desired["runOnInit"]
    # a path that is already kept connected is not turned back into an on-demand one by a viewer
    return desired["runOnDemand"] in (existing.get("runOnDemand"), existing.get("runOnInit"))


async def ensure_path(name: str, src: ResolvedSource, warm: bool = False, known: dict[str, dict] | None = None) -> None:
    """Idempotent. An unchanged path is left alone so current viewers are not disconnected.
    warm: the stream of a live-view tile, kept connected all the time (when LIVE_PREWARM allows it for this source).
    known: the gateway's path configurations when the caller has just read them all (saves one call per path)."""
    try:
        desired = path_config(src)
    except ValueError as e:   # a vendor-cloud stream on a server where that cloud is not set up
        raise mediamtx_client.MediaGatewayError(str(e)) from None
    if warm and prewarm_wanted(src):
        desired = warm_config(desired)
    if _is_current(known.get(name) if known is not None else await mediamtx_client.get_path_config(name), desired):
        return
    await mediamtx_client.upsert_path(name, desired)
