"""Automatic recording of recorder (NVR / DVR) channels.

Flow, repeated by the worker (app.workers.recorder):
  1. plan      which cameras must be recorded, read from the enabled recording groups and the device groups
               (saved in their owner's dashboard layout) they point at
  2. reconcile the media gateway gets one always-on path per planned camera (`rec_<camera>`) that records fMP4
               segments into the staging folder; paths of cameras that are no longer planned are removed
  3. ship      a finished staged segment is stored in the group's storage profile (and its backup storage, if any),
               sped up first for a time-lapse group, listed in recording_segments, and then removed from staging
  4. sweep     segments past their retention, and the oldest segments of a storage over its size limit, are deleted

The staging path says where a file belongs: <staging>/<storage profile id>/<settings>/rec_<camera>/<epoch>.<mp4|ts>,
where <settings> is <retention days>[.x<time-lapse speed>][.b<backup storage profile id>]. Shipping needs no group
lookup for those, and a change of settings never strands a segment.
"""
from __future__ import annotations

import asyncio
import logging
import re
import subprocess
import time
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.adapters.base import ResolvedSource
from app.connections.resolver import load_secret, resolve_camera_source
from app.core.config import get_settings
from app.core.db import utcnow
from app.devices.models import Camera, CameraStream, Dashboard
from app.media import mediamtx_client
from app.media.paths import path_config
from app.recording import storage
from app.recording.models import RecordingGroup, RecordingSegment, StorageProfile
from app.security import ssrf

log = logging.getLogger(__name__)

PREFIX = "rec_"
_STAGED = re.compile(r"^(?P<epoch>\d{9,11})\.(?P<ext>mp4|ts)$")
_SETTINGS = re.compile(r"^(?P<days>\d{1,4})(?:\.x(?P<speed>[248]))?(?:\.b(?P<backup>[0-9a-f-]{36}))?$")
_COMPARED = ("source", "sourceOnDemand", "runOnInit", "record", "recordPath",   # what decides whether a path is current
             "recordFormat", "recordSegmentDuration")
FORMATS = {"mp4": "fmp4", "ts": "mpegts"}   # file type -> the gateway's record format (both written as received)
SPEEDS = (1, 2, 4, 8)
BACKUP_GIVE_UP_SECONDS = 86400   # a backup storage that keeps failing stops holding segments in staging after this
_ANY_ADDRESS = ["0.0.0.0/0", "::/0"]


def rec_path(camera_id: str) -> str:
    return f"{PREFIX}{camera_id.replace('-', '')}"


def camera_of(path_name: str) -> str | None:
    """Camera id of a recording path name (rec_<32 hex>), or None for any other path."""
    m = re.fullmatch(rf"{PREFIX}([0-9a-f]{{32}})", path_name)
    if not m:
        return None
    h = m.group(1)
    return f"{h[:8]}-{h[8:12]}-{h[12:16]}-{h[16:20]}-{h[20:]}"


def staging_dir() -> Path:
    return Path(get_settings().recordings_dir)


def _gateway_dir() -> str:
    """The staging folder as the media gateway must be told: absolute, because its working folder is not ours."""
    s = get_settings()
    return (s.recordings_gateway_dir or Path(s.recordings_dir).resolve().as_posix()).replace("\\", "/").rstrip("/")


def settings_dir(retention_days: int, speed: int = 1, backup_id: str | None = None) -> str:
    """The <settings> folder of the staging path. Default settings give just the retention, as before."""
    return f"{retention_days}{f'.x{speed}' if speed > 1 else ''}{f'.b{backup_id}' if backup_id else ''}"


def record_path(profile_id: str, retention_days: int, speed: int = 1, backup_id: str | None = None) -> str:
    """recordPath as the media gateway sees it (%path and %s are filled in by the gateway, which adds the extension)."""
    return f"{_gateway_dir()}/{profile_id}/{settings_dir(retention_days, speed, backup_id)}/%path/%s"


def group_settings(g: RecordingGroup) -> dict:
    """A recording group's file settings with the defaults filled in."""
    return {"format": g.record_format if g.record_format in FORMATS else "mp4",
            "minutes": g.segment_minutes or max(get_settings().recording_segment_minutes, 1),
            "speed": g.timelapse_speed if g.timelapse_speed in SPEEDS else 1,
            "backup_id": g.backup_storage_profile_id if g.backup_storage_profile_id != g.storage_profile_id else None}


# ---- plan: which cameras are recorded, and with what ----

def layout_groups(layout: dict | None) -> dict[str, dict]:
    """Device groups of a saved dashboard layout, by id: {id: {name, camera_ids}}."""
    out: dict[str, dict] = {}
    for g in (layout or {}).get("groups") or []:
        if isinstance(g, dict) and isinstance(g.get("id"), str) and isinstance(g.get("name"), str):
            ids = [i for i in g.get("camera_ids") or [] if isinstance(i, str)]
            out[g["id"]] = {"name": g["name"], "camera_ids": ids}
    return out


async def owner_groups(db: AsyncSession, owner_id: str) -> dict[str, dict]:
    d = (await db.execute(select(Dashboard).where(Dashboard.user_id == owner_id, Dashboard.is_default))).scalars().first()
    return layout_groups(d.layout if d else None)


@dataclass
class PlanItem:
    camera: Camera
    stream: CameraStream
    group: RecordingGroup
    group_name: str


async def build_plan(db: AsyncSession) -> tuple[dict[str, PlanItem], dict[tuple[str, str], str]]:
    """(cameras to record, why a group member is not recorded by that group: {(recording group id, camera id): reason}).
    A camera is recorded by the first group that lists it."""
    groups = (await db.execute(select(RecordingGroup).where(RecordingGroup.enabled)
                               .order_by(RecordingGroup.created_at, RecordingGroup.id))).scalars().all()
    layouts: dict[str, dict[str, dict]] = {}
    wanted: list[tuple[str, RecordingGroup, str]] = []
    for g in groups:
        if g.owner_id not in layouts:
            layouts[g.owner_id] = await owner_groups(db, g.owner_id)
        found = layouts[g.owner_id].get(g.group_id)
        if found:   # a group deleted from the layout records nothing; its settings stay until removed
            wanted += [(cid, g, found["name"]) for cid in found["camera_ids"]]
    cameras = {}
    if wanted:
        cameras = {c.id: c for c in (await db.execute(select(Camera).where(Camera.id.in_({w[0] for w in wanted})))).scalars().all()}

    plan: dict[str, PlanItem] = {}
    skipped: dict[tuple[str, str], str] = {}
    for cid, g, name in wanted:
        cam = cameras.get(cid)
        if cam is None:
            continue   # deleted since the group was saved
        if cid in plan:
            skipped[(g.id, cid)] = "IN_OTHER_GROUP"
        elif not cam.recorder_id:
            skipped[(g.id, cid)] = "NOT_RECORDER_CHANNEL"      # only NVR / DVR channels are recorded here
        elif not cam.enabled:
            skipped[(g.id, cid)] = "CAMERA_DISABLED"
        elif (cam.protocol_profile or {}).get("adapter") == "push" or not cam.streams:
            skipped[(g.id, cid)] = "NO_PULLABLE_STREAM"
        else:
            by_label = {s.label: s for s in cam.streams}
            order = (g.stream_label, "sub" if g.stream_label == "main" else "main")
            plan[cid] = PlanItem(cam, next(by_label[label] for label in order if label in by_label), g, name)
    return plan, skipped


# ---- reconcile: the media gateway ----

def recording_config(src: ResolvedSource, profile_id: str, retention_days: int, *, fmt: str = "mp4",
                     minutes: int | None = None, speed: int = 1, backup_id: str | None = None) -> dict:
    """Gateway path settings: always connected, recorded as the device sends it (no transcoding)."""
    cfg = path_config(replace(src, needs_transcode=False, audio_transcode=False))
    if "runOnDemand" in cfg:   # vendor-cloud / private-protocol sources are started by a command: start it with the path
        cfg = {"runOnInit": cfg["runOnDemand"], "runOnInitRestart": True}
    elif "source" in cfg:
        cfg["sourceOnDemand"] = False
    minutes = minutes or max(get_settings().recording_segment_minutes, 1)
    cfg.update({"record": True, "recordFormat": FORMATS.get(fmt, "fmp4"),
                "recordPath": record_path(profile_id, retention_days, speed, backup_id),
                "recordPartDuration": "1s", "recordSegmentDuration": f"{minutes}m",
                "recordDeleteAfter": "0s"})   # retention is applied by the worker, which also knows about the storage
    return cfg


def _seconds(duration: object) -> float | None:
    """A gateway duration in seconds: it stores "10m" and reports it back as "10m0s"."""
    parts = re.findall(r"(\d+(?:\.\d+)?)(ms|h|m|s)", str(duration))
    if not parts or "".join(n + u for n, u in parts) != str(duration):
        return None
    return sum(float(n) * {"h": 3600, "m": 60, "s": 1, "ms": 0.001}[u] for n, u in parts)


def _same(key: str, have: object, want: object) -> bool:
    if key == "recordSegmentDuration" and have != want:
        return _seconds(have) is not None and _seconds(have) == _seconds(want)
    return have == want


def _is_current(existing: dict | None, desired: dict) -> bool:
    return bool(existing) and all(_same(k, existing.get(k), desired[k]) for k in _COMPARED if k in desired)


async def reconcile_gateway(db: AsyncSession) -> dict[str, str]:
    """Makes the gateway record exactly the planned cameras. Returns the state of each planned camera:
    ok | blocked (address policy) | error. Raises MediaGatewayError when the gateway cannot be reached."""
    plan, _ = await build_plan(db)
    try:
        existing = await mediamtx_client.list_config_names(PREFIX)
    except mediamtx_client.MediaGatewayError:
        if plan:
            raise
        return {}   # nothing to record and nothing to clean up: an absent gateway is not worth a warning
    state: dict[str, str] = {}
    keep: set[str] = set()
    for cid, item in plan.items():
        name = rec_path(cid)
        try:
            src = await resolve_camera_source(db, item.camera, item.stream)
            gs = group_settings(item.group)
            desired = recording_config(src, item.group.storage_profile_id, item.group.retention_days, fmt=gs["format"],
                                       minutes=gs["minutes"], speed=gs["speed"], backup_id=gs["backup_id"])
        except ssrf.TargetRejected as e:
            state[cid] = "blocked"
            log.warning("Recording of camera %s skipped: %s", cid, e.reason_code)
            continue
        except ValueError:   # a vendor-cloud stream on a server where that cloud is not set up
            state[cid] = "error"
            continue
        keep.add(name)
        if name not in existing or not _is_current(await mediamtx_client.get_path_config(name), desired):
            await mediamtx_client.upsert_path(name, desired)
        state[cid] = "ok"
    for name in existing - keep:   # stopped, removed from the group, deleted, or blocked now
        await mediamtx_client.delete_path(name)
    return state


# ---- ship: staging -> storage ----

@dataclass
class Staged:
    path: Path
    profile_id: str
    retention_days: int
    camera_id: str
    start_epoch: int
    size: int
    mtime: float
    complete: bool = False
    ext: str = "mp4"
    speed: int = 1
    backup_id: str | None = None


def scan_staging() -> list[Staged]:
    """Every staged segment, with `complete` set for those the gateway has finished writing: a newer segment of
    the same camera exists, or nobody wrote to it for recording_idle_seconds."""
    root = staging_dir()
    if not root.is_dir():
        return []
    idle, now = get_settings().recording_idle_seconds, time.time()
    found: dict[tuple[str, str, str], list[Staged]] = {}
    for f in root.glob("*/*/rec_*/*"):
        profile_id, folder, cam_dir = f.parent.parent.parent.name, f.parent.parent.name, f.parent.name
        m, camera_id, opts = _STAGED.match(f.name), camera_of(cam_dir), _SETTINGS.match(folder)
        if not (m and camera_id and opts):
            continue
        try:
            st = f.stat()
        except OSError:
            continue
        found.setdefault((profile_id, folder, cam_dir), []).append(
            Staged(f, profile_id, int(opts["days"]), camera_id, int(m["epoch"]), st.st_size, st.st_mtime,
                   ext=m["ext"], speed=int(opts["speed"] or 1), backup_id=opts["backup"]))
    out: list[Staged] = []
    for files in found.values():
        files.sort(key=lambda s: s.start_epoch)
        for i, s in enumerate(files):
            s.complete = i < len(files) - 1 or now - s.mtime >= idle
        out += files
    return out


async def check_endpoint(config: dict) -> None:
    """A custom cloud endpoint may be on any network except loopback, link-local and the platform's own services."""
    host = storage.endpoint_host(config)
    if host:
        try:
            await ssrf.validate_target(host, _ANY_ADDRESS)
        except ssrf.TargetRejected as e:
            raise storage.StorageError(e.reason_code, "The storage endpoint address is not allowed.") from None


async def open_backend(db: AsyncSession, profile: StorageProfile) -> storage.Backend:
    await check_endpoint(profile.config or {})
    secret = await load_secret(db, profile.credential_id)
    return await asyncio.to_thread(storage.build_backend, profile.kind, profile.config or {}, secret)


def _set_error(profile: StorageProfile, err: storage.StorageError | None) -> None:
    if err is None:
        profile.last_error = profile.last_error_at = None
    else:
        profile.last_error, profile.last_error_at = f"{err.reason_code}: {err.message}"[:255], utcnow()


def make_timelapse(path: Path, speed: int, ext: str) -> Path | None:
    """A sped-up copy of a finished segment (every <speed>th picture kept, no sound), or None when ffmpeg is missing
    or fails; the segment is then stored in real time."""
    out = path.with_name(f"{path.stem}.x{speed}.part.{ext}")   # a name the staging scan never picks up
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(path), "-an", "-vf", f"setpts=PTS/{speed}",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "26",
           *(["-movflags", "+faststart", "-f", "mp4"] if ext == "mp4" else ["-f", "mpegts"]), str(out)]
    try:
        done = subprocess.run(cmd, capture_output=True, timeout=900, check=False)
    except (OSError, subprocess.TimeoutExpired):
        done = None
    if done is None or done.returncode != 0 or not out.is_file() or out.stat().st_size == 0:
        out.unlink(missing_ok=True)
        return None
    return out


async def ship_staged(db: AsyncSession) -> dict[str, int]:
    """Stores every finished staged segment in its storage and, if the group has one, its backup storage.
    A storage that fails is skipped for this pass and tried again later; the staged file stays until the main storage
    has it, and until the backup has it too (or the backup has kept failing for BACKUP_GIVE_UP_SECONDS)."""
    result = {"stored": 0, "failed": 0, "dropped": 0}
    now = time.time()
    profiles: dict[str, StorageProfile | None] = {}
    backends: dict[str, storage.Backend | None] = {}
    sites: dict[str, str] = {}
    plan: dict[str, PlanItem] | None = None

    async def profile_of(profile_id: str) -> StorageProfile | None:
        if profile_id not in profiles:
            profiles[profile_id] = await db.get(StorageProfile, profile_id)
        return profiles[profile_id]

    async def backend_of(profile: StorageProfile) -> storage.Backend | None:
        if profile.id not in backends:
            try:
                backends[profile.id] = await open_backend(db, profile)
            except Exception as e:  # noqa: BLE001
                err = storage.describe_error(e)
                _set_error(profile, err)
                await db.commit()
                backends[profile.id] = None
                log.warning("Storage '%s' is not usable: %s", profile.name, err.reason_code)
        return backends[profile.id]

    async def known(profile_id: str, key: str) -> bool:
        return (await db.execute(select(RecordingSegment.id).where(
            RecordingSegment.profile_id == profile_id, RecordingSegment.object_key == key))).scalar() is not None

    for s in scan_staging():
        if not s.complete:
            continue
        if s.size == 0:
            s.path.unlink(missing_ok=True)
            continue
        profile = await profile_of(s.profile_id)
        if profile is None:   # its storage profile was removed: nothing to do with the file, but do not keep it for ever
            if now - s.mtime > 86400:
                s.path.unlink(missing_ok=True)
                result["dropped"] += 1
            continue
        backup = await profile_of(s.backup_id) if s.backup_id else None   # a removed backup storage is skipped
        targets = [p for p in (profile, backup) if p is not None]
        speed = s.speed
        key = storage.segment_key(s.camera_id, s.start_epoch, s.ext, speed)
        # an object that was stored before a crash is simply stored again under the same key
        pending = [p for p in targets if not await known(p.id, key)]
        upload, tmp = s.path, None
        if pending and speed > 1:
            tmp = await asyncio.to_thread(make_timelapse, s.path, speed, s.ext)
            if tmp is None:
                log.warning("A time-lapse recording could not be made (is ffmpeg installed?); it is stored in real time")
                speed = 1
                key = storage.segment_key(s.camera_id, s.start_epoch, s.ext, 1)
                pending = [p for p in targets if not await known(p.id, key)]
            else:
                upload = tmp
        if pending and plan is None:
            plan, _ = await build_plan(db)
        item = (plan or {}).get(s.camera_id)
        missing: list[StorageProfile] = []   # storages that could not take the segment in this pass
        try:
            size = upload.stat().st_size
            for p in pending:
                backend = await backend_of(p)
                if backend is None:
                    missing.append(p)
                    continue
                try:
                    await asyncio.to_thread(backend.put_file, key, upload)
                except Exception as e:  # noqa: BLE001
                    err = storage.describe_error(e)
                    _set_error(p, err)
                    await db.commit()
                    backends[p.id] = None   # no more attempts against this storage in this pass
                    missing.append(p)
                    log.warning("Storing a recording in '%s' failed: %s", p.name, err.reason_code)
                    continue
                if s.camera_id not in sites:
                    sites[s.camera_id] = (await db.execute(select(Camera.site_id).where(Camera.id == s.camera_id))).scalar() or ""
                start = datetime.fromtimestamp(s.start_epoch, timezone.utc)
                end = max(datetime.fromtimestamp(s.mtime, timezone.utc), start)
                db.add(RecordingSegment(camera_id=s.camera_id, site_id=sites[s.camera_id], profile_id=p.id, object_key=key,
                                        start_at=start, end_at=end, size_bytes=size,
                                        expires_at=end + timedelta(days=s.retention_days) if s.retention_days else None,
                                        group_id=item.group.group_id if item else None,
                                        group_name=item.group_name if item else None,
                                        stream_label=item.stream.label if item else None,
                                        record_format=s.ext, timelapse_speed=speed))
                if p.last_error:
                    _set_error(p, None)
                await db.commit()
        finally:
            if tmp is not None:
                tmp.unlink(missing_ok=True)
        if profile in missing or (missing and now - s.mtime < BACKUP_GIVE_UP_SECONDS):
            result["failed"] += 1
            continue
        if missing:
            log.warning("The backup storage '%s' kept failing; a recording is kept in the main storage only", missing[0].name)
        if profile.last_error:
            _set_error(profile, None)
            await db.commit()
        s.path.unlink(missing_ok=True)
        result["stored"] += 1
        try:   # an empty camera folder is tidied up (the gateway recreates it when it records again)
            s.path.parent.rmdir()
        except OSError:
            pass
    return result


# ---- sweep: retention and size limits ----

async def sweep_expired(db: AsyncSession, limit: int = 200) -> int:
    """Deletes segments past their retention from storage, then forgets them. A failing storage is left for later."""
    rows = (await db.execute(select(RecordingSegment).where(RecordingSegment.expires_at.is_not(None),
                                                            RecordingSegment.expires_at <= utcnow())
                             .order_by(RecordingSegment.expires_at).limit(limit))).scalars().all()
    return await _delete_segments(db, rows)


async def enforce_quotas(db: AsyncSession, limit: int = 200) -> int:
    """A storage with a size limit that holds more than that loses its oldest segments, whatever their retention,
    until it fits again (at most `limit` per storage and pass)."""
    totals = await storage_totals(db)
    removed = 0
    for profile in (await db.execute(select(StorageProfile))).scalars().all():
        quota, used = storage.quota_bytes(profile.config), totals.get(profile.id, (0, 0))[1]
        if not quota or used <= quota:
            continue
        oldest = (await db.execute(select(RecordingSegment).where(RecordingSegment.profile_id == profile.id)
                                   .order_by(RecordingSegment.start_at).limit(limit))).scalars().all()
        picked = []
        for seg in oldest:
            if used <= quota:
                break
            picked.append(seg)
            used -= seg.size_bytes
        removed += await _delete_segments(db, picked)
        log.info("Storage '%s' is over its size limit: %d old recording(s) removed", profile.name, len(picked))
    return removed


async def _delete_segments(db: AsyncSession, rows) -> int:
    """Deletes these segments from their storage, then forgets them. A failing storage is left for later."""
    backends: dict[str, storage.Backend | None] = {}
    removed = 0
    for seg in rows:
        if seg.profile_id not in backends:
            profile = await db.get(StorageProfile, seg.profile_id)
            try:
                backends[seg.profile_id] = await open_backend(db, profile) if profile else None
            except Exception as e:  # noqa: BLE001
                err = storage.describe_error(e)
                if profile:
                    _set_error(profile, err)
                backends[seg.profile_id] = None
        backend = backends[seg.profile_id]
        if backend is None:
            continue
        try:
            await asyncio.to_thread(backend.delete, seg.object_key)
        except Exception as e:  # noqa: BLE001
            err = storage.describe_error(e)
            if err.reason_code != "NOT_FOUND":   # already gone is fine
                backends[seg.profile_id] = None
                log.warning("Deleting a recording failed: %s", err.reason_code)
                continue
        await db.delete(seg)
        removed += 1
    await db.commit()
    return removed


# ---- reporting ----

async def storage_totals(db: AsyncSession) -> dict[str, tuple[int, int]]:
    """{profile id: (segment count, bytes)}"""
    rows = (await db.execute(select(RecordingSegment.profile_id, func.count(), func.coalesce(func.sum(RecordingSegment.size_bytes), 0))
                             .group_by(RecordingSegment.profile_id))).all()
    return {pid: (n, int(b)) for pid, n, b in rows}
