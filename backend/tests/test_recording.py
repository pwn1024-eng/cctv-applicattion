"""Automatic recording: storage profiles, per-device-group settings, gateway reconcile, shipping, retention."""
import json
import os
import time
import uuid
from datetime import timedelta

import pytest
import pytest_asyncio
from conftest import DEVICE_PASSWORD, DEVICE_USER, login
from sqlalchemy import delete, select

from app.core.config import get_settings
from app.core.db import SessionLocal, utcnow
from app.devices.models import Credential
from app.media import mediamtx_client
from app.recording import service, storage
from app.recording.models import RecordingGroup, RecordingSegment, StorageProfile

API = "/api/v1"


def _name(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


@pytest_asyncio.fixture
async def rec_env(client, monkeypatch, tmp_path, fake_gateway):
    """Own staging and local-storage folders, a fake gateway that also lists configured paths, no recording leftovers."""
    s = get_settings()
    monkeypatch.setattr(s, "recordings_dir", str(tmp_path / "staging"))
    monkeypatch.setattr(s, "recordings_gateway_dir", "")
    monkeypatch.setattr(s, "recordings_local_root", str(tmp_path / "store"))
    monkeypatch.setattr(s, "recording_idle_seconds", 60)

    async def list_config_names(prefix):
        return {n for n in fake_gateway["paths"] if n.startswith(prefix)}

    monkeypatch.setattr(mediamtx_client, "list_config_names", list_config_names)
    async with SessionLocal() as db:
        await db.execute(delete(RecordingGroup))
        await db.commit()
    return tmp_path


async def _site(client, headers):
    r = await client.post(f"{API}/sites", json={"name": _name("site"), "allowed_cidrs": []}, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()["id"]


async def _recorder(client, headers, server, site_id):
    body = {"name": _name("dvr"), "site_id": site_id, "host": "10.0.0.50", "port": server.port,
            "username": DEVICE_USER, "password": DEVICE_PASSWORD}
    r = await client.post(f"{API}/recorders", json=body, headers=headers)
    assert r.status_code == 201, r.text
    return {c["channel_no"]: c for c in r.json()["cameras"]}


async def _layout(client, headers, groups):
    """What the Device Groups page saves: groups inside the signed-in user's dashboard layout."""
    d = (await client.get(f"{API}/dashboards", headers=headers)).json()
    r = await client.put(f"{API}/dashboards", json={"name": d["name"], "grid_cols": d["grid_cols"], "grid_rows": d["grid_rows"],
                                                     "layout": {**d["layout"], "groups": groups}}, headers=headers)
    assert r.status_code == 200, r.text


async def _local_profile(client, headers, path="site-a"):
    r = await client.post(f"{API}/recording/storage", json={"name": _name("disk"), "kind": "local", "config": {"path": path}},
                          headers=headers)
    assert r.status_code == 201, r.text
    return r.json()


async def _record_group(client, headers, group_id, profile_id, **extra):
    r = await client.put(f"{API}/recording/groups/{group_id}", json={"storage_profile_id": profile_id, **extra}, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


# ---- storage profiles ----

async def test_storage_profiles_validation_roles_and_no_secret_leak(client, rec_env):
    admin = await login(client)
    # path tricks, bad bucket names and incomplete credentials are refused
    for body in ({"kind": "local", "config": {"path": "../outside"}}, {"kind": "local", "config": {"path": "/abs/../x"}},
                 {"kind": "s3", "config": {"bucket": "UPPER_case"}}, {"kind": "s3", "config": {"bucket": "good-bucket"}, "access_key_id": "AK"},
                 {"kind": "azure", "config": {"account_name": "acct", "container": "videos"}},
                 {"kind": "gcs", "config": {"bucket": "good-bucket"}, "service_account_json": "{not json"},
                 {"kind": "s3", "config": {"bucket": "good-bucket", "prefix": "a/../b"}}):
        r = await client.post(f"{API}/recording/storage", json={"name": _name("bad"), **body}, headers=admin)
        assert r.status_code == 422, (body, r.text)

    secret_key = "SeCrEt/key+" + uuid.uuid4().hex
    r = await client.post(f"{API}/recording/storage", headers=admin, json={
        "name": "cloud-s3", "kind": "s3", "config": {"bucket": "my-bucket", "region": "eu-west-1", "prefix": "cctv"},
        "access_key_id": "AKIAEXAMPLE123", "secret_access_key": secret_key})
    assert r.status_code == 201, r.text
    p = r.json()
    assert p["has_credentials"] and "AKIAEXAMPLE123" not in r.text and secret_key not in r.text
    listing = await client.get(f"{API}/recording/storage", headers=admin)
    assert secret_key not in listing.text and "AKIAEXAMPLE123" not in listing.text

    async with SessionLocal() as db:   # stored encrypted, like device credentials
        cred = await db.get(Credential, (await db.get(StorageProfile, p["id"])).credential_id)
        assert secret_key.encode() not in cred.ciphertext + cred.wrapped_dek + cred.nonce

    assert (await client.post(f"{API}/recording/storage", headers=admin, json={"name": "cloud-s3", "kind": "local",
                                                                              "config": {"path": "x"}})).status_code == 409
    # edit: blank secrets keep the stored ones; the type cannot change
    r = await client.put(f"{API}/recording/storage/{p['id']}", headers=admin, json={
        "name": "cloud-s3-renamed", "kind": "s3", "config": {"bucket": "my-bucket", "region": "eu-west-2", "prefix": "cctv"}})
    assert r.status_code == 200 and r.json()["name"] == "cloud-s3-renamed"
    async with SessionLocal() as db:
        from app.connections.resolver import load_secret
        kept = await load_secret(db, (await db.get(StorageProfile, p["id"])).credential_id)
        assert (kept.username, kept.password) == ("AKIAEXAMPLE123", secret_key)
    r = await client.put(f"{API}/recording/storage/{p['id']}", headers=admin, json={"name": "x", "kind": "local", "config": {"path": "x"}})
    assert r.status_code == 409 and r.json()["detail"]["reason_code"] == "KIND_FIXED"

    # only admins reach the storage settings
    for role in ("operator", "viewer"):
        email, password = f"{_name(role)}@example.com", "Viewer-Password-1"
        assert (await client.post(f"{API}/users", json={"email": email, "password": password, "role": role}, headers=admin)).status_code == 201
        h = await login(client, email, password)
        assert (await client.get(f"{API}/recording/storage", headers=h)).status_code == 403
        assert (await client.put(f"{API}/recording/groups/g1", json={"storage_profile_id": p["id"]}, headers=h)).status_code == 403
    assert (await client.get(f"{API}/recording/storage")).status_code == 401

    # an unused storage can be deleted, with its credential
    assert (await client.delete(f"{API}/recording/storage/{p['id']}", headers=admin)).status_code == 200
    async with SessionLocal() as db:
        assert await db.get(StorageProfile, p["id"]) is None


async def test_custom_endpoint_is_checked_against_the_address_policy(client, rec_env):
    admin = await login(client)
    for endpoint in ("http://127.0.0.1:9000", "http://169.254.169.254"):
        r = await client.post(f"{API}/recording/storage", headers=admin, json={
            "name": _name("minio"), "kind": "s3", "config": {"bucket": "cctv-bucket", "endpoint": endpoint},
            "access_key_id": "a", "secret_access_key": "b"})
        assert r.status_code == 403 and r.json()["detail"]["reason_code"] == "TARGET_BLOCKED", r.text
    r = await client.post(f"{API}/recording/storage", headers=admin, json={
        "name": _name("minio"), "kind": "s3", "config": {"bucket": "cctv-bucket", "endpoint": "http://user:pw@host/path"}})
    assert r.status_code == 422


async def test_local_storage_test_endpoint(client, rec_env):
    admin = await login(client)
    p = await _local_profile(client, admin, "probe-me")
    r = await client.post(f"{API}/recording/storage/{p['id']}/test", headers=admin)
    assert r.status_code == 200 and r.json()["ok"] and r.json()["reason_code"] == "OK", r.text
    assert (rec_env / "store" / "probe-me").is_dir()
    assert list((rec_env / "store" / "probe-me").rglob("*.txt")) == []   # the probe file is removed again


async def test_s3_backend_roundtrip_with_the_real_sdk(rec_env):
    boto3 = pytest.importorskip("boto3")
    moto = pytest.importorskip("moto")
    with moto.mock_aws():
        boto3.client("s3", region_name="us-east-1").create_bucket(Bucket="cctv-bucket")
        from app.adapters.base import Secret
        b = storage.build_backend("s3", {"bucket": "cctv-bucket", "region": "us-east-1", "prefix": "site-a"},
                                  Secret(username="testing", password="testing"))
        f = rec_env / "seg.mp4"
        f.write_bytes(os.urandom(300_000))
        key = storage.segment_key("c" * 36, 1_797_576_143)
        b.put_file(key, f)
        assert b"".join(b.read_chunks(key)) == f.read_bytes()
        listed = boto3.client("s3", region_name="us-east-1").list_objects_v2(Bucket="cctv-bucket", Prefix="site-a/")
        assert [o["Key"] for o in listed["Contents"]] == [f"site-a/{key}"]
        b.probe()
        b.delete(key)
        assert "Contents" not in boto3.client("s3", region_name="us-east-1").list_objects_v2(Bucket="cctv-bucket", Prefix="site-a/")
        # a bucket that is not there maps to a clean code without the SDK's text
        missing = storage.build_backend("s3", {"bucket": "no-such-bucket", "region": "us-east-1"}, Secret(username="t", password="t"))
        with pytest.raises(Exception) as e:
            missing.put_file(key, f)
        err = storage.describe_error(e.value)
        assert err.reason_code == "NOT_FOUND" and "no-such-bucket" not in err.message


def test_azure_and_gcs_backends_build_and_errors_are_sanitised(rec_env):
    pytest.importorskip("azure.storage.blob")
    pytest.importorskip("google.cloud.storage")
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    from app.adapters.base import Secret

    az = storage.build_backend("azure", {"account_name": "acct", "container": "videos", "prefix": "cctv"},
                               Secret(password="a2V5a2V5a2V5a2V5a2V5a2V5a2V5a2V5a2V5a2V5a2V5"))
    assert az.kind == "azure" and az._key("x.mp4") == "cctv/x.mp4"
    pem = rsa.generate_private_key(65537, 2048).private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    info = {"type": "service_account", "project_id": "p", "client_email": "svc@p.iam.gserviceaccount.com", "private_key": pem,
            "token_uri": "https://oauth2.googleapis.com/token"}
    gcs = storage.build_backend("gcs", {"bucket": "cctv-bucket", "prefix": "a"}, Secret(token=json.dumps(info)))
    assert gcs.kind == "gcs" and gcs._key("x.mp4") == "a/x.mp4"

    class Forbidden(Exception):
        code = 403
    assert storage.describe_error(Forbidden("key AKIA... denied")).reason_code == "AUTH_FAILED"
    assert "AKIA" not in storage.describe_error(Forbidden("key AKIA... denied")).message
    assert storage.describe_error(ConnectionRefusedError("10.0.0.1:443")).reason_code == "NETWORK_UNREACHABLE"
    assert storage.describe_error(PermissionError("denied")).reason_code == "PERMISSION_DENIED"


# ---- recording settings of a device group ----

async def test_group_settings_plan_and_gateway_reconcile(client, rec_env, allow_loopback, fake_gateway):
    admin = await login(client)
    site_id = await _site(client, admin)
    cams = await _recorder(client, admin, allow_loopback, site_id)
    ch1, ch2 = cams[1], cams[2]      # channel 2 is H.265 on its main stream
    single = (await client.post(f"{API}/cameras", headers=admin, json={
        "name": _name("ipcam"), "site_id": site_id, "host": "10.0.0.51", "port": allow_loopback.port,
        "rtsp_path": "/live", "username": DEVICE_USER, "password": DEVICE_PASSWORD})).json()
    profile = await _local_profile(client, admin)

    await _layout(client, admin, [{"id": "g-lobby", "name": "Lobby", "description": "",
                                   "camera_ids": [ch1["id"], ch2["id"], single["id"]]}])
    # a group that was never saved cannot be configured
    r = await client.put(f"{API}/recording/groups/unknown", json={"storage_profile_id": profile["id"]}, headers=admin)
    assert r.status_code == 404
    r = await client.put(f"{API}/recording/groups/g-lobby", json={"storage_profile_id": "nope"}, headers=admin)
    assert r.status_code == 404

    out = await _record_group(client, admin, "g-lobby", profile["id"], retention_days=7)
    assert out["recording"]["recorded_cameras"] == 2 and out["recording"]["not_recorded"] == {"NOT_RECORDER_CHANNEL": 1}
    listed = (await client.get(f"{API}/recording/groups", headers=admin)).json()
    assert [g["group_id"] for g in listed] == ["g-lobby"] and listed[0]["recording"]["retention_days"] == 7

    async with SessionLocal() as db:
        state = await service.reconcile_gateway(db)
    assert state == {ch1["id"]: "ok", ch2["id"]: "ok"}
    p1, p2 = fake_gateway["paths"][service.rec_path(ch1["id"])], fake_gateway["paths"][service.rec_path(ch2["id"])]
    port = allow_loopback.port
    assert p1["source"] == f"rtsp://{DEVICE_USER}:s3cret%2FP%40ss@127.0.0.1:{port}/Streaming/Channels/101"
    assert p1["sourceOnDemand"] is False and p1["record"] is True and p1["recordFormat"] == "fmp4"
    assert p1["recordPath"].endswith(f"/{profile['id']}/7/%path/%s") and p1["recordDeleteAfter"] == "0s"
    # H.265 is recorded as the recorder sends it, never through the live view's FFmpeg transcode
    assert p2["source"].endswith("/Streaming/Channels/201") and "runOnDemand" not in p2
    assert single["id"] not in {service.camera_of(n) for n in fake_gateway["paths"]}

    # nothing changes (and nothing restarts) while the plan stays the same
    fake_gateway["paths"][service.rec_path(ch1["id"])]["marker"] = 1
    async with SessionLocal() as db:
        await service.reconcile_gateway(db)
    assert fake_gateway["paths"][service.rec_path(ch1["id"])].get("marker") == 1

    # a camera taken out of the group stops being recorded; a live-view path of the camera is not touched
    fake_gateway["paths"]["cam_other"] = {"source": "rtsp://x"}
    await _layout(client, admin, [{"id": "g-lobby", "name": "Lobby", "description": "", "camera_ids": [ch1["id"]]}])
    async with SessionLocal() as db:
        await service.reconcile_gateway(db)
    assert service.rec_path(ch2["id"]) not in fake_gateway["paths"] and service.rec_path(ch1["id"]) in fake_gateway["paths"]
    assert "cam_other" in fake_gateway["paths"]

    # status per camera, for a viewer limited to the site
    fake_gateway["active"].add(service.rec_path(ch1["id"]))
    status = (await client.get(f"{API}/recording/status", headers=admin)).json()["cameras"]
    assert status[ch1["id"]]["state"] == "recording" and status[ch1["id"]]["group"] == "Lobby"
    assert status[ch1["id"]]["storage"] == profile["name"]

    # switching the group off, or deleting it from the layout, stops the recording
    await _record_group(client, admin, "g-lobby", profile["id"], enabled=False)
    async with SessionLocal() as db:
        await service.reconcile_gateway(db)
    assert not [n for n in fake_gateway["paths"] if n.startswith("rec_")]
    await _record_group(client, admin, "g-lobby", profile["id"])
    async with SessionLocal() as db:
        await service.reconcile_gateway(db)
    assert service.rec_path(ch1["id"]) in fake_gateway["paths"]
    await _layout(client, admin, [])
    async with SessionLocal() as db:
        await service.reconcile_gateway(db)
    assert not [n for n in fake_gateway["paths"] if n.startswith("rec_")]

    # a storage in use cannot be deleted
    r = await client.delete(f"{API}/recording/storage/{profile['id']}", headers=admin)
    assert r.status_code == 409
    assert (await client.delete(f"{API}/recording/groups/g-lobby", headers=admin)).status_code == 200
    assert (await client.delete(f"{API}/recording/storage/{profile['id']}", headers=admin)).status_code == 200


async def test_camera_in_two_groups_is_recorded_once_and_blocked_address_is_skipped(client, rec_env, allow_loopback, fake_gateway, monkeypatch):
    admin = await login(client)
    site_id = await _site(client, admin)
    cams = await _recorder(client, admin, allow_loopback, site_id)
    ch1 = cams[1]
    first, second = await _local_profile(client, admin, "one"), await _local_profile(client, admin, "two")
    await _layout(client, admin, [{"id": "ga", "name": "A", "camera_ids": [ch1["id"]]},
                                  {"id": "gb", "name": "B", "camera_ids": [ch1["id"]]}])
    await _record_group(client, admin, "ga", first["id"])
    out = await _record_group(client, admin, "gb", second["id"])
    assert out["recording"]["recorded_cameras"] == 0 and out["recording"]["not_recorded"] == {"IN_OTHER_GROUP": 1}
    async with SessionLocal() as db:
        await service.reconcile_gateway(db)
    assert f"/{first['id']}/" in fake_gateway["paths"][service.rec_path(ch1["id"])]["recordPath"]

    from app.security import ssrf

    async def blocked(host, cidrs):
        raise ssrf.TargetBlocked("blocked")
    monkeypatch.setattr(ssrf, "validate_target", blocked)
    async with SessionLocal() as db:
        state = await service.reconcile_gateway(db)
    assert state == {ch1["id"]: "blocked"} and service.rec_path(ch1["id"]) not in fake_gateway["paths"]


async def test_gateway_down_is_an_error_only_when_something_must_be_recorded(client, rec_env, allow_loopback, monkeypatch):
    admin = await login(client)
    async def down(prefix):
        raise mediamtx_client.MediaGatewayError("unreachable")
    monkeypatch.setattr(mediamtx_client, "list_config_names", down)
    async with SessionLocal() as db:
        assert await service.reconcile_gateway(db) == {}      # nothing planned: quiet
    site_id = await _site(client, admin)
    ch1 = (await _recorder(client, admin, allow_loopback, site_id))[1]
    profile = await _local_profile(client, admin)
    await _layout(client, admin, [{"id": "g1", "name": "G", "camera_ids": [ch1["id"]]}])
    await _record_group(client, admin, "g1", profile["id"])
    async with SessionLocal() as db:
        with pytest.raises(mediamtx_client.MediaGatewayError):
            await service.reconcile_gateway(db)


# ---- shipping, retention, download ----

def _stage(rec_env, profile_id, retention, camera_id, epoch, size=2048, age=0):
    d = rec_env / "staging" / profile_id / str(retention) / service.rec_path(camera_id)
    d.mkdir(parents=True, exist_ok=True)
    f = d / f"{epoch}.mp4"
    f.write_bytes(b"\x00" * size)
    t = time.time() - age
    os.utime(f, (t, t))
    return f


async def test_finished_segments_are_stored_then_expire(client, rec_env, allow_loopback):
    admin = await login(client)
    site_id = await _site(client, admin)
    cam = (await _recorder(client, admin, allow_loopback, site_id))[1]
    profile = await _local_profile(client, admin, "disk-1")
    now = int(time.time())
    done = _stage(rec_env, profile["id"], 30, cam["id"], now - 1200, age=1190)    # a newer one exists: finished
    idle = _stage(rec_env, profile["id"], 30, cam["id"], now - 600, age=500)      # nobody wrote for 500 s: finished
    live = _stage(rec_env, profile["id"], 30, cam["id"], now - 5, age=1)          # being written
    empty = _stage(rec_env, profile["id"], 30, cam["id"], now - 2000, size=0, age=1990)

    async with SessionLocal() as db:
        result = await service.ship_staged(db)
    assert result["stored"] == 2 and result["failed"] == 0
    assert not done.exists() and not idle.exists() and not empty.exists() and live.exists()
    async with SessionLocal() as db:
        rows = (await db.execute(select(RecordingSegment).where(RecordingSegment.camera_id == cam["id"])
                                 .order_by(RecordingSegment.start_at))).scalars().all()
    assert len(rows) == 2 and all(r.site_id == site_id and r.profile_id == profile["id"] for r in rows)
    assert rows[0].object_key == storage.segment_key(cam["id"], now - 1200)
    assert (rec_env / "store" / "disk-1" / rows[0].object_key).stat().st_size == 2048
    assert abs((rows[0].expires_at - rows[0].end_at) - timedelta(days=30)) < timedelta(seconds=1)

    # the same segment staged again (a crash between storing and cleaning up) is not listed twice
    _stage(rec_env, profile["id"], 30, cam["id"], now - 1200, age=1190)
    async with SessionLocal() as db:
        await service.ship_staged(db)
        assert len((await db.execute(select(RecordingSegment).where(RecordingSegment.camera_id == cam["id"]))).scalars().all()) == 2

    # listing and download follow site access
    segs = (await client.get(f"{API}/recording/segments?camera={cam['id']}", headers=admin)).json()
    assert len(segs) == 2 and segs[0]["storage"] == profile["name"]
    r = await client.get(f"{API}/recording/segments/{segs[1]['id']}/download", headers=admin)
    assert r.status_code == 200 and r.headers["content-type"] == "video/mp4" and len(r.content) == 2048
    email, password = f"{_name('viewer')}@example.com", "Viewer-Password-1"
    uid = (await client.post(f"{API}/users", json={"email": email, "password": password, "role": "viewer"}, headers=admin)).json()["id"]
    viewer = await login(client, email, password)
    assert (await client.get(f"{API}/recording/segments?camera={cam['id']}", headers=viewer)).json() == []
    assert (await client.get(f"{API}/recording/segments/{segs[1]['id']}/download", headers=viewer)).status_code == 403
    await client.put(f"{API}/users/{uid}/site-access", json={"site_ids": [site_id]}, headers=admin)
    viewer = await login(client, email, password)
    assert len((await client.get(f"{API}/recording/segments?camera={cam['id']}", headers=viewer)).json()) == 2
    assert (await client.get(f"{API}/recording/segments/{segs[1]['id']}/download", headers=viewer)).status_code == 200

    # retention: an expired segment leaves the storage and the list, the other one stays
    async with SessionLocal() as db:
        old = (await db.execute(select(RecordingSegment).where(RecordingSegment.id == segs[1]["id"]))).scalar_one()
        old.expires_at = utcnow() - timedelta(minutes=1)
        key = old.object_key
        await db.commit()
        assert await service.sweep_expired(db) >= 1
    assert not (rec_env / "store" / "disk-1" / key).exists()
    assert [s["id"] for s in (await client.get(f"{API}/recording/segments?camera={cam['id']}", headers=admin)).json()] == [segs[0]["id"]]


async def test_retention_zero_keeps_forever_and_storage_with_recordings_is_locked(client, rec_env, allow_loopback):
    admin = await login(client)
    site_id = await _site(client, admin)
    cam = (await _recorder(client, admin, allow_loopback, site_id))[1]
    profile = await _local_profile(client, admin, "forever")
    now = int(time.time())
    _stage(rec_env, profile["id"], 0, cam["id"], now - 900, age=800)
    async with SessionLocal() as db:
        assert (await service.ship_staged(db))["stored"] == 1
        seg = (await db.execute(select(RecordingSegment).where(RecordingSegment.camera_id == cam["id"]))).scalar_one()
        assert seg.expires_at is None
    r = await client.put(f"{API}/recording/storage/{profile['id']}", headers=admin,
                         json={"name": profile["name"], "kind": "local", "config": {"path": "elsewhere"}})
    assert r.status_code == 409 and r.json()["detail"]["reason_code"] == "STORAGE_IN_USE"
    assert (await client.delete(f"{API}/recording/storage/{profile['id']}", headers=admin)).status_code == 409


async def test_storage_failure_keeps_the_segment_and_retries(client, rec_env, allow_loopback, monkeypatch):
    admin = await login(client)
    site_id = await _site(client, admin)
    cam = (await _recorder(client, admin, allow_loopback, site_id))[1]
    profile = await _local_profile(client, admin, "flaky")
    now = int(time.time())
    f = _stage(rec_env, profile["id"], 30, cam["id"], now - 900, age=800)

    secret_text = "AKIA-LEAK-ME"
    working_put_file = storage.LocalBackend.put_file

    def boom(self, key, path):
        raise OSError(f"disk exploded {secret_text}")
    monkeypatch.setattr(storage.LocalBackend, "put_file", boom)
    async with SessionLocal() as db:
        result = await service.ship_staged(db)
    assert result["failed"] == 1 and result["stored"] == 0 and f.exists()
    async with SessionLocal() as db:
        p = await db.get(StorageProfile, profile["id"])
        assert p.last_error and secret_text not in p.last_error and p.last_error.startswith("IO_ERROR")
    listing = (await client.get(f"{API}/recording/storage", headers=admin)).json()
    assert [x["last_error"] for x in listing if x["id"] == profile["id"]][0].startswith("IO_ERROR")
    assert secret_text not in json.dumps(listing)

    monkeypatch.setattr(storage.LocalBackend, "put_file", working_put_file)   # the storage recovers
    async with SessionLocal() as db:
        result = await service.ship_staged(db)
    assert result["stored"] == 1 and not f.exists()
    async with SessionLocal() as db:
        assert (await db.get(StorageProfile, profile["id"])).last_error is None


async def test_local_backend_cannot_leave_its_folder(rec_env):
    b = storage.build_backend("local", {"path": "safe"}, storage.Secret())
    f = rec_env / "x.mp4"
    f.write_bytes(b"x")
    with pytest.raises(storage.StorageError):
        b.put_file("../../escape.mp4", f)
    assert not (rec_env / "escape.mp4").exists()


# ---- backup storage, file format and length, time-lapse, size limit, recording details ----

def _stage_file(rec_env, profile_id, folder, camera_id, epoch, ext="mp4", size=2048, age=0):
    d = rec_env / "staging" / profile_id / folder / service.rec_path(camera_id)
    d.mkdir(parents=True, exist_ok=True)
    f = d / f"{epoch}.{ext}"
    f.write_bytes(b"\x01" * size)
    t = time.time() - age
    os.utime(f, (t, t))
    return f


async def test_group_file_settings_reach_the_gateway_and_are_validated(client, rec_env, allow_loopback, fake_gateway):
    admin = await login(client)
    site_id = await _site(client, admin)
    ch1 = (await _recorder(client, admin, allow_loopback, site_id))[1]
    main, backup = await _local_profile(client, admin, "main-disk"), await _local_profile(client, admin, "backup-disk")
    await _layout(client, admin, [{"id": "g-yard", "name": "Yard", "description": "", "camera_ids": [ch1["id"]]}])

    r = await client.put(f"{API}/recording/groups/g-yard", headers=admin,
                         json={"storage_profile_id": main["id"], "backup_storage_profile_id": main["id"]})
    assert r.status_code == 422 and r.json()["detail"]["reason_code"] == "SAME_STORAGE"
    for bad in ({"timelapse_speed": 3}, {"record_format": "avi"}, {"segment_minutes": 0}, {"segment_minutes": 61}):
        r = await client.put(f"{API}/recording/groups/g-yard", headers=admin, json={"storage_profile_id": main["id"], **bad})
        assert r.status_code == 422, bad

    out = await _record_group(client, admin, "g-yard", main["id"], retention_days=14, backup_storage_profile_id=backup["id"],
                              segment_minutes=20, record_format="ts", timelapse_speed=4)
    rec = out["recording"]
    assert (rec["backup_storage_profile_id"], rec["segment_minutes"], rec["record_format"], rec["timelapse_speed"]) == (
        backup["id"], 20, "ts", 4)
    async with SessionLocal() as db:
        await service.reconcile_gateway(db)
    p = fake_gateway["paths"][service.rec_path(ch1["id"])]
    assert p["recordFormat"] == "mpegts" and p["recordSegmentDuration"] == "20m"
    assert p["recordPath"].endswith(f"/{main['id']}/14.x4.b{backup['id']}/%path/%s")

    # a storage used as a backup is in use too
    assert (await client.delete(f"{API}/recording/storage/{backup['id']}", headers=admin)).status_code == 409
    used = {x["id"]: x["groups"] for x in (await client.get(f"{API}/recording/storage", headers=admin)).json()}
    assert used[main["id"]] == 1 and used[backup["id"]] == 1

    # back to the defaults: the same path settings as before these options existed
    await _record_group(client, admin, "g-yard", main["id"], retention_days=14)
    async with SessionLocal() as db:
        await service.reconcile_gateway(db)
    p = fake_gateway["paths"][service.rec_path(ch1["id"])]
    assert p["recordFormat"] == "fmp4" and p["recordPath"].endswith(f"/{main['id']}/14/%path/%s")
    assert p["recordSegmentDuration"] == f"{get_settings().recording_segment_minutes}m"


async def test_live_view_joins_the_recording_instead_of_dialling_the_recorder_again(client, rec_env, allow_loopback, fake_gateway):
    from app.media.playback import prewarm_live

    admin = await login(client)
    site_id = await _site(client, admin)
    ch1 = (await _recorder(client, admin, allow_loopback, site_id))[1]
    profile = await _local_profile(client, admin)
    await _layout(client, admin, [{"id": "g-share", "name": "Share", "description": "", "camera_ids": [ch1["id"]]}])
    await _record_group(client, admin, "g-share", profile["id"], stream="sub")
    async with SessionLocal() as db:
        await service.reconcile_gateway(db)
    rec, hexid = service.rec_path(ch1["id"]), ch1["id"].replace("-", "")
    wall, orphan = f"cam_{hexid}_sub", f"cam_{'0' * 32}_sub"

    # the gateway reports "10m" back as "10m0s": the same settings, so the path is not written (and reloaded) again
    p = fake_gateway["paths"][rec]
    p["recordSegmentDuration"], p["marker"] = p["recordSegmentDuration"] + "0s", 1
    async with SessionLocal() as db:
        await service.reconcile_gateway(db)
    assert fake_gateway["paths"][rec].get("marker") == 1
    assert service._seconds("1h0m0s") == 3600 and service._seconds("90s") == 90 and service._seconds("soon") is None

    # the wall stream is the recorded one: the viewer is sent to the recording's path, no second path is made
    r = await client.post(f"{API}/media/sessions", json={"camera_id": ch1["id"], "quality": "auto"}, headers=admin)
    assert r.status_code == 200, r.text
    assert f"/{rec}/whep?token=" in r.json()["whep_url"] and f"/{rec}/index.m3u8" in r.json()["hls_url"]
    assert wall not in fake_gateway["paths"] and DEVICE_PASSWORD not in r.text
    # the main stream is not the recorded one: it still gets its own on-demand path
    r = await client.post(f"{API}/media/sessions", json={"camera_id": ch1["id"], "quality": "high"}, headers=admin)
    assert f"/cam_{hexid}_main/whep" in r.json()["whep_url"] and fake_gateway["paths"][f"cam_{hexid}_main"]["sourceOnDemand"] is True

    # keeping the wall connected: an earlier wall path of this channel and a deleted camera's path are released
    fake_gateway["paths"][wall] = {"source": "rtsp://old", "sourceOnDemand": False}
    fake_gateway["paths"][orphan] = {"source": "rtsp://gone", "sourceOnDemand": False}
    async with SessionLocal() as db:
        state = await prewarm_live(db)
    assert state[ch1["id"]] == "warm" and wall not in fake_gateway["paths"] and orphan not in fake_gateway["paths"]
    assert rec in fake_gateway["paths"]

    # recording stopped: live view goes back to its own path
    await client.delete(f"{API}/recording/groups/g-share", headers=admin)
    async with SessionLocal() as db:
        await service.reconcile_gateway(db)
    r = await client.post(f"{API}/media/sessions", json={"camera_id": ch1["id"], "quality": "auto"}, headers=admin)
    assert f"/{wall}/whep" in r.json()["whep_url"] and wall in fake_gateway["paths"]


async def test_segment_is_stored_in_main_and_backup_with_its_details(client, rec_env, allow_loopback):
    admin = await login(client)
    site_id = await _site(client, admin)
    cam = (await _recorder(client, admin, allow_loopback, site_id))[1]
    main, backup = await _local_profile(client, admin, "m-disk"), await _local_profile(client, admin, "b-disk")
    await _layout(client, admin, [{"id": "g-gate", "name": "Gate", "description": "", "camera_ids": [cam["id"]]}])
    await _record_group(client, admin, "g-gate", main["id"], stream="sub", backup_storage_profile_id=backup["id"], record_format="ts")
    now = int(time.time())
    f = _stage_file(rec_env, main["id"], f"30.b{backup['id']}", cam["id"], now - 900, ext="ts", age=800)

    async with SessionLocal() as db:
        assert (await service.ship_staged(db))["stored"] == 1
    assert not f.exists()
    async with SessionLocal() as db:
        rows = (await db.execute(select(RecordingSegment).where(RecordingSegment.camera_id == cam["id"]))).scalars().all()
    assert {r.profile_id for r in rows} == {main["id"], backup["id"]}
    key = storage.segment_key(cam["id"], now - 900, "ts")
    assert all(r.object_key == key and r.object_key.endswith(".ts") for r in rows)
    assert all((r.group_id, r.group_name, r.stream_label, r.record_format, r.timelapse_speed) == ("g-gate", "Gate", "sub", "ts", 1)
               for r in rows)
    assert (rec_env / "store" / "m-disk" / key).is_file() and (rec_env / "store" / "b-disk" / key).is_file()

    segs = (await client.get(f"{API}/recording/segments?group=g-gate", headers=admin)).json()
    assert len(segs) == 2 and {s["format"] for s in segs} == {"ts"} and segs[0]["group_name"] == "Gate"
    r = await client.get(f"{API}/recording/segments/{segs[0]['id']}/download", headers=admin)
    assert r.status_code == 200 and r.headers["content-type"] == "video/mp2t" and ".ts" in r.headers["content-disposition"]


async def test_failing_backup_keeps_the_segment_staged_until_it_works(client, rec_env, allow_loopback, monkeypatch):
    admin = await login(client)
    site_id = await _site(client, admin)
    cam = (await _recorder(client, admin, allow_loopback, site_id))[1]
    main, backup = await _local_profile(client, admin, "ok-disk"), await _local_profile(client, admin, "bad-disk")
    now = int(time.time())
    f = _stage_file(rec_env, main["id"], f"30.b{backup['id']}", cam["id"], now - 900, age=800)
    working = storage.LocalBackend.put_file

    def only_main(self, key, path):
        if self.root.name == "bad-disk":
            raise OSError("backup down")
        return working(self, key, path)
    monkeypatch.setattr(storage.LocalBackend, "put_file", only_main)
    async with SessionLocal() as db:
        result = await service.ship_staged(db)
    assert result["failed"] == 1 and f.exists()
    async with SessionLocal() as db:   # the main copy is listed once, and not stored again on the retry
        assert [r.profile_id for r in (await db.execute(select(RecordingSegment).where(
            RecordingSegment.camera_id == cam["id"]))).scalars().all()] == [main["id"]]

    monkeypatch.setattr(storage.LocalBackend, "put_file", working)
    async with SessionLocal() as db:
        assert (await service.ship_staged(db))["stored"] == 1
        rows = (await db.execute(select(RecordingSegment).where(RecordingSegment.camera_id == cam["id"]))).scalars().all()
    assert sorted(r.profile_id for r in rows) == sorted([main["id"], backup["id"]]) and not f.exists()


async def test_timelapse_is_stored_sped_up_or_in_real_time_without_ffmpeg(client, rec_env, allow_loopback, monkeypatch):
    admin = await login(client)
    site_id = await _site(client, admin)
    cams = await _recorder(client, admin, allow_loopback, site_id)
    profile = await _local_profile(client, admin, "lapse")
    now = int(time.time())

    def fake_ffmpeg(path, speed, ext):
        out = path.with_name(f"{path.stem}.x{speed}.part.{ext}")
        out.write_bytes(b"\x02" * 512)
        return out
    monkeypatch.setattr(service, "make_timelapse", fake_ffmpeg)
    _stage_file(rec_env, profile["id"], "30.x4", cams[1]["id"], now - 900, age=800)
    async with SessionLocal() as db:
        assert (await service.ship_staged(db))["stored"] == 1
        seg = (await db.execute(select(RecordingSegment).where(RecordingSegment.camera_id == cams[1]["id"]))).scalar_one()
    assert seg.object_key == storage.segment_key(cams[1]["id"], now - 900, "mp4", 4) and "-x4." in seg.object_key
    assert seg.timelapse_speed == 4 and seg.size_bytes == 512
    assert not list((rec_env / "staging").rglob("*.part.*"))

    monkeypatch.setattr(service, "make_timelapse", lambda path, speed, ext: None)   # ffmpeg missing or failing
    _stage_file(rec_env, profile["id"], "30.x4", cams[2]["id"], now - 900, age=800)
    async with SessionLocal() as db:
        assert (await service.ship_staged(db))["stored"] == 1
        seg = (await db.execute(select(RecordingSegment).where(RecordingSegment.camera_id == cams[2]["id"]))).scalar_one()
    assert seg.object_key == storage.segment_key(cams[2]["id"], now - 900) and seg.timelapse_speed == 1 and seg.size_bytes == 2048


async def test_size_limit_removes_the_oldest_recordings(client, rec_env, allow_loopback):
    admin = await login(client)
    site_id = await _site(client, admin)
    cam = (await _recorder(client, admin, allow_loopback, site_id))[1]
    name = _name("capped")
    r = await client.post(f"{API}/recording/storage", headers=admin, json={"name": name, "kind": "local",
                                                                          "config": {"path": "capped", "quota_gb": "abc"}})
    assert r.status_code == 422
    r = await client.post(f"{API}/recording/storage", headers=admin, json={"name": name, "kind": "local",
                                                                          "config": {"path": "capped", "quota_gb": 1}})
    assert r.status_code == 201, r.text
    profile = r.json()
    assert profile["config"]["quota_gb"] == 1

    now = int(time.time())
    for i in range(3):   # three 2 KB segments, oldest first
        _stage(rec_env, profile["id"], 0, cam["id"], now - 3000 + i * 600, age=3000 - i * 600 - 10)
    async with SessionLocal() as db:
        assert (await service.ship_staged(db))["stored"] == 3
        assert await service.enforce_quotas(db) == 0   # 6 KB is under 1 GB
        p = await db.get(StorageProfile, profile["id"])
        p.config = {**p.config, "quota_gb": 0.000005}   # 5 KB: the oldest segment must go
        await db.commit()
        oldest = storage.segment_key(cam["id"], now - 3000)
        assert await service.enforce_quotas(db) == 1
        keys = [s.object_key for s in (await db.execute(select(RecordingSegment).where(
            RecordingSegment.profile_id == profile["id"]))).scalars().all()]
    assert oldest not in keys and len(keys) == 2
    assert not (rec_env / "store" / "capped" / oldest).exists()

    # the limit can change while recordings are stored (the location still cannot); 0 removes it
    r = await client.put(f"{API}/recording/storage/{profile['id']}", headers=admin,
                         json={"name": name, "kind": "local", "config": {"path": "capped", "quota_gb": 0}})
    assert r.status_code == 200 and "quota_gb" not in r.json()["config"]


async def test_local_storage_in_any_folder_of_the_server(client, rec_env, allow_loopback):
    admin = await login(client)
    target = rec_env / "my drive" / "CCTV"
    for bad in ("relative/folder", "", str(rec_env.anchor), "C:\\Windows\\cctv" if os.name == "nt" else "/etc/cctv"):
        r = await client.post(f"{API}/recording/storage", headers=admin,
                              json={"name": _name("abs"), "kind": "local", "config": {"path": bad, "absolute": True}})
        assert r.status_code == 422, bad
    r = await client.post(f"{API}/recording/storage", headers=admin,
                          json={"name": _name("abs"), "kind": "local", "config": {"path": str(target), "absolute": True}})
    assert r.status_code == 201, r.text
    profile = r.json()
    assert profile["config"]["absolute"] is True and os.path.normpath(profile["folder"]) == os.path.normpath(str(target.resolve()))
    assert (await client.post(f"{API}/recording/storage/{profile['id']}/test", headers=admin)).json()["ok"] is True

    site_id = await _site(client, admin)
    cam = (await _recorder(client, admin, allow_loopback, site_id))[1]
    now = int(time.time())
    _stage(rec_env, profile["id"], 30, cam["id"], now - 900, age=800)
    async with SessionLocal() as db:
        assert (await service.ship_staged(db))["stored"] == 1
    assert (target / storage.segment_key(cam["id"], now - 900)).is_file()
    # the folder inside the server's recordings folder still works as before
    inside = await _local_profile(client, admin, "inside")
    assert "absolute" not in inside["config"] and os.path.normpath(inside["folder"]).endswith(os.path.join("store", "inside"))


def test_new_nullable_columns_are_added_to_an_existing_table(tmp_path):
    from sqlalchemy import create_engine, inspect, text

    from app.core.db import _add_missing_columns

    engine = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    with engine.begin() as conn:   # recording_groups as it was before the new settings, with one row
        conn.execute(text("CREATE TABLE recording_groups (id VARCHAR(36) PRIMARY KEY, owner_id VARCHAR(36), group_id VARCHAR(64), "
                          "storage_profile_id VARCHAR(36), enabled BOOLEAN, stream_label VARCHAR(8), retention_days INTEGER, "
                          "created_at DATETIME)"))
        conn.execute(text("INSERT INTO recording_groups (id, group_id, retention_days) VALUES ('r1', 'g1', 7)"))
    with engine.begin() as conn:
        _add_missing_columns(conn)
        _add_missing_columns(conn)   # running again changes nothing
    cols = {c["name"] for c in inspect(engine).get_columns("recording_groups")}
    assert {"backup_storage_profile_id", "segment_minutes", "record_format", "timelapse_speed"} <= cols
    with engine.connect() as conn:
        assert tuple(conn.execute(text("SELECT group_id, retention_days, record_format FROM recording_groups")).one()) == ("g1", 7, None)
