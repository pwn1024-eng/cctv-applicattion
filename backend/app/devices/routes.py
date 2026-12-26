from __future__ import annotations

import re
import secrets
import time
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, Request, Response
from pydantic import SecretStr
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.adapters.base import HTTP_PORTS, AdapterError, Channel, DeviceAdapter, ResolvedSource, Secret, StreamInfo, Target
from app.adapters.stream_url.adapter import stream_template
from app.adapters.vendor_http.adapter import brand_slug, brands, builtin_vendor_names, save_custom_brand
from app.audit.service import write_audit
from app.auth.models import User
from app.auth.rbac import ADMIN, OPERATE, VIEW, accessible_site_ids, client_ip, ensure_site_access, require_roles
from app.connections.detection import ConnectionReport, run_cloud_detection, run_detection, scan_ports
from app.connections.models import ConnectionTest
from app.connections.registry import registry
from app.connections.resolver import load_secret, site_cidrs
from app.core.config import get_settings
from app.core.db import get_db
from app.core.errors import api_error
from app.devices.models import Building, Camera, Credential, Dashboard, Location, Recorder, Site
from app.devices.schemas import (BrandIn, BuildingIn, CameraCreateIn, CameraPatchIn, CameraUpdateIn, DashboardIn,
                                 DeviceTestIn, LocationIn, PtzIn, RecorderCreateIn, RecorderUpdateIn, SiteIn)
from app.devices.service import (build_camera, camera_out, normalize_input, recorder_out, rotate_credential, site_out,
                                 store_credential, sync_streams, validate_cidrs)
from app.media import mediamtx_client
from app.media.paths import ensure_path
from app.security import ssrf
from app.security.ratelimit import SlidingWindowLimiter

router = APIRouter(tags=["devices"])

test_limiter = SlidingWindowLimiter(10, 60)          # connection tests per user per minute
auth_fail_limiter = SlidingWindowLimiter(3, 600)     # failed credential tests per device per 10 minutes
ptz_limiter = SlidingWindowLimiter(120, 60)          # camera movements per user per minute
ptz_probe_limiter = SlidingWindowLimiter(1, 600)     # PTZ look-ups of a camera that did not answer, per 10 minutes
ptz_audit_limiter = SlidingWindowLimiter(1, 10)      # one audit entry per user and camera while a button is held
snapshot_limiter = SlidingWindowLimiter(30, 60)      # pictures asked of the devices per user per minute


# ---- organisation ----

@router.get("/sites")
async def list_sites(user: User = Depends(require_roles(*VIEW)), db: AsyncSession = Depends(get_db)):
    q = select(Site).order_by(Site.name)
    allowed = await accessible_site_ids(db, user)
    if allowed is not None:
        q = q.where(Site.id.in_(allowed))
    sites = (await db.execute(q)).scalars().all()
    # The network policy is admin information; other roles only get names.
    return [site_out(s) if user.role in ADMIN else {"id": s.id, "name": s.name} for s in sites]


@router.post("/sites", status_code=201)
async def create_site(body: SiteIn, request: Request, actor: User = Depends(require_roles(*ADMIN)),
                      db: AsyncSession = Depends(get_db)):
    if (await db.execute(select(Site.id).where(Site.name == body.name))).scalar():
        raise api_error(409, "ALREADY_EXISTS", "A site with this name already exists")
    site = Site(name=body.name, address=body.address, timezone=body.timezone, allowed_cidrs=validate_cidrs(body.allowed_cidrs))
    db.add(site)
    await db.commit()
    await write_audit(action="policy.changed", actor_id=actor.id, actor_ip=client_ip(request), target_type="site",
                      target_id=site.id, detail={"created": True, "allowed_cidrs": site.allowed_cidrs})
    return site_out(site)


@router.patch("/sites/{site_id}")
async def update_site(site_id: str, body: SiteIn, request: Request, actor: User = Depends(require_roles(*ADMIN)),
                      db: AsyncSession = Depends(get_db)):
    site = await db.get(Site, site_id)
    if not site:
        raise api_error(404, "NOT_FOUND", "Site not found")
    site.name, site.address, site.timezone = body.name, body.address, body.timezone
    site.allowed_cidrs = validate_cidrs(body.allowed_cidrs)
    await db.commit()
    await write_audit(action="policy.changed", actor_id=actor.id, actor_ip=client_ip(request), target_type="site",
                      target_id=site.id, detail={"allowed_cidrs": site.allowed_cidrs})
    return site_out(site)


@router.get("/buildings")
async def list_buildings(site: str | None = None, user: User = Depends(require_roles(*VIEW)),
                         db: AsyncSession = Depends(get_db)):
    q = select(Building).order_by(Building.name)
    allowed = await accessible_site_ids(db, user)
    if allowed is not None:
        q = q.where(Building.site_id.in_(allowed))
    if site:
        q = q.where(Building.site_id == site)
    return [{"id": b.id, "site_id": b.site_id, "name": b.name} for b in (await db.execute(q)).scalars().all()]


@router.post("/buildings", status_code=201)
async def create_building(body: BuildingIn, _: User = Depends(require_roles(*ADMIN)), db: AsyncSession = Depends(get_db)):
    if not await db.get(Site, body.site_id):
        raise api_error(422, "INVALID_SITE", "Site does not exist")
    b = Building(site_id=body.site_id, name=body.name)
    db.add(b)
    await db.commit()
    return {"id": b.id, "site_id": b.site_id, "name": b.name}


@router.get("/locations")
async def list_locations(building: str | None = None, user: User = Depends(require_roles(*VIEW)),
                         db: AsyncSession = Depends(get_db)):
    q = select(Location, Building.site_id).join(Building, Building.id == Location.building_id).order_by(Location.name)
    allowed = await accessible_site_ids(db, user)
    if allowed is not None:
        q = q.where(Building.site_id.in_(allowed))
    if building:
        q = q.where(Location.building_id == building)
    return [{"id": loc.id, "building_id": loc.building_id, "site_id": site_id, "name": loc.name}
            for loc, site_id in (await db.execute(q)).all()]


@router.post("/locations", status_code=201)
async def create_location(body: LocationIn, _: User = Depends(require_roles(*ADMIN)), db: AsyncSession = Depends(get_db)):
    if not await db.get(Building, body.building_id):
        raise api_error(422, "INVALID_BUILDING", "Building does not exist")
    loc = Location(building_id=body.building_id, name=body.name)
    db.add(loc)
    await db.commit()
    return {"id": loc.id, "building_id": loc.building_id, "name": loc.name}


# ---- connection test + onboarding ----

async def _detect(db: AsyncSession, actor: User, request: Request, body: DeviceTestIn,
                  kind: str) -> tuple[str, int | None, Secret, ConnectionReport]:
    """SSRF policy, rate limits and lockout protection wrap every detection run."""
    ip = client_ip(request)
    host, port, secret, extra = normalize_input(body)
    if not test_limiter.hit(actor.id):
        raise api_error(429, "RATE_LIMITED", "Too many connection tests. Wait a minute and try again.")
    device_key = host.lower()
    if auth_fail_limiter.count(device_key) >= auth_fail_limiter.max_events:
        raise api_error(429, "RATE_LIMITED", "Several tests with rejected credentials were made against this device. "
                        "Testing is paused for 10 minutes so the device account is not locked out.")
    cloud = registry.get(extra["method"] or "")
    if cloud and "cloud" not in cloud.protocols:
        cloud = None
    if cloud and kind == "recorder":
        raise api_error(422, "CAMERA_ONLY", "A cloud device is added one channel at a time. Choose Single camera and "
                        "enter the channel number; repeat for each channel of a recorder.")
    try:
        if cloud:   # named by serial number: there is no network address to validate or scan
            report = await run_cloud_detection(cloud, host, port, secret)
        else:
            report = await run_detection(host, port, secret, allowed_cidrs=await site_cidrs(db, body.site_id),
                                         extra=extra, discover_channels=(kind == "recorder"))
    except ssrf.TargetRejected as e:
        await write_audit(action="device.test", actor_id=actor.id, actor_ip=ip, target_type=kind, outcome="denied",
                          detail={"host": host, "reason_code": e.reason_code})
        raise api_error(403, e.reason_code, str(e)) from None
    except ssrf.PortNotAllowed as e:
        raise api_error(422, "PORT_NOT_ALLOWED", str(e)) from None
    if report.reason_code == "AUTH_FAILED":
        auth_fail_limiter.record(device_key)
    db.add(ConnectionTest(target_type=kind, host=host, started_by=actor.id, result=report.public(),
                          reason_code=report.reason_code))
    await db.commit()
    await write_audit(action="device.test", actor_id=actor.id, actor_ip=ip, target_type=kind,
                      outcome="success" if report.ok else "failure",
                      detail={"host": host, "reason_code": report.reason_code,
                              "adapter": (report.selected or {}).get("adapter")})
    return host, port, secret, report


def _require_ok(report: ConnectionReport) -> None:
    if not report.ok:
        raise api_error(422, report.reason_code, report.message or "Connection test failed", report=report.public())


async def _require_site(db: AsyncSession, site_id: str) -> Site:
    site = await db.get(Site, site_id)
    if not site:
        raise api_error(422, "INVALID_SITE", "Site does not exist")
    return site


async def _camera_channel(db: AsyncSession, actor: User, request: Request, body: CameraCreateIn | CameraUpdateIn
                          ) -> tuple[str, int | None, Secret, Channel, str, bool]:
    """host, port, secret, stream set, adapter id and verified flag for a single camera (new or edited)."""
    if body.save_unverified:
        host, port, secret, extra = normalize_input(body)
        if not extra["rtsp_path"]:
            raise api_error(422, "PATH_REQUIRED", "Saving without verification needs the exact RTSP path or URL")
        try:  # the SSRF policy still applies to unverified devices
            ssrf.check_port(port)
            await ssrf.validate_target(host, await site_cidrs(db, body.site_id))
        except ssrf.TargetRejected as e:
            raise api_error(403, e.reason_code, str(e)) from None
        except ssrf.PortNotAllowed as e:
            raise api_error(422, "PORT_NOT_ALLOWED", str(e)) from None
        if extra["stream"]:   # a pasted non-RTSP stream URL
            tpl = stream_template(extra["stream"], extra["rtsp_path"])
            return host, port, secret, Channel(1, body.name, [StreamInfo("main", tpl)]), "stream_url", False
        tpl = "rtsp://{host}:" + f"{port or 554}{extra['rtsp_path']}"
        return host, port, secret, Channel(1, body.name, [StreamInfo("main", tpl)]), "rtsp_generic", False
    host, port, secret, report = await _detect(db, actor, request, body, "camera")
    _require_ok(report)
    return host, port, secret, report.channels[0], report.selected["adapter"], True


# ---- editing a saved device ----

async def _target_site(db: AsyncSession, body: DeviceTestIn, device: Camera | Recorder) -> str:
    """The company the device belongs to after the edit: the one chosen in the form, else where it already is."""
    if body.site_id and body.site_id != device.site_id:
        await _require_site(db, body.site_id)
        return body.site_id
    return device.site_id


def _connection_unchanged(body: DeviceTestIn, device: Camera | Recorder) -> bool:
    """True when only the name / limits were edited, so the device does not need to be contacted again.
    A move to another company counts as a change: the new company's network policy applies to the device."""
    return ((body.host or "").strip() == device.host and body.port == device.port
            and (not body.site_id or body.site_id == device.site_id)
            and not (body.username or body.password or body.vendor_hint or body.rtsp_path or body.rtsp_url
                     or body.stream_url or body.method or body.rtsp_port))


async def _with_stored(db: AsyncSession, body: DeviceTestIn, device: Camera | Recorder) -> tuple[DeviceTestIn, Secret]:
    """The edit form never receives the stored credential or stream path, so blank fields fall back to them."""
    stored = await load_secret(db, device.credential_id)
    update: dict = {"site_id": await _target_site(db, body, device), "username": body.username or stored.username,
                    "password": body.password or (SecretStr(stored.password) if stored.password else None)}
    adapter = registry.get((device.protocol_profile or {}).get("adapter") or "")
    if adapter and "cloud" in adapter.protocols and not body.method:
        update["method"] = adapter.id   # a cloud device stays on its cloud method: its "host" is a serial number
    if (isinstance(device, Camera) and device.streams and not (body.rtsp_path or body.rtsp_url or body.vendor_hint)
            and (device.protocol_profile or {}).get("adapter") == "rtsp_generic"):
        main = next((s for s in device.streams if s.label == "main"), device.streams[0])
        u = urlsplit(main.source_uri_template.replace("{host}", "h"))
        update["rtsp_path"] = (u.path or "/") + (f"?{u.query}" if u.query else "")
    return body.model_copy(update=update), stored


async def _save_credential(db: AsyncSession, device: Camera | Recorder, secret: Secret, stored: Secret) -> None:
    if (secret.username, secret.password) == (stored.username, stored.password):
        return
    cred = await db.get(Credential, device.credential_id) if device.credential_id else None
    if cred:
        rotate_credential(cred, Secret(username=secret.username, password=secret.password, token=stored.token))
    elif cred := store_credential(db, secret):
        await db.flush()
        device.credential_id = cred.id


async def _drop_paths(cam: Camera) -> None:
    for s in cam.streams:
        await mediamtx_client.delete_path(s.media_path)   # best effort; the gateway may still hold the old source


async def _standalone_camera(db: AsyncSession, camera_id: str) -> Camera:
    cam = await db.get(Camera, camera_id)
    if not cam:
        raise api_error(404, "NOT_FOUND", "Camera not found")
    if cam.recorder_id:
        raise api_error(409, "RECORDER_CHANNEL", "This camera is a recorder channel. Edit the recorder's connection instead.")
    return cam


async def _recorder(db: AsyncSession, recorder_id: str) -> Recorder:
    rec = await db.get(Recorder, recorder_id)
    if not rec:
        raise api_error(404, "NOT_FOUND", "Recorder not found")
    return rec


@router.post("/cameras/{camera_id}/test")
async def test_camera_edit(camera_id: str, body: DeviceTestIn, request: Request,
                           actor: User = Depends(require_roles(*ADMIN)), db: AsyncSession = Depends(get_db)):
    """Connection test for the edit form: blank credentials use the stored ones. Nothing is saved."""
    if _is_push(await _standalone_camera(db, camera_id)):
        raise api_error(409, "PUSH_CAMERA", "A push camera connects to the server, so there is no connection to test.")
    merged, _ = await _with_stored(db, body, await _standalone_camera(db, camera_id))
    return (await _detect(db, actor, request, merged, "camera"))[3].public()


@router.post("/recorders/{recorder_id}/test")
async def test_recorder_edit(recorder_id: str, body: DeviceTestIn, request: Request,
                             actor: User = Depends(require_roles(*ADMIN)), db: AsyncSession = Depends(get_db)):
    """Connection test for the edit form: blank credentials use the stored ones. Nothing is saved."""
    merged, _ = await _with_stored(db, body, await _recorder(db, recorder_id))
    return (await _detect(db, actor, request, merged, "recorder"))[3].public()


@router.put("/cameras/{camera_id}")
async def update_camera(camera_id: str, body: CameraUpdateIn, request: Request,
                        actor: User = Depends(require_roles(*ADMIN)), db: AsyncSession = Depends(get_db)):
    """Edit a standalone camera. Changed connection details are re-validated before anything is saved."""
    cam = await _standalone_camera(db, camera_id)
    site_id = await _target_site(db, body, cam)
    detail: dict = {"name": body.name}
    if not _is_push(cam) and not _connection_unchanged(body, cam):   # a push camera has no connection details to edit
        merged, stored = await _with_stored(db, body, cam)
        host, port, secret, channel, adapter_id, verified =await _camera_channel(db, actor, request, merged)
        await _drop_paths(cam)
        cam.host, cam.port, cam.verified, cam.protocol_profile = host, port, verified, {"adapter": adapter_id}
        await _save_credential(db, cam, secret, stored)
        sync_streams(cam, channel)
        _forget_ptz(cam)
        detail.update(host=host, verified=verified)
    if site_id != cam.site_id:   # moved to another company: its old room / area belongs to the previous company
        cam.site_id, cam.location_id = site_id, None
        detail.update(site_id=site_id)
    cam.name = body.name
    await db.commit()
    await write_audit(action="device.updated", actor_id=actor.id, actor_ip=client_ip(request), target_type="camera",
                      target_id=cam.id, detail=detail)
    return camera_out(cam)


@router.put("/recorders/{recorder_id}")
async def update_recorder(recorder_id: str, body: RecorderUpdateIn, request: Request,
                          actor: User = Depends(require_roles(*ADMIN)), db: AsyncSession = Depends(get_db)):
    """Edit a recorder. Changed connection details are re-validated, then applied to its saved channels."""
    rec = await _recorder(db, recorder_id)
    site_id = await _target_site(db, body, rec)
    cameras = (await db.execute(select(Camera).where(Camera.recorder_id == recorder_id))).scalars().all()
    detail: dict = {"name": body.name}
    if not _connection_unchanged(body, rec):
        merged, stored = await _with_stored(db, body, rec)
        host, port, secret, report = await _detect(db, actor, request, merged, "recorder")
        _require_ok(report)
        adapter_id = report.selected["adapter"]
        found = {c.channel_no: c for c in report.channels}
        rec.host, rec.port, rec.protocol_profile = host, port, {"adapter": adapter_id}
        rec.vendor = report.device.get("Manufacturer") or body.vendor_hint or rec.vendor
        rec.model = report.device.get("Model") or rec.model
        await _save_credential(db, rec, secret, stored)
        for cam in cameras:
            await _drop_paths(cam)
            cam.host, cam.port, cam.credential_id = host, port, rec.credential_id
            _forget_ptz(cam)
            if channel := found.get(cam.channel_no):   # a channel the device no longer reports keeps its stream paths
                cam.protocol_profile = {"adapter": adapter_id}
                sync_streams(cam, channel)
        detail.update(host=host, channels=len(cameras))
    if site_id != rec.site_id:   # the recorder's channels move with it; rooms / areas belong to the previous company
        rec.site_id, rec.building_id = site_id, None
        for cam in cameras:
            cam.site_id, cam.location_id = site_id, None
        detail.update(site_id=site_id)
    rec.name, rec.max_concurrent_streams = body.name, body.max_concurrent_streams
    await db.commit()
    await write_audit(action="device.updated", actor_id=actor.id, actor_ip=client_ip(request), target_type="recorder",
                      target_id=rec.id, detail=detail)
    return recorder_out(rec, len(cameras))


# ---- push ingest: the camera publishes to the gateway with a stream key ----

def _is_push(cam: Camera) -> bool:
    return (cam.protocol_profile or {}).get("adapter") == "push"


def _push_info(cam: Camera, key: str) -> dict:
    """Shown once, right after the key is created. The browser adds the host for the RTMP / RTSP / SRT addresses."""
    path = cam.streams[0].media_path
    return {"path": path, "key": key, "whip_url": f"{get_settings().media_webrtc_base}/{path}/whip?key={key}"}


async def _create_push_camera(db: AsyncSession, actor: User, request: Request, body: CameraCreateIn) -> dict:
    if not registry.get("push"):
        raise api_error(422, "UNKNOWN_METHOD", "This connection method is not available on this server")
    key = secrets.token_urlsafe(24)
    cred = store_credential(db, Secret(token=key))
    await db.flush()
    cam = build_camera(name=body.name, site_id=body.site_id, host="", port=None, adapter_id="push", credential_id=cred.id,
                       channel=Channel(1, body.name, [StreamInfo("main", "publisher")]), location_id=body.location_id)
    db.add(cam)
    await db.commit()
    try:
        await ensure_path(cam.streams[0].media_path, ResolvedSource("publisher"))
    except mediamtx_client.MediaGatewayError:
        pass   # mediamtx.yml declares push paths as well, and the path is ensured again on first view
    await write_audit(action="device.created", actor_id=actor.id, actor_ip=client_ip(request), target_type="camera",
                      target_id=cam.id, detail={"name": cam.name, "method": "push"})
    return {**camera_out(cam), "push": _push_info(cam, key)}


@router.post("/cameras/{camera_id}/push-key")
async def new_push_key(camera_id: str, request: Request, actor: User = Depends(require_roles(*ADMIN)),
                       db: AsyncSession = Depends(get_db)):
    """Replaces a push camera's stream key (the old one is never read back). The device must be given the new key."""
    cam = await _standalone_camera(db, camera_id)
    cred = await db.get(Credential, cam.credential_id) if cam.credential_id else None
    if not _is_push(cam) or not cred:
        raise api_error(409, "NOT_PUSH_CAMERA", "Only a push camera has a stream key.")
    key = secrets.token_urlsafe(24)
    rotate_credential(cred, Secret(token=key))
    await db.commit()
    await write_audit(action="device.updated", actor_id=actor.id, actor_ip=client_ip(request), target_type="camera",
                      target_id=cam.id, detail={"push_key": "replaced"})
    return {**camera_out(cam), "push": _push_info(cam, key)}


@router.post("/cameras/test")
async def test_camera(body: DeviceTestIn, request: Request, actor: User = Depends(require_roles(*ADMIN)),
                      db: AsyncSession = Depends(get_db)):
    """Detect + validate a single camera. Nothing is saved."""
    return (await _detect(db, actor, request, body, "camera"))[3].public()


@router.post("/recorders/test")
async def test_recorder(body: DeviceTestIn, request: Request, actor: User = Depends(require_roles(*ADMIN)),
                        db: AsyncSession = Depends(get_db)):
    """Detect + validate + discover channels. Nothing is saved."""
    return (await _detect(db, actor, request, body, "recorder"))[3].public()


@router.post("/cameras", status_code=201)
async def create_camera(body: CameraCreateIn, request: Request, actor: User = Depends(require_roles(*ADMIN)),
                        db: AsyncSession = Depends(get_db)):
    await _require_site(db, body.site_id)
    if body.method == "push":
        return await _create_push_camera(db, actor, request, body)
    host, port, secret, channel, adapter_id, verified = await _camera_channel(db, actor, request, body)

    cred = store_credential(db, secret)
    await db.flush()
    cam = build_camera(name=body.name, site_id=body.site_id, host=host, port=port, channel=channel,
                       adapter_id=adapter_id, credential_id=cred.id if cred else None,
                       location_id=body.location_id, verified=verified)
    if "cloud" in getattr(registry.get(adapter_id), "protocols", ()):
        cam.status = "online"   # it has just streamed; the health monitor cannot ping a serial number
    db.add(cam)
    await db.commit()
    await write_audit(action="device.created", actor_id=actor.id, actor_ip=client_ip(request), target_type="camera",
                      target_id=cam.id, detail={"name": cam.name, "host": host, "verified": verified})
    return camera_out(cam)


@router.post("/recorders", status_code=201)
async def create_recorder(body: RecorderCreateIn, request: Request, actor: User = Depends(require_roles(*ADMIN)),
                          db: AsyncSession = Depends(get_db)):
    await _require_site(db, body.site_id)
    host, port, secret, report = await _detect(db, actor, request, body, "recorder")
    _require_ok(report)
    names = {c.channel_no: c.name for c in body.channels}
    channels = [c for c in report.channels if not names or c.channel_no in names]
    if not channels:
        raise api_error(422, "NO_CHANNELS", "None of the selected channels were found on the recorder")

    cred = store_credential(db, secret)
    await db.flush()
    adapter_id = report.selected["adapter"]
    rec = Recorder(name=body.name, site_id=body.site_id, building_id=body.building_id, host=host, port=port,
                   vendor=report.device.get("Manufacturer") or body.vendor_hint, model=report.device.get("Model"),
                   protocol_profile={"adapter": adapter_id}, credential_id=cred.id if cred else None,
                   max_concurrent_streams=body.max_concurrent_streams)
    db.add(rec)
    await db.flush()
    cameras = [build_camera(name=names.get(ch.channel_no) or f"{body.name} - {ch.name}", site_id=body.site_id,
                            host=host, port=port, channel=ch, adapter_id=adapter_id,
                            credential_id=rec.credential_id, recorder_id=rec.id) for ch in channels]
    db.add_all(cameras)
    await db.commit()
    await write_audit(action="device.created", actor_id=actor.id, actor_ip=client_ip(request), target_type="recorder",
                      target_id=rec.id, detail={"name": rec.name, "host": host, "channels": len(cameras)})
    return {**recorder_out(rec, len(cameras)), "cameras": [camera_out(c) for c in cameras]}


# ---- listing / maintenance ----

@router.get("/cameras")
async def list_cameras(site: str | None = None, recorder: str | None = None, status: str | None = None,
                       q: str | None = None, user: User = Depends(require_roles(*VIEW)),
                       db: AsyncSession = Depends(get_db)):
    query = select(Camera).order_by(Camera.name)
    allowed = await accessible_site_ids(db, user)
    if allowed is not None:
        query = query.where(Camera.site_id.in_(allowed))
    if site:
        query = query.where(Camera.site_id == site)
    if recorder:
        query = query.where(Camera.recorder_id == recorder)
    if status:
        query = query.where(Camera.status == status)
    if q:
        query = query.where(func.lower(Camera.name).contains(q.lower()))
    return [camera_out(c) for c in (await db.execute(query)).scalars().all()]


@router.get("/recorders")
async def list_recorders(user: User = Depends(require_roles(*VIEW)), db: AsyncSession = Depends(get_db)):
    query = select(Recorder).order_by(Recorder.name)
    allowed = await accessible_site_ids(db, user)
    if allowed is not None:
        query = query.where(Recorder.site_id.in_(allowed))
    counts = dict((await db.execute(
        select(Camera.recorder_id, func.count()).where(Camera.recorder_id.is_not(None)).group_by(Camera.recorder_id))).all())
    return [recorder_out(r, counts.get(r.id, 0)) for r in (await db.execute(query)).scalars().all()]


@router.patch("/cameras/{camera_id}")
async def patch_camera(camera_id: str, body: CameraPatchIn, request: Request,
                       actor: User = Depends(require_roles(*ADMIN)), db: AsyncSession = Depends(get_db)):
    cam = await db.get(Camera, camera_id)
    if not cam:
        raise api_error(404, "NOT_FOUND", "Camera not found")
    changes = body.model_dump(exclude_unset=True)
    for key, value in changes.items():
        setattr(cam, key, value)
    await db.commit()
    await write_audit(action="device.updated", actor_id=actor.id, actor_ip=client_ip(request), target_type="camera",
                      target_id=cam.id, detail=changes)
    return camera_out(cam)


async def _drop_camera(db: AsyncSession, cam: Camera) -> None:
    for s in cam.streams:
        await mediamtx_client.delete_path(s.media_path)   # best effort; also removes the credentialed source
    await db.delete(cam)


@router.delete("/cameras/{camera_id}")
async def delete_camera(camera_id: str, request: Request, actor: User = Depends(require_roles(*ADMIN)),
                        db: AsyncSession = Depends(get_db)):
    cam = await db.get(Camera, camera_id)
    if not cam:
        raise api_error(404, "NOT_FOUND", "Camera not found")
    own_credential = cam.credential_id if not cam.recorder_id else None
    await _drop_camera(db, cam)
    await db.flush()
    if own_credential and (cred := await db.get(Credential, own_credential)):
        await db.delete(cred)
    await db.commit()
    await write_audit(action="device.deleted", actor_id=actor.id, actor_ip=client_ip(request), target_type="camera",
                      target_id=camera_id, detail={"name": cam.name})
    return {"ok": True}


@router.delete("/recorders/{recorder_id}")
async def delete_recorder(recorder_id: str, request: Request, actor: User = Depends(require_roles(*ADMIN)),
                          db: AsyncSession = Depends(get_db)):
    rec = await db.get(Recorder, recorder_id)
    if not rec:
        raise api_error(404, "NOT_FOUND", "Recorder not found")
    for cam in (await db.execute(select(Camera).where(Camera.recorder_id == recorder_id))).scalars().all():
        await _drop_camera(db, cam)
    await db.flush()
    credential_id = rec.credential_id
    await db.delete(rec)
    await db.flush()
    if credential_id and (cred := await db.get(Credential, credential_id)):
        await db.delete(cred)
    await db.commit()
    await write_audit(action="device.deleted", actor_id=actor.id, actor_ip=client_ip(request), target_type="recorder",
                      target_id=recorder_id, detail={"name": rec.name})
    return {"ok": True}


# ---- PTZ: moving a camera (ONVIF, or the device's own adapter when that controls PTZ itself) ----

# Devices on a network the server reaches directly usually speak ONVIF as well, whichever way their stream
# was found. A recorder channel is matched by its ONVIF channel order, so only ONVIF recorders qualify.
PTZ_CAMERA_ADAPTERS = ("onvif", "rtsp_generic", "vendor_http_profiles", "vendor_api")
PTZ_RECHECK_SECONDS = 86400   # a camera found without PTZ is asked again after a day


def _own_ptz_adapter(cam: Camera) -> DeviceAdapter | None:
    """The camera's adapter when it moves cameras through the vendor's own API instead of ONVIF."""
    adapter = registry.get((cam.protocol_profile or {}).get("adapter") or "")
    return adapter if adapter is not None and adapter.id != "onvif" and callable(getattr(adapter, "ptz_service", None)) else None


def _forget_ptz(cam: Camera) -> None:
    """The connection changed, so what was learnt about the camera's PTZ no longer holds."""
    cam.capabilities = {k: v for k, v in (cam.capabilities or {}).items() if k != "ptz"}


async def _ptz_camera(db: AsyncSession, user: User, camera_id: str) -> Camera:
    cam = await db.get(Camera, camera_id)
    if not cam:
        raise api_error(404, "NOT_FOUND", "Camera not found")
    await ensure_site_access(db, user, cam.site_id)
    return cam


async def _ptz_target(db: AsyncSession, cam: Camera) -> tuple[Target, Secret]:
    try:   # re-validated on every use, like a stream source
        ip = await ssrf.validate_target(cam.host, await site_cidrs(db, cam.site_id))
    except ssrf.TargetRejected as e:
        raise api_error(403, e.reason_code, str(e)) from None
    return Target(host=str(ip), port=cam.port), await load_secret(db, cam.credential_id)


async def _ptz_service(db: AsyncSession, cam: Camera) -> dict | None:
    """The camera's PTZ service, or None when it cannot be moved. The device is asked once and the answer is
    kept in camera.capabilities, so its account sees a single sign-in and not one per viewer."""
    if not cam.enabled:
        return None
    known = (cam.capabilities or {}).get("ptz")
    if known and (known.get("supported") or time.time() - known.get("checked_at", 0) < PTZ_RECHECK_SECONDS):
        return known if known.get("supported") else None
    own = _own_ptz_adapter(cam)
    onvif = registry.get("onvif")
    adapter_id = (cam.protocol_profile or {}).get("adapter")
    if own is None and (not onvif or adapter_id not in (("onvif",) if cam.recorder_id else PTZ_CAMERA_ADAPTERS)):
        return None
    if ptz_probe_limiter.count(cam.id):
        return None
    target, secret = await _ptz_target(db, cam)
    if own is None:
        target.extra["open_ports"] = await scan_ports(target.host, [p for p in HTTP_PORTS if p in get_settings().probe_port_list])
        if not target.extra["open_ports"]:
            ptz_probe_limiter.record(cam.id)   # offline, or no web port at all: not a lasting answer
            return None
    try:
        found = await (own or onvif).ptz_service(target, secret, cam.channel_no or 1)
        answer = {"supported": True, "adapter": (own or onvif).id, **found} if found else {"supported": False, "reason": "NO_PTZ"}
    except AdapterError as e:
        if e.reason_code not in ("AUTH_FAILED", "PROTOCOL_UNSUPPORTED"):
            ptz_probe_limiter.record(cam.id)
            return None
        answer = {"supported": False, "reason": e.reason_code}
    cam.capabilities = {**(cam.capabilities or {}), "ptz": {**answer, "checked_at": int(time.time())}}
    await db.commit()
    return answer if answer["supported"] else None


@router.get("/cameras/{camera_id}/ptz")
async def camera_ptz(camera_id: str, user: User = Depends(require_roles(*OPERATE)), db: AsyncSession = Depends(get_db)):
    """Whether this camera can be moved from here (decides if the camera view shows the arrows)."""
    return {"supported": bool(await _ptz_service(db, await _ptz_camera(db, user, camera_id)))}


@router.post("/cameras/{camera_id}/ptz")
async def move_camera(camera_id: str, body: PtzIn, request: Request, user: User = Depends(require_roles(*OPERATE)),
                      db: AsyncSession = Depends(get_db)):
    """Starts a movement (it ends by itself after a few seconds) or, with all speeds zero, stops it."""
    cam = await _ptz_camera(db, user, camera_id)
    moving = bool(body.pan or body.tilt or body.zoom)
    if moving and not ptz_limiter.hit(user.id):   # a stop is never refused
        raise api_error(429, "RATE_LIMITED", "Too many camera movements. Wait a moment and try again.")
    service = await _ptz_service(db, cam)
    if not service:
        raise api_error(409, "PTZ_UNSUPPORTED", "This camera cannot be moved from here.")
    target, secret = await _ptz_target(db, cam)
    try:
        await registry.get(service.get("adapter") or "onvif").ptz(target, secret, service, body.pan, body.tilt, body.zoom)
    except AdapterError as e:
        raise api_error(502, e.reason_code, e.message) from None
    if moving and ptz_audit_limiter.hit(f"{user.id}:{cam.id}"):
        await write_audit(action="camera.ptz", actor_id=user.id, actor_ip=client_ip(request), target_type="camera",
                          target_id=cam.id, detail={"pan": body.pan, "tilt": body.tilt, "zoom": body.zoom})
    return {"ok": True}


# ---- snapshot from the device itself (adapters whose vendor API offers one) ----

@router.get("/cameras/{camera_id}/snapshot")
async def camera_snapshot(camera_id: str, user: User = Depends(require_roles(*VIEW)), db: AsyncSession = Depends(get_db)):
    """A JPEG taken by the device, for cameras whose adapter can ask for one. Others answer 409."""
    cam = await db.get(Camera, camera_id)
    if not cam:
        raise api_error(404, "NOT_FOUND", "Camera not found")
    await ensure_site_access(db, user, cam.site_id)
    if not cam.enabled:
        raise api_error(409, "CAMERA_DISABLED", "This camera is disabled")
    adapter = registry.get((cam.protocol_profile or {}).get("adapter") or "")
    if adapter is None or type(adapter).snapshot is DeviceAdapter.snapshot:
        raise api_error(409, "SNAPSHOT_UNSUPPORTED", "This device does not offer pictures through its API.")
    if not snapshot_limiter.hit(user.id):
        raise api_error(429, "RATE_LIMITED", "Too many snapshots. Wait a moment and try again.")
    target, secret = await _ptz_target(db, cam)
    try:
        picture = await adapter.snapshot(target, secret, cam.channel_no or 1)
    except AdapterError as e:
        raise api_error(502, e.reason_code, e.message) from None
    return Response(content=picture, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


# ---- status / dashboards / adapters ----

@router.get("/status")
async def fleet_status(user: User = Depends(require_roles(*VIEW)), db: AsyncSession = Depends(get_db)):
    query = select(Camera.id, Camera.status, Camera.enabled)
    allowed = await accessible_site_ids(db, user)
    if allowed is not None:
        query = query.where(Camera.site_id.in_(allowed))
    rows = (await db.execute(query)).all()
    summary: dict[str, int] = {}
    for _, status, enabled in rows:
        key = status if enabled else "disabled"
        summary[key] = summary.get(key, 0) + 1
    return {"total": len(rows), "summary": summary, "cameras": {cid: status for cid, status, _ in rows}}


@router.get("/dashboards")
async def get_dashboard(user: User = Depends(require_roles(*VIEW)), db: AsyncSession = Depends(get_db)):
    d = (await db.execute(select(Dashboard).where(Dashboard.user_id == user.id, Dashboard.is_default))).scalars().first()
    if not d:
        return {"name": "Default", "grid_cols": 2, "grid_rows": 2, "layout": {}}
    return {"name": d.name, "grid_cols": d.grid_cols, "grid_rows": d.grid_rows, "layout": d.layout}


@router.put("/dashboards")
async def save_dashboard(body: DashboardIn, user: User = Depends(require_roles(*OPERATE)),
                         db: AsyncSession = Depends(get_db)):
    d = (await db.execute(select(Dashboard).where(Dashboard.user_id == user.id, Dashboard.is_default))).scalars().first()
    if not d:
        d = Dashboard(user_id=user.id)
        db.add(d)
    d.name, d.grid_cols, d.grid_rows, d.layout = body.name, body.grid_cols, body.grid_rows, body.layout
    await db.commit()
    return {"ok": True}


@router.get("/connection-methods")
async def connection_methods(_: User = Depends(require_roles(*ADMIN))):
    """What the Add Device wizard offers: the methods come from the adapter registry, the brands from the profiles."""
    return {"methods": registry.methods(), "brands": brands()}


@router.post("/brands", status_code=201)
async def create_brand(body: BrandIn, request: Request, actor: User = Depends(require_roles(*ADMIN))):
    """Adds a brand typed in the wizard, with its RTSP stream path. Saving the same name again replaces it."""
    slug = brand_slug(body.name)
    if not slug or slug in builtin_vendor_names() or registry.get(slug):
        raise api_error(409, "ALREADY_EXISTS", "This brand already exists. Pick it from the list.")
    paths = [p.strip() for p in (body.main_path, body.sub_path or "") if p.strip()]
    for path in paths if body.main_path.strip() else [""]:
        if not path.startswith("/") or re.search(r"[\s{}]", path.replace("{ch}", "")):
            raise api_error(422, "INVALID_PATH", "A stream path starts with / and has no spaces. Use {ch} for the channel number.")
    try:
        brand = save_custom_brand(body.name.strip(), paths[0], paths[1] if len(paths) > 1 else None)
    except OSError:
        raise api_error(503, "STORAGE_UNAVAILABLE", "The brand list cannot be written. Check CUSTOM_PROFILES_PATH.") from None
    await write_audit(action="brand.saved", actor_id=actor.id, actor_ip=client_ip(request), target_type="brand",
                      target_id=brand["id"], detail={"name": brand["label"]})
    return brand


@router.get("/adapters")
async def list_adapters(_: User = Depends(require_roles(*ADMIN))):
    return [{"id": a.id, "priority": a.priority, "protocols": list(a.protocols), "version": a.version,
             "requires_vendor_authorization": a.requires_vendor_authorization} for a in registry.ordered()]
