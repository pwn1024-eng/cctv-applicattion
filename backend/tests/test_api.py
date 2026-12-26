import uuid

from conftest import ADMIN_EMAIL, DEVICE_PASSWORD, DEVICE_USER, fake_onvif, login
from sqlalchemy import func, select, update

from app.audit.models import AuditLog
from app.audit.service import verify_chain
from app.core.db import SessionLocal
from app.adapters.base import ResolvedSource
from app.devices.models import Camera, Credential, Recorder
from app.media import mediamtx_client, paths
from app.media.playback import prewarm_live
from app.workers import health_monitor

API = "/api/v1"


def _name(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


async def _site(client, headers, cidrs=()):
    r = await client.post(f"{API}/sites", json={"name": _name("site"), "allowed_cidrs": list(cidrs)}, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()["id"]


async def _user(client, headers, role="viewer"):
    email, password = f"{_name(role)}@example.com", "Viewer-Password-1"
    r = await client.post(f"{API}/users", json={"email": email, "password": password, "role": role}, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()["id"], email, password


async def _recorder(client, headers, server, site_id, **extra):
    body = {"name": _name("dvr"), "site_id": site_id, "host": "10.0.0.50", "port": server.port,
            "username": DEVICE_USER, "password": DEVICE_PASSWORD, **extra}
    r = await client.post(f"{API}/recorders", json=body, headers=headers)
    assert r.status_code == 201, r.text
    return r


async def test_health_and_auth_required(client):
    assert (await client.get(f"{API}/health")).json() == {"status": "ok"}
    for path in ("/cameras", "/sites", "/audit", "/users", "/auth/me"):
        assert (await client.get(API + path)).status_code == 401


async def test_login_failure_is_generic_and_audited(client):
    r = await client.post(f"{API}/auth/login", json={"email": ADMIN_EMAIL, "password": "wrong-password"})
    assert r.status_code == 401 and r.json()["detail"]["reason_code"] == "INVALID_CREDENTIALS"
    r2 = await client.post(f"{API}/auth/login", json={"email": "nobody@example.com", "password": "wrong-password"})
    assert r2.json() == r.json()   # unknown user and wrong password are indistinguishable
    headers = await login(client)
    assert (await client.get(f"{API}/auth/me", headers=headers)).json()["role"] == "super_admin"
    actions = [a["action"] for a in (await client.get(f"{API}/audit?action=auth.login", headers=headers)).json()]
    assert "auth.login.failure" in actions and "auth.login.success" in actions


async def test_account_locks_after_repeated_failures(client):
    headers = await login(client)
    _, email, password = await _user(client, headers)
    for _ in range(5):
        await client.post(f"{API}/auth/login", json={"email": email, "password": "bad-password-x"})
    r = await client.post(f"{API}/auth/login", json={"email": email, "password": password})
    assert r.status_code == 401   # correct password, but the account is locked


async def test_refresh_rotation_and_reuse_detection(client):
    await login(client)
    old_cookie = client.cookies.get("refresh_token")
    r = await client.post(f"{API}/auth/refresh")
    assert r.status_code == 200
    new_cookie = client.cookies.get("refresh_token")
    assert new_cookie and new_cookie != old_cookie
    # Replaying the rotated-out token revokes the whole session.
    client.cookies.clear()
    r = await client.post(f"{API}/auth/refresh", headers={"Cookie": f"refresh_token={old_cookie}"})
    assert r.status_code == 401
    r = await client.post(f"{API}/auth/refresh", headers={"Cookie": f"refresh_token={new_cookie}"})
    assert r.status_code == 401


async def test_logout_revokes_access_token(client):
    headers = await login(client)
    assert (await client.post(f"{API}/auth/logout", headers=headers)).status_code == 200
    assert (await client.get(f"{API}/auth/me", headers=headers)).status_code == 401


async def test_role_matrix(client):
    admin = await login(client)
    site_id = await _site(client, admin)
    for role, allowed in (("viewer", False), ("operator", False), ("auditor", False), ("admin", True)):
        _, email, password = await _user(client, admin, role)
        headers = await login(client, email, password)
        r = await client.post(f"{API}/sites", json={"name": _name("s")}, headers=headers)
        assert (r.status_code == 201) == allowed, role
        r = await client.post(f"{API}/cameras/test", json={"host": "10.0.0.1", "site_id": site_id}, headers=headers)
        assert (r.status_code != 403 or r.json()["detail"]["reason_code"] != "FORBIDDEN") == allowed, role
        assert ((await client.get(f"{API}/audit", headers=headers)).status_code == 200) == (role in ("auditor", "admin"))
        assert ((await client.get(f"{API}/cameras", headers=headers)).status_code == 200) == (role != "auditor")
    # an admin cannot mint a super_admin
    _, email, password = await _user(client, admin, "admin")
    headers = await login(client, email, password)
    r = await client.post(f"{API}/users", json={"email": "x@example.com", "password": "Password-12345", "role": "super_admin"},
                          headers=headers)
    assert r.status_code == 403


async def test_blocked_targets_are_rejected_and_audited(client):
    headers = await login(client)
    site_id = await _site(client, headers, cidrs=["0.0.0.0/0"])   # even a wide-open allow-list cannot unblock these
    for host in ("127.0.0.1", "169.254.169.254", "localhost"):
        r = await client.post(f"{API}/cameras/test", json={"host": host, "site_id": site_id}, headers=headers)
        assert r.status_code == 403 and r.json()["detail"]["reason_code"] == "TARGET_BLOCKED", host
    # default deny: a private address without an allow-list entry
    empty_site = await _site(client, headers)
    r = await client.post(f"{API}/cameras/test", json={"host": "192.168.1.50", "site_id": empty_site}, headers=headers)
    assert r.status_code == 403 and r.json()["detail"]["reason_code"] == "TARGET_NOT_ALLOWED"
    # port outside the probe allow-list
    r = await client.post(f"{API}/cameras/test", json={"host": "192.168.1.50", "port": 22, "site_id": site_id}, headers=headers)
    assert r.status_code == 422 and r.json()["detail"]["reason_code"] == "PORT_NOT_ALLOWED"
    denied = [a for a in (await client.get(f"{API}/audit?action=device.test", headers=headers)).json()
              if a["outcome"] == "denied"]
    assert {"127.0.0.1", "169.254.169.254"} <= {a["detail"]["host"] for a in denied}


async def test_wrong_device_password_reports_auth_failed_without_leaking(client, allow_loopback):
    headers = await login(client)
    site_id = await _site(client, headers)
    body = {"host": "10.0.0.50", "port": allow_loopback.port, "username": DEVICE_USER,
            "password": "Wrong-Device-Pass", "site_id": site_id}
    r = await client.post(f"{API}/recorders/test", json=body, headers=headers)
    assert r.status_code == 200
    report = r.json()
    assert report["ok"] is False and report["reason_code"] == "AUTH_FAILED" and report["remediation"]
    assert "Wrong-Device-Pass" not in r.text
    # saving is refused while validation fails
    r = await client.post(f"{API}/recorders", json={**body, "name": "x"}, headers=headers)
    assert r.status_code == 422 and r.json()["detail"]["reason_code"] == "AUTH_FAILED"
    # lockout protection: after 3 rejected attempts the device is not contacted again
    await client.post(f"{API}/recorders/test", json=body, headers=headers)
    before = allow_loopback.requests
    r = await client.post(f"{API}/recorders/test", json=body, headers=headers)
    assert r.status_code == 429 and allow_loopback.requests == before
    audit = (await client.get(f"{API}/audit?limit=500", headers=headers)).text
    assert "Wrong-Device-Pass" not in audit


async def test_unreachable_device_reports_network_unreachable(client, allow_loopback):
    headers = await login(client)
    site_id = await _site(client, headers)
    port = allow_loopback.port
    await allow_loopback.stop()
    r = await client.post(f"{API}/cameras/test", json={"host": "10.0.0.50", "port": port, "site_id": site_id}, headers=headers)
    assert r.json()["reason_code"] == "NETWORK_UNREACHABLE" and "Edge Connector" in r.json()["remediation"]


async def test_single_camera_onboarding_with_pasted_rtsp_url(client, allow_loopback, fake_gateway):
    headers = await login(client)
    site_id = await _site(client, headers)
    url = f"rtsp://{DEVICE_USER}:{DEVICE_PASSWORD.replace('/', '%2F').replace('@', '%40')}@10.0.0.60:{allow_loopback.port}/live"
    r = await client.post(f"{API}/cameras", json={"name": "Lobby", "site_id": site_id, "rtsp_url": url}, headers=headers)
    assert r.status_code == 201, r.text
    cam = r.json()
    assert cam["verified"] and cam["adapter"] == "rtsp_generic" and cam["streams"][0]["codec"] == "h264"
    assert DEVICE_PASSWORD not in r.text and "rtsp://" not in r.text
    assert (await client.delete(f"{API}/cameras/{cam['id']}", headers=headers)).status_code == 200
    assert cam["id"] not in [c["id"] for c in (await client.get(f"{API}/cameras", headers=headers)).json()]


async def test_edit_camera_connection(client, allow_loopback, fake_gateway):
    admin = await login(client)
    site_id = await _site(client, admin)
    quoted = DEVICE_PASSWORD.replace("/", "%2F").replace("@", "%40")
    url = f"rtsp://{DEVICE_USER}:{quoted}@10.0.0.60:{allow_loopback.port}/live"
    cam = (await client.post(f"{API}/cameras", json={"name": "Gate", "site_id": site_id, "rtsp_url": url}, headers=admin)).json()
    assert cam["port"] == allow_loopback.port
    one = f"{API}/cameras/{cam['id']}"

    # name only: saved without contacting the device again
    before = allow_loopback.requests
    r = await client.put(one, json={"name": "Gate 2", "host": "10.0.0.60", "port": allow_loopback.port}, headers=admin)
    assert r.status_code == 200 and r.json()["name"] == "Gate 2" and allow_loopback.requests == before

    # new address, blank credentials and path: the stored password and stream path are reused
    body = {"name": "Gate 3", "host": "10.0.0.61", "port": allow_loopback.port}
    r = await client.post(f"{one}/test", json=body, headers=admin)
    assert r.status_code == 200 and r.json()["ok"] and DEVICE_PASSWORD not in r.text and "rtsp://" not in r.text
    fake_gateway["paths"]["cam_" + cam["id"].replace("-", "") + "_main"] = {"source": "old"}
    r = await client.put(one, json=body, headers=admin)
    assert r.status_code == 200, r.text
    edited = r.json()
    assert (edited["name"], edited["host"], edited["verified"], edited["adapter"]) == ("Gate 3", "10.0.0.61", True, "rtsp_generic")
    assert edited["streams"][0]["codec"] == "h264" and DEVICE_PASSWORD not in r.text and "rtsp://" not in r.text
    assert fake_gateway["paths"] == {}    # the gateway no longer holds the old credentialed source
    r = await client.post(f"{API}/media/sessions", json={"camera_id": cam["id"]}, headers=admin)
    path = r.json()["whep_url"].split("/")[-2]
    assert fake_gateway["paths"][path]["source"] == f"rtsp://{DEVICE_USER}:{quoted}@127.0.0.1:{allow_loopback.port}/live"

    # a wrong new password is refused and nothing changes
    r = await client.put(one, json={**body, "name": "Gate 4", "password": "Wrong-Device-Pass"}, headers=admin)
    assert r.status_code == 422 and r.json()["detail"]["reason_code"] == "AUTH_FAILED" and "Wrong-Device-Pass" not in r.text
    assert [c["name"] for c in (await client.get(f"{API}/cameras?site={site_id}", headers=admin)).json()] == ["Gate 3"]

    # failures: unknown camera, non-admin; the change is audited
    assert (await client.put(f"{API}/cameras/nope", json=body, headers=admin)).status_code == 404
    _, email, password = await _user(client, admin, "operator")
    assert (await client.put(one, json=body, headers=await login(client, email, password))).status_code == 403
    audit = await client.get(f"{API}/audit?action=device.updated", headers=admin)
    assert cam["id"] in [a["target_id"] for a in audit.json()] and DEVICE_PASSWORD not in audit.text


async def test_edit_recorder_connection(client, allow_loopback, fake_gateway):
    admin = await login(client)
    site_id = await _site(client, admin)
    recorder = (await _recorder(client, admin, allow_loopback, site_id)).json()
    one = f"{API}/recorders/{recorder['id']}"
    cam = recorder["cameras"][0]
    assert recorder["port"] == allow_loopback.port

    # name + stream limit only: no device contact
    before = allow_loopback.requests
    body = {"name": "Main DVR", "host": "10.0.0.50", "port": allow_loopback.port, "max_concurrent_streams": 7}
    r = await client.put(one, json=body, headers=admin)
    assert r.status_code == 200, r.text
    assert (r.json()["name"], r.json()["max_concurrent_streams"], r.json()["channel_count"]) == ("Main DVR", 7, 2)
    assert allow_loopback.requests == before

    # new address with the stored credential: every saved channel follows the recorder
    body["host"] = "10.0.0.51"
    r = await client.post(f"{one}/test", json=body, headers=admin)
    assert r.json()["ok"] and [c["channel_no"] for c in r.json()["channels"]] == [1, 2]
    r = await client.put(one, json=body, headers=admin)
    assert r.status_code == 200 and r.json()["host"] == "10.0.0.51" and DEVICE_PASSWORD not in r.text
    cams = (await client.get(f"{API}/cameras?recorder={recorder['id']}", headers=admin)).json()
    assert {c["host"] for c in cams} == {"10.0.0.51"} and {c["id"] for c in cams} == {c["id"] for c in recorder["cameras"]}
    assert all(len(c["streams"]) == 2 for c in cams)
    assert (await client.post(f"{API}/media/sessions", json={"camera_id": cam["id"]}, headers=admin)).status_code == 200

    # a rejected password changes nothing; re-entering the stored one keeps the shared credential row
    async with SessionLocal() as db:
        cred_id = (await db.get(Recorder, recorder["id"])).credential_id
        old = (await db.get(Credential, cred_id)).ciphertext
    r = await client.put(one, json={**body, "password": "Wrong-Device-Pass"}, headers=admin)
    assert r.status_code == 422 and r.json()["detail"]["reason_code"] == "AUTH_FAILED"
    r = await client.put(one, json={**body, "username": DEVICE_USER, "password": DEVICE_PASSWORD}, headers=admin)
    assert r.status_code == 200
    async with SessionLocal() as db:
        assert (await db.get(Recorder, recorder["id"])).credential_id == cred_id
        assert (await db.get(Credential, cred_id)).ciphertext == old    # same secret: not rewritten

    # a recorder channel cannot be edited as a standalone camera
    r = await client.put(f"{API}/cameras/{cam['id']}", json={"name": "x", "host": "10.0.0.51"}, headers=admin)
    assert r.status_code == 409 and r.json()["detail"]["reason_code"] == "RECORDER_CHANNEL"
    assert (await client.put(f"{API}/recorders/nope", json=body, headers=admin)).status_code == 404


async def test_edit_moves_device_to_another_company(client, allow_loopback, fake_gateway):
    admin = await login(client)
    site_a, site_b = await _site(client, admin), await _site(client, admin)
    quoted = DEVICE_PASSWORD.replace("/", "%2F").replace("@", "%40")
    url = f"rtsp://{DEVICE_USER}:{quoted}@10.0.0.60:{allow_loopback.port}/live"
    cam = (await client.post(f"{API}/cameras", json={"name": "Gate", "site_id": site_a, "rtsp_url": url}, headers=admin)).json()
    one = f"{API}/cameras/{cam['id']}"

    # an unknown company is refused and nothing changes
    body = {"name": "Gate", "host": "10.0.0.60", "port": allow_loopback.port}
    r = await client.put(one, json={**body, "site_id": "nope"}, headers=admin)
    assert r.status_code == 422 and r.json()["detail"]["reason_code"] == "INVALID_SITE"
    assert (await client.post(f"{one}/test", json={**body, "site_id": "nope"}, headers=admin)).status_code == 422

    # a camera moves with the stored credential; the connection is checked again for the new company
    before = allow_loopback.requests
    r = await client.put(one, json={**body, "site_id": site_b}, headers=admin)
    assert r.status_code == 200, r.text
    assert r.json()["site_id"] == site_b and allow_loopback.requests > before and DEVICE_PASSWORD not in r.text
    assert [c["id"] for c in (await client.get(f"{API}/cameras?site={site_b}", headers=admin)).json()] == [cam["id"]]
    assert (await client.get(f"{API}/cameras?site={site_a}", headers=admin)).json() == []

    # a failed re-check keeps the camera where it was
    r = await client.put(one, json={**body, "site_id": site_a, "password": "Wrong-Device-Pass"}, headers=admin)
    assert r.status_code == 422
    assert [c["id"] for c in (await client.get(f"{API}/cameras?site={site_b}", headers=admin)).json()] == [cam["id"]]

    # a recorder takes its channels with it
    recorder = (await _recorder(client, admin, allow_loopback, site_a)).json()
    body = {"name": recorder["name"], "host": "10.0.0.50", "port": allow_loopback.port, "site_id": site_b}
    r = await client.put(f"{API}/recorders/{recorder['id']}", json=body, headers=admin)
    assert r.status_code == 200 and r.json()["site_id"] == site_b, r.text
    cams = (await client.get(f"{API}/cameras?recorder={recorder['id']}", headers=admin)).json()
    assert len(cams) == 2 and {c["site_id"] for c in cams} == {site_b}


async def test_recorder_onboarding_playback_and_revocation(client, allow_loopback, fake_gateway):
    admin = await login(client)
    site_id = await _site(client, admin)

    # 1. test: channels discovered, H.265 flagged, nothing leaked
    body = {"host": "10.0.0.50", "port": allow_loopback.port, "username": DEVICE_USER, "password": DEVICE_PASSWORD,
            "site_id": site_id}
    r = await client.post(f"{API}/recorders/test", json=body, headers=admin)
    report = r.json()
    assert report["ok"] and report["selected"]["adapter"] == "vendor_http_profiles"
    assert [c["channel_no"] for c in report["channels"]] == [1, 2]
    assert any("H265" in w for w in report["warnings"])
    assert DEVICE_PASSWORD not in r.text and "rtsp://" not in r.text

    # 2. save: one camera per channel, shared credential
    r = await _recorder(client, admin, allow_loopback, site_id, max_concurrent_streams=2)
    recorder = r.json()
    assert recorder["channel_count"] == 2 and DEVICE_PASSWORD not in r.text and "rtsp://" not in r.text
    cams = {c["channel_no"]: c for c in recorder["cameras"]}
    assert cams[2]["needs_transcode"] and not cams[1]["needs_transcode"]

    # 3. database holds ciphertext only
    async with SessionLocal() as db:
        rec = await db.get(Recorder, recorder["id"])
        cred = await db.get(Credential, rec.credential_id)
        assert DEVICE_PASSWORD.encode() not in cred.ciphertext + cred.wrapped_dek + cred.nonce

    # 4. a viewer without site access sees nothing and cannot open a stream
    viewer_id, email, password = await _user(client, admin)
    viewer = await login(client, email, password)
    assert (await client.get(f"{API}/cameras", headers=viewer)).json() == []
    r = await client.post(f"{API}/media/sessions", json={"camera_id": cams[1]["id"]}, headers=viewer)
    assert r.status_code == 403

    # 5. grant access (revokes old sessions), then play
    r = await client.put(f"{API}/users/{viewer_id}/site-access", json={"site_ids": [site_id]}, headers=admin)
    assert r.status_code == 200
    assert (await client.get(f"{API}/cameras", headers=viewer)).status_code == 401
    viewer = await login(client, email, password)
    assert len((await client.get(f"{API}/cameras", headers=viewer)).json()) == 2

    r = await client.post(f"{API}/media/sessions", json={"camera_id": cams[1]["id"], "quality": "auto"}, headers=viewer)
    assert r.status_code == 200, r.text
    session = r.json()
    assert session["quality"] == "sub" and "/whep?token=" in session["whep_url"]
    assert DEVICE_PASSWORD not in r.text and DEVICE_USER + ":" not in r.text and "rtsp://" not in r.text
    path = session["whep_url"].split("/")[-2]
    # the gateway (server side only) received the credentialed, IP-pinned source
    source = fake_gateway["paths"][path]["source"]
    assert source == f"rtsp://{DEVICE_USER}:s3cret%2FP%40ss@127.0.0.1:{allow_loopback.port}/Streaming/Channels/102"
    assert fake_gateway["paths"][path]["sourceOnDemand"] is False   # the wall stream stays connected: tiles open instantly

    # 6. H.265 main stream -> on-demand FFmpeg transcode
    r = await client.post(f"{API}/media/sessions", json={"camera_id": cams[2]["id"], "quality": "high"}, headers=viewer)
    h265 = r.json()
    assert h265["needs_transcode"] and h265["quality"] == "main"
    cfg = fake_gateway["paths"][h265["whep_url"].split("/")[-2]]
    assert cfg["runOnDemand"].startswith("ffmpeg ") and "libx264" in cfg["runOnDemand"] and "source" not in cfg

    # 7. MediaMTX auth hook
    hook = "/internal/media/auth"
    ok = {"action": "read", "path": path, "protocol": "webrtc", "ip": "203.0.113.9", "query": f"token={session['token']}"}
    assert (await client.post(hook, json=ok)).status_code == 200
    assert (await client.post(hook, json={**ok, "query": ""})).status_code == 401                 # no token
    assert (await client.post(hook, json={**ok, "path": "cam_other_main"})).status_code == 401     # token bound to its path
    assert (await client.post(hook, json={**ok, "action": "publish"})).status_code == 401          # remote publish
    assert (await client.post(hook, json={"action": "publish", "path": path, "ip": "127.0.0.1"})).status_code == 200
    api_token = viewer["Authorization"].split()[1]
    assert (await client.post(hook, json={**ok, "query": f"token={api_token}"})).status_code == 401  # wrong token type

    # 8. recorder connection budget (2): two other channels busy -> third is refused, joining a busy one is fine
    other = [p for p in fake_gateway["paths"] if p != path]
    fake_gateway["active"] = {other[0], "cam_" + cams[1]["id"].replace("-", "") + "_main"}
    r = await client.post(f"{API}/media/sessions", json={"camera_id": cams[1]["id"], "quality": "low"}, headers=viewer)
    assert r.status_code == 409 and r.json()["detail"]["reason_code"] == "RECORDER_BUDGET_EXCEEDED"
    r = await client.post(f"{API}/media/sessions", json={"camera_id": cams[1]["id"], "quality": "high"}, headers=viewer)
    assert r.status_code == 200
    fake_gateway["active"] = set()

    # 9. disabling the user invalidates the still-unexpired playback token immediately
    assert (await client.patch(f"{API}/users/{viewer_id}", json={"is_active": False}, headers=admin)).status_code == 200
    assert (await client.post(hook, json=ok)).status_code == 401
    assert (await client.get(f"{API}/cameras", headers=viewer)).status_code == 401

    # 10. audit trail is complete and the hash chain verifies
    actions = {a["action"] for a in (await client.get(f"{API}/audit?limit=500", headers=admin)).json()}
    assert {"device.test", "device.created", "stream.session.created", "user.disabled", "policy.changed"} <= actions
    assert (await client.get(f"{API}/audit/verify", headers=admin)).json()["ok"] is True

    # 11. deleting the recorder removes cameras, credential and gateway paths
    assert (await client.delete(f"{API}/recorders/{recorder['id']}", headers=admin)).status_code == 200
    assert fake_gateway["paths"] == {}
    async with SessionLocal() as db:
        assert await db.get(Credential, cred.id) is None


async def test_recorded_playback_from_recorder_storage(client, allow_loopback, fake_gateway):
    admin = await login(client)
    site_id = await _site(client, admin)
    cams = {c["channel_no"]: c for c in (await _recorder(client, admin, allow_loopback, site_id)).json()["cameras"]}
    assert cams[1]["playback"] is True

    # the recorder's own playback URL, with the wall-clock time the user picked, reaches the gateway only
    body = {"camera_id": cams[1]["id"], "start": "2024-05-01T10:15:00+05:30"}
    r = await client.post(f"{API}/media/playback", json=body, headers=admin)
    assert r.status_code == 200, r.text
    session = r.json()
    assert session["quality"] == "recorded" and "/whep?token=" in session["whep_url"]
    assert DEVICE_PASSWORD not in r.text and DEVICE_USER + ":" not in r.text and "rtsp://" not in r.text
    path = session["whep_url"].split("/")[-2]
    assert path.startswith("pb_") and fake_gateway["paths"][path]["source"] == (
        f"rtsp://{DEVICE_USER}:s3cret%2FP%40ss@127.0.0.1:{allow_loopback.port}"
        "/Streaming/tracks/101?starttime=20240501T101500Z&endtime=20240501T111500Z")

    # the token is bound to that playback path
    hook = {"action": "read", "path": path, "protocol": "webrtc", "ip": "203.0.113.9", "query": f"token={session['token']}"}
    assert (await client.post("/internal/media/auth", json=hook)).status_code == 200
    assert (await client.post("/internal/media/auth", json={**hook, "path": path + "x"})).status_code == 401

    # seeking reuses the same path; an H.265 channel is transcoded on demand
    r = await client.post(f"{API}/media/playback", json={**body, "start": "2024-05-01T12:00:00+05:30"}, headers=admin)
    assert r.json()["whep_url"].split("/")[-2] == path and "starttime=20240501T120000Z" in fake_gateway["paths"][path]["source"]
    r = await client.post(f"{API}/media/playback", json={**body, "camera_id": cams[2]["id"]}, headers=admin)
    cfg = fake_gateway["paths"][r.json()["whep_url"].split("/")[-2]]
    assert r.json()["needs_transcode"] and "/Streaming/tracks/201?starttime=" in cfg["runOnDemand"]

    # failures: future time, no site access, unknown camera, a device without a playback pattern
    r = await client.post(f"{API}/media/playback", json={**body, "start": "2999-01-01T00:00:00Z"}, headers=admin)
    assert r.status_code == 422 and r.json()["detail"]["reason_code"] == "INVALID_TIME"
    assert (await client.post(f"{API}/media/playback", json={**body, "start": "2024-05-01T10:15:00"}, headers=admin)).status_code == 422
    _, email, password = await _user(client, admin)
    viewer = await login(client, email, password)
    assert (await client.post(f"{API}/media/playback", json=body, headers=viewer)).status_code == 403
    assert (await client.post(f"{API}/media/playback", json={**body, "camera_id": "nope"}, headers=admin)).status_code == 404
    url = f"rtsp://{DEVICE_USER}:{DEVICE_PASSWORD.replace('/', '%2F').replace('@', '%40')}@10.0.0.60:{allow_loopback.port}/live"
    single = (await client.post(f"{API}/cameras", json={"name": _name("cam"), "site_id": site_id, "rtsp_url": url}, headers=admin)).json()
    assert single["playback"] is False
    r = await client.post(f"{API}/media/playback", json={**body, "camera_id": single["id"]}, headers=admin)
    assert r.status_code == 409 and r.json()["detail"]["reason_code"] == "PLAYBACK_UNSUPPORTED"

    # leaving playback removes the credentialed path
    assert (await client.delete(f"{API}/media/playback/{cams[1]['id']}", headers=admin)).status_code == 200
    assert path not in fake_gateway["paths"]
    assert (await client.delete(f"{API}/media/playback/nope", headers=admin)).status_code == 404
    actions = {a["action"] for a in (await client.get(f"{API}/audit?limit=500", headers=admin)).json()}
    assert "stream.playback.created" in actions


async def test_gateway_down_is_reported_cleanly(client, allow_loopback):
    admin = await login(client)
    site_id = await _site(client, admin)
    cam = (await _recorder(client, admin, allow_loopback, site_id)).json()["cameras"][0]
    r = await client.post(f"{API}/media/sessions", json={"camera_id": cam["id"]}, headers=admin)
    assert r.status_code == 503 and r.json()["detail"]["reason_code"] == "MEDIA_GATEWAY_UNAVAILABLE"
    assert DEVICE_PASSWORD not in r.text


async def test_audit_tampering_is_detected(client):
    admin = await login(client)
    assert (await verify_chain())["ok"]
    async with SessionLocal() as db:
        row_id = (await db.execute(select(AuditLog.id).order_by(AuditLog.id.desc()).limit(1).offset(1))).scalar()
        original = (await db.execute(select(AuditLog.outcome).where(AuditLog.id == row_id))).scalar()
        await db.execute(update(AuditLog).where(AuditLog.id == row_id).values(outcome="edited"))
        await db.commit()
    result = (await client.get(f"{API}/audit/verify", headers=admin)).json()
    assert result["ok"] is False and result["first_bad_id"] == row_id
    async with SessionLocal() as db:   # restore so other tests see a valid chain
        await db.execute(update(AuditLog).where(AuditLog.id == row_id).values(outcome=original))
        await db.commit()
    assert (await verify_chain())["ok"]


async def test_health_monitor_state_transitions(client, allow_loopback, monkeypatch):
    admin = await login(client)
    site_id = await _site(client, admin)
    cam_id = (await _recorder(client, admin, allow_loopback, site_id)).json()["cameras"][0]["id"]
    health_monitor._failures.clear()

    async def status():
        return (await client.get(f"{API}/status", headers=admin)).json()["cameras"][cam_id]

    assert await status() == "unknown"
    await health_monitor.run_once()
    assert await status() == "online"
    await allow_loopback.stop()                      # "unplug" the recorder
    await health_monitor.run_once()
    assert await status() == "degraded"              # flap damping: not offline on the first miss
    await health_monitor.run_once()
    await health_monitor.run_once()
    assert await status() == "offline"
    await allow_loopback.start()                     # port changes, so point the monitor's view at the new one
    monkeypatch.setattr(health_monitor, "stream_port", lambda cam: allow_loopback.port)
    await health_monitor.run_once()
    assert await status() == "online"


async def test_single_user_mode_keeps_only_the_configured_admin(client, monkeypatch):
    from app.core.config import get_settings
    from app.main import enforce_single_user

    admin = await login(client)
    _, email, password = await _user(client, admin)
    s = get_settings()
    monkeypatch.setattr(s, "single_user_mode", True)
    monkeypatch.setattr(s, "bootstrap_admin_email", "solo@example.com")
    monkeypatch.setattr(s, "bootstrap_admin_password", "Solo-Password-1")
    try:
        await enforce_single_user()
        # every other account (including the previous admin) is disabled and signed out
        assert (await client.get(f"{API}/auth/me", headers=admin)).status_code == 401
        for e, p in ((email, password), (ADMIN_EMAIL, "Admin-Password-123")):
            assert (await client.post(f"{API}/auth/login", json={"email": e, "password": p})).status_code == 401
        r = await client.post(f"{API}/auth/login", json={"email": "solo@example.com", "password": "Solo-Password-1"})
        assert r.status_code == 200 and r.json()["single_user"] is True and r.json()["user"]["role"] == "super_admin"
        solo = {"Authorization": f"Bearer {r.json()['access_token']}"}
        users = (await client.get(f"{API}/users", headers=solo)).json()
        assert [u["email"] for u in users if u["is_active"]] == ["solo@example.com"]
        # nobody can be added or re-enabled
        r = await client.post(f"{API}/users", json={"email": "new@example.com", "password": "Password-12345"}, headers=solo)
        assert r.status_code == 403 and r.json()["detail"]["reason_code"] == "SINGLE_USER_MODE"
        other = next(u["id"] for u in users if u["email"] == email)
        assert (await client.patch(f"{API}/users/{other}", json={"is_active": True}, headers=solo)).status_code == 403
        # a changed configured password replaces the old one on the next start
        monkeypatch.setattr(s, "bootstrap_admin_password", "Solo-Password-2")
        await enforce_single_user()
        assert (await client.get(f"{API}/auth/me", headers=solo)).status_code == 401
        r = await client.post(f"{API}/auth/login", json={"email": "solo@example.com", "password": "Solo-Password-2"})
        assert r.status_code == 200
    finally:   # hand the shared test database back to the normal admin
        monkeypatch.setattr(s, "bootstrap_admin_email", ADMIN_EMAIL)
        monkeypatch.setattr(s, "bootstrap_admin_password", "Admin-Password-123")
        await enforce_single_user()
        monkeypatch.setattr(s, "single_user_mode", False)


async def test_connection_methods_catalogue_and_custom_brand(client, allow_loopback):
    from pathlib import Path

    from app.adapters.vendor_http import adapter as profiles
    from app.core.config import get_settings

    admin = await login(client)
    site_id = await _site(client, admin)
    _, email, password = await _user(client, admin)
    assert (await client.get(f"{API}/connection-methods", headers=await login(client, email, password))).status_code == 403
    admin = await login(client)
    catalogue = (await client.get(f"{API}/connection-methods", headers=admin)).json()
    methods = {m["id"]: m for m in catalogue["methods"]}
    assert methods["auto"]["available"] and methods["vendor_api"]["available"] and not methods["cloud"]["available"]
    assert {"id": "hikvision", "label": "Hikvision", "custom": False} in catalogue["brands"]

    try:
        r = await client.post(f"{API}/brands", json={"name": "Hikvision", "main_path": "/x"}, headers=admin)
        assert r.status_code == 409
        for bad in ("no-slash", "/has space", "/odd{x}", " "):
            r = await client.post(f"{API}/brands", json={"name": "Acme Cam", "main_path": bad}, headers=admin)
            assert r.status_code == 422 and r.json()["detail"]["reason_code"] == "INVALID_PATH", bad
        body = {"name": "Acme Cam", "main_path": "/Streaming/Channels/{ch}01", "sub_path": "/Streaming/Channels/{ch}02"}
        r = await client.post(f"{API}/brands", json=body, headers=admin)
        assert r.status_code == 201 and r.json() == {"id": "acme_cam", "label": "Acme Cam", "custom": True}
        assert (await client.post(f"{API}/brands", json=body, headers=admin)).status_code == 201   # saving again replaces
        brands = (await client.get(f"{API}/connection-methods", headers=admin)).json()["brands"]
        assert [b for b in brands if b["custom"]] == [{"id": "acme_cam", "label": "Acme Cam", "custom": True}]

        # the new brand is selectable: only the chosen method runs and the brand's pattern is tried first
        r = await client.post(f"{API}/recorders/test", headers=admin, json={
            "host": "10.0.0.50", "port": allow_loopback.port, "username": DEVICE_USER, "password": DEVICE_PASSWORD,
            "site_id": site_id, "method": "vendor_http_profiles", "vendor_hint": "acme_cam"})
        report = r.json()
        assert report["ok"] and [a["adapter"] for a in report["attempts"]] == ["vendor_http_profiles"]
        assert "custom_acme_cam" in report["message"] and len(report["channels"]) == 2
    finally:
        Path(get_settings().custom_profiles_path).unlink(missing_ok=True)
        profiles.load_profiles.cache_clear()


async def test_stream_url_field_and_unknown_method(client, allow_loopback, fake_gateway):
    admin = await login(client)
    site_id = await _site(client, admin)
    quoted = DEVICE_PASSWORD.replace("/", "%2F").replace("@", "%40")
    url = f"rtsp://{DEVICE_USER}:{quoted}@10.0.0.60:{allow_loopback.port}/live"
    r = await client.post(f"{API}/cameras", json={"name": _name("cam"), "site_id": site_id, "stream_url": url}, headers=admin)
    assert r.status_code == 201 and r.json()["adapter"] == "rtsp_generic" and DEVICE_PASSWORD not in r.text
    r = await client.post(f"{API}/cameras/test", json={"site_id": site_id, "stream_url": "ftp://10.0.0.60/x"}, headers=admin)
    assert r.status_code == 422 and r.json()["detail"]["reason_code"] == "INVALID_URL"
    r = await client.post(f"{API}/cameras/test", json={"site_id": site_id, "host": "10.0.0.60", "method": "nope"}, headers=admin)
    assert r.status_code == 422 and r.json()["detail"]["reason_code"] == "UNKNOWN_METHOD"
    # a non-RTSP URL goes to the stream_url adapter only and keeps its own scheme when saved
    body = {"site_id": site_id, "stream_url": f"rtmp://10.0.0.60:{allow_loopback.port}/live/key"}
    report = (await client.post(f"{API}/cameras/test", json=body, headers=admin)).json()
    assert report["ok"] and report["selected"] == {"adapter": "stream_url", "protocol": "rtmp"}
    r = await client.post(f"{API}/cameras", json={**body, "name": _name("cam")}, headers=admin)
    assert r.status_code == 201 and r.json()["adapter"] == "stream_url" and "rtmp://" not in r.text


async def test_hik_partner_cloud_camera_by_serial(client, fake_gateway, monkeypatch):
    """A cloud device is named by serial number: no address is validated or scanned, and the gateway
    path is an on-demand worker command instead of a pulled URL."""
    from app.adapters.cloud import hik_partner
    from app.core.config import get_settings

    admin = await login(client)
    site_id = await _site(client, admin)   # no allowed networks: a cloud device needs none
    body = {"site_id": site_id, "method": "hik_partner", "host": "L52242588", "port": 2}
    calls: list[tuple] = []
    answer = {"ok": True, "streams": [{"label": "main", "codec": "h265", "audio": "aac"}, {"label": "sub", "codec": "h264", "audio": None}]}

    def fake_probe(serial, channel, safe_key):
        calls.append((serial, channel, safe_key))
        return answer

    monkeypatch.setattr(hik_partner, "run_probe", fake_probe)

    # not set up on this server: the worker is never started
    report = (await client.post(f"{API}/cameras/test", json=body, headers=admin)).json()
    assert not report["ok"] and report["reason_code"] == "VENDOR_AUTH_REQUIRED" and not calls

    s = get_settings()
    for key, value in {"hpnet_worker_path": r"C:\Tools\hpnet worker\hpnet-worker.exe", "hpnet_sdk_dir": r"D:\Hikvision\lib\HPNetSDK",
                       "hpnet_ak_file": r"D:\secrets\ak.txt", "hpnet_sk_file": r"D:\secrets\sk.txt",
                       "hpnet_domain": "https://api.example.com/"}.items():
        monkeypatch.setattr(s, key, value)

    for bad in ("10.0.0.5", "x"):   # an address or a short word is not a serial number
        report = (await client.post(f"{API}/cameras/test", json={**body, "host": bad}, headers=admin)).json()
        assert not report["ok"] and not calls, bad
    r = await client.post(f"{API}/recorders/test", json=body, headers=admin)
    assert r.status_code == 422 and r.json()["detail"]["reason_code"] == "CAMERA_ONLY"

    report = (await client.post(f"{API}/cameras/test", json=body, headers=admin)).json()
    assert report["ok"] and report["selected"] == {"adapter": "hik_partner", "protocol": "cloud"} and report["open_ports"] == []
    assert report["channels"][0]["channel_no"] == 2 and [x["codec"] for x in report["channels"][0]["streams"]] == ["h265", "h264"]
    assert "hpnet://" not in str(report) and "H265" in report["warnings"][0]

    # SDK error codes become the wizard's reason codes
    for error, reason in ((317, "VENDOR_AUTH_REQUIRED"), (801, "NETWORK_UNREACHABLE"), (3011, "AUTH_FAILED"), (9999, "PROTOCOL_UNSUPPORTED")):
        answer = {"ok": False, "error": error, "stage": "start"}
        report = (await client.post(f"{API}/cameras/test", json={**body, "host": f"SER{error:06d}"}, headers=admin)).json()
        assert report["reason_code"] == reason, error
    answer = {"ok": True, "streams": [{"label": "main", "codec": "h265", "audio": "aac"}, {"label": "sub", "codec": "h264", "audio": None}]}

    from app.devices.routes import test_limiter
    test_limiter.reset()   # this test runs more connection tests than one user may start in a minute
    calls.clear()
    r = await client.post(f"{API}/cameras", json={**body, "name": _name("cloud"), "password": "ABCDEF"}, headers=admin)
    assert r.status_code == 201, r.text
    cam = r.json()
    assert calls == [("L52242588", 2, "ABCDEF")] and "ABCDEF" not in r.text
    assert (cam["adapter"], cam["host"], cam["port"], cam["status"], cam["playback"]) == ("hik_partner", "L52242588", 2, "online", True)

    # viewing: the sub stream is copied, the H.265 main stream is transcoded; paths with backslashes or spaces survive
    r = await client.post(f"{API}/media/sessions", json={"camera_id": cam["id"]}, headers=admin)
    assert r.status_code == 200 and r.json()["quality"] == "sub"
    sub = fake_gateway["paths"][r.json()["whep_url"].split("/")[-2]]
    assert sub["runOnDemand"] == (
        '"C:/Tools/hpnet worker/hpnet-worker.exe" "stream" "--sdk-dir" "D:/Hikvision/lib/HPNetSDK" "--ak-file" "D:/secrets/ak.txt" '
        '"--sk-file" "D:/secrets/sk.txt" "--domain" "https://api.example.com" "--serial" "L52242588" "--channel" "1" '
        '"--stream" "1" "--safekey" "ABCDEF" --out rtsp://localhost:$RTSP_PORT/$MTX_PATH')
    assert "source" not in sub and sub["runOnDemandRestart"] is True
    r = await client.post(f"{API}/media/sessions", json={"camera_id": cam["id"], "quality": "high"}, headers=admin)
    main = fake_gateway["paths"][r.json()["whep_url"].split("/")[-2]]
    assert '"--stream" "0"' in main["runOnDemand"] and '"--transcode"' in main["runOnDemand"]

    # recorded playback: the worker plays the device's own recording of the picked wall-clock time, once
    r = await client.post(f"{API}/media/playback", json={"camera_id": cam["id"], "start": "2024-05-01T10:15:00+05:30"}, headers=admin)
    assert r.status_code == 200 and r.json()["quality"] == "recorded" and "ABCDEF" not in r.text
    recorded = fake_gateway["paths"][r.json()["whep_url"].split("/")[-2]]
    assert recorded["runOnDemand"] == (
        '"C:/Tools/hpnet worker/hpnet-worker.exe" "playback" "--sdk-dir" "D:/Hikvision/lib/HPNetSDK" "--ak-file" "D:/secrets/ak.txt" '
        '"--sk-file" "D:/secrets/sk.txt" "--domain" "https://api.example.com" "--serial" "L52242588" "--channel" "2" '
        '"--start" "20240501T101500" "--stop" "20240501T111500" "--safekey" "ABCDEF" "--transcode" '
        '--out rtsp://localhost:$RTSP_PORT/$MTX_PATH')
    assert recorded["runOnDemandRestart"] is False
    assert (await client.post(f"{API}/media/playback", json={"camera_id": cam["id"], "start": "2999-01-01T00:00:00Z"}, headers=admin)).status_code == 422
    assert (await client.delete(f"{API}/media/playback/{cam['id']}", headers=admin)).status_code == 200

    # on a server where the cloud is not set up, playback is not offered
    monkeypatch.setattr(s, "hpnet_domain", "")
    listed = next(c for c in (await client.get(f"{API}/cameras", headers=admin)).json() if c["id"] == cam["id"])
    assert listed["playback"] is False
    r = await client.post(f"{API}/media/playback", json={"camera_id": cam["id"], "start": "2024-05-01T10:15:00+05:30"}, headers=admin)
    assert r.status_code == 409 and r.json()["detail"]["reason_code"] == "PLAYBACK_UNSUPPORTED"
    monkeypatch.setattr(s, "hpnet_domain", "https://api.example.com/")

    # health: a serial number cannot be pinged, so the state only changes while the camera is streaming
    async def status():
        return (await client.get(f"{API}/status", headers=admin)).json()["cameras"][cam["id"]]

    health_monitor._failures.clear()
    await health_monitor.run_once()
    assert await status() == "online"

    # editing keeps the cloud method and the stored verification code when the form leaves them blank
    calls.clear()
    r = await client.put(f"{API}/cameras/{cam['id']}", json={"name": "Renamed", "host": "L52242588", "port": 3}, headers=admin)
    assert r.status_code == 200 and r.json()["port"] == 3 and calls == [("L52242588", 3, "ABCDEF")]


async def test_push_camera_stream_key_publish_auth_and_health(client, allow_loopback, fake_gateway):
    admin = await login(client)
    site_id = await _site(client, admin)
    r = await client.post(f"{API}/cameras", json={"name": _name("push"), "site_id": site_id, "method": "push"}, headers=admin)
    assert r.status_code == 201, r.text
    cam = r.json()
    key, path = cam["push"]["key"], cam["push"]["path"]
    assert cam["adapter"] == "push" and cam["host"] == "" and len(key) >= 32 and key in cam["push"]["whip_url"]
    assert fake_gateway["paths"][path] == {"source": "publisher"}
    assert key not in (await client.get(f"{API}/cameras", headers=admin)).text   # shown once, never read back

    hook = "/internal/media/auth"

    async def publish(**body):
        return (await client.post(hook, json={"action": "publish", "path": path, "ip": "203.0.113.9", **body})).status_code

    assert await publish() == 401 and await publish(query="key=wrong") == 401 and await publish(password="wrong") == 401
    assert await publish(query=f"key={key}") == 200 and await publish(user="push", password=key) == 200   # RTMP/WHIP, RTSP/SRT
    assert await publish(query=f"key={key}", path=path + "x") == 401
    # the key of a push camera opens no other camera's path
    pull = (await _recorder(client, admin, allow_loopback, site_id)).json()["cameras"][0]
    assert await publish(query=f"key={key}", path="cam_" + pull["id"].replace("-", "") + "_main") == 401

    # viewing: no address is resolved, the gateway path stays a publisher path
    r = await client.post(f"{API}/media/sessions", json={"camera_id": cam["id"]}, headers=admin)
    assert r.status_code == 200 and fake_gateway["paths"][path] == {"source": "publisher"}

    # health: online while something publishes to the path
    async def status():
        return (await client.get(f"{API}/status", headers=admin)).json()["cameras"][cam["id"]]

    health_monitor._failures.clear()
    fake_gateway["active"] = {path}
    await health_monitor.run_once()
    assert await status() == "online"
    fake_gateway["active"] = set()
    await health_monitor.run_once()
    assert await status() == "degraded"

    # editing changes the name only; there is no connection to test
    one = f"{API}/cameras/{cam['id']}"
    r = await client.put(one, json={"name": "Renamed push", "host": "10.9.9.9"}, headers=admin)
    assert r.status_code == 200 and r.json()["name"] == "Renamed push" and r.json()["adapter"] == "push" and r.json()["host"] == ""
    assert (await client.post(f"{one}/test", json={"host": "10.9.9.9"}, headers=admin)).status_code == 409

    # a new key replaces the old one; only push cameras have one
    new_key = (await client.post(f"{one}/push-key", headers=admin)).json()["push"]["key"]
    assert new_key != key and await publish(query=f"key={key}") == 401 and await publish(query=f"key={new_key}") == 200
    assert (await client.post(f"{API}/cameras/{pull['id']}/push-key", headers=admin)).status_code == 409
    # a disabled camera cannot publish
    await client.patch(one, json={"enabled": False}, headers=admin)
    assert await publish(query=f"key={new_key}") == 401


async def test_ptz_permissions_lookup_and_movement(client, allow_loopback, fake_gateway, monkeypatch):
    from app.devices import routes

    async def web_port_open(host, ports):
        return [80]

    monkeypatch.setattr(routes, "scan_ports", web_port_open)
    calls = fake_onvif(monkeypatch)
    admin = await login(client)
    site_id = await _site(client, admin)
    url = f"rtsp://{DEVICE_USER}:{DEVICE_PASSWORD.replace('/', '%2F').replace('@', '%40')}@10.0.0.61:{allow_loopback.port}/live"

    async def camera(name):
        r = await client.post(f"{API}/cameras", json={"name": name, "site_id": site_id, "rtsp_url": url}, headers=admin)
        assert r.status_code == 201, r.text
        return f"{API}/cameras/{r.json()['id']}/ptz"

    one = await camera("Dome")
    # a viewer may not move cameras; an operator only those of a site they were granted
    for role in ("viewer", "operator"):
        _, email, password = await _user(client, admin, role)
        headers = await login(client, email, password)
        assert (await client.get(one, headers=headers)).status_code == 403, role
        assert (await client.post(one, json={"pan": 0.5}, headers=headers)).status_code == 403, role
    assert calls == []   # nobody without permission made the server contact the device
    assert (await client.get(f"{API}/cameras/nope/ptz", headers=admin)).status_code == 404

    # the device is asked once; afterwards the answer comes from the camera record
    assert (await client.get(one, headers=admin)).json() == {"supported": True}
    assert len(calls) == 2 and (await client.get(one, headers=admin)).json() == {"supported": True} and len(calls) == 2

    r = await client.post(one, json={"pan": 0.5, "tilt": -0.5}, headers=admin)
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert calls[-1][0] == "/onvif/ptz" and '<tt:PanTilt x="0.50" y="-0.50"/>' in calls[-1][1] and ">p2<" in calls[-1][1]
    assert (await client.post(one, json={"pan": 0.5}, headers=admin)).status_code == 200   # the held button repeats
    assert (await client.post(one, json={}, headers=admin)).status_code == 200 and "<tptz:Stop " in calls[-1][1]
    assert (await client.post(one, json={"pan": 2}, headers=admin)).status_code == 422
    async with SessionLocal() as db:
        moves = (await db.execute(select(AuditLog).where(AuditLog.action == "camera.ptz"))).scalars().all()
    mine = [m for m in moves if one.endswith(f"{m.target_id}/ptz")]
    assert len(mine) == 1 and mine[0].detail["pan"] == 0.5   # one entry for the held button, none for the stop

    # a disabled camera is not moved
    cam_url = one.removesuffix("/ptz")
    await client.patch(cam_url, json={"enabled": False}, headers=admin)
    assert (await client.post(one, json={"pan": 0.5}, headers=admin)).status_code == 409
    await client.patch(cam_url, json={"enabled": True}, headers=admin)

    # a fixed camera: no arrows, and a movement is refused without contacting it again
    calls = fake_onvif(monkeypatch, ptz=False)
    fixed = await camera("Fixed")
    assert (await client.get(fixed, headers=admin)).json() == {"supported": False} and len(calls) == 1
    r = await client.post(fixed, json={"zoom": 1}, headers=admin)
    assert r.status_code == 409 and r.json()["detail"]["reason_code"] == "PTZ_UNSUPPORTED" and len(calls) == 1


async def test_accuvision_recorder_onboarding_ptz_and_snapshot(client, allow_loopback, fake_gateway, monkeypatch):
    """An Accuvision recorder: its web API gives the model and channel names, RTSP gives the video, PTZ and
    snapshots go through its own API instead of ONVIF. The Hikvision-style recorder beside it is untouched."""
    from test_adapters import _JPEG, _accuvision_device, _accuvision_rtsp, _mock_accuvision

    from app.core.config import get_settings

    _accuvision_rtsp(allow_loopback)
    handler, calls = _accuvision_device(allow_loopback.port)
    _mock_accuvision(monkeypatch, handler)
    monkeypatch.setattr(get_settings(), "probe_ports", f"80,{allow_loopback.port}")   # the web port may be probed too
    admin = await login(client)
    site_id = await _site(client, admin)
    body = {"host": "10.0.0.70", "port": 80, "rtsp_port": allow_loopback.port, "username": DEVICE_USER,
            "password": DEVICE_PASSWORD, "site_id": site_id, "method": "accuvision"}

    # 1. test: only the chosen adapter runs; model, firmware and channel names come from the recorder's API
    r = await client.post(f"{API}/recorders/test", json=body, headers=admin)
    report = r.json()
    assert report["ok"], report
    assert report["selected"] == {"adapter": "accuvision", "protocol": "http_api"} and [a["adapter"] for a in report["attempts"]] == ["accuvision"]
    assert report["device"]["Model"] == "AHB-8408HGB-AI" and report["device"]["Manufacturer"] == "Accuvision"
    assert [(c["channel_no"], c["name"]) for c in report["channels"]] == [(1, "Gate"), (2, "Yard")]
    assert any("H265" in w for w in report["warnings"]) and DEVICE_PASSWORD not in r.text and "rtsp://" not in r.text

    # 2. save: vendor and model on the recorder, one camera per channel, no recorded-playback claim
    r = await client.post(f"{API}/recorders", json={**body, "name": _name("accu"), "max_concurrent_streams": 4}, headers=admin)
    assert r.status_code == 201, r.text
    recorder = r.json()
    assert recorder["vendor"] == "Accuvision" and recorder["model"] == "AHB-8408HGB-AI" and recorder["adapter"] == "accuvision"
    cams = {c["channel_no"]: c for c in recorder["cameras"]}
    assert cams[1]["adapter"] == "accuvision" and cams[1]["playback"] is False and cams[2]["needs_transcode"]
    assert DEVICE_PASSWORD not in r.text and "rtsp://" not in r.text

    # 3. watching goes through the gateway with the recorder's RTSP path and the credential injected server-side only
    r = await client.post(f"{API}/media/sessions", json={"camera_id": cams[1]["id"], "quality": "auto"}, headers=admin)
    assert r.status_code == 200, r.text
    path = r.json()["whep_url"].split("/")[-2]
    assert fake_gateway["paths"][path]["source"] == f"rtsp://{DEVICE_USER}:s3cret%2FP%40ss@127.0.0.1:{allow_loopback.port}/live/0/sub"
    assert DEVICE_PASSWORD not in r.text

    # 4. PTZ: no device look-up is needed, and the movement is the recorder's own command, not ONVIF
    before = len(calls)
    ptz = f"{API}/cameras/{cams[2]['id']}/ptz"
    assert (await client.get(ptz, headers=admin)).json() == {"supported": True} and len(calls) == before
    assert (await client.post(ptz, json={"pan": 1}, headers=admin)).status_code == 200
    assert calls[-1] == ("PUT", "/PTZ/2/TurnRight", "Param1=1&Param2=10")
    assert (await client.post(ptz, json={}, headers=admin)).status_code == 200 and calls[-1][2].startswith("Param1=0")

    # 5. snapshots from the recorder's API: JPEG for the viewer with access, 409 for devices without such an API
    r = await client.get(f"{API}/cameras/{cams[1]['id']}/snapshot", headers=admin)
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg" and r.content == _JPEG
    r = await client.get(f"{API}/cameras/{cams[2]['id']}/snapshot", headers=admin)
    assert r.status_code == 502 and r.json()["detail"]["reason_code"] == "PROTOCOL_UNSUPPORTED"
    _, email, password = await _user(client, admin)
    assert (await client.get(f"{API}/cameras/{cams[1]['id']}/snapshot", headers=await login(client, email, password))).status_code == 403
    other = (await _recorder(client, admin, allow_loopback, site_id)).json()["cameras"][0]   # an RTSP-pattern recorder
    r = await client.get(f"{API}/cameras/{other['id']}/snapshot", headers=admin)
    assert r.status_code == 409 and r.json()["detail"]["reason_code"] == "SNAPSHOT_UNSUPPORTED"
    assert (await client.get(f"{API}/cameras/nope/snapshot", headers=admin)).status_code == 404
    assert DEVICE_PASSWORD not in "".join(b for _, _, b in calls)

    # 6. the health monitor watches the RTSP port the stream comes from
    async with SessionLocal() as db:
        from app.devices.models import Camera
        cam = await db.get(Camera, cams[1]["id"])
        assert health_monitor.stream_port(cam) == allow_loopback.port


async def test_live_wall_streams_are_kept_connected(client, allow_loopback, fake_gateway, monkeypatch):
    async def list_config_names(prefix):
        return {n for n in fake_gateway["paths"] if n.startswith(prefix)}

    monkeypatch.setattr(mediamtx_client, "list_config_names", list_config_names)
    admin = await login(client)
    site_id = await _site(client, admin)
    wide = (await _recorder(client, admin, allow_loopback, site_id, max_concurrent_streams=3)).json()["cameras"]
    tight = (await _recorder(client, admin, allow_loopback, site_id, max_concurrent_streams=2)).json()["cameras"]
    sub = lambda cam: f"cam_{cam['id'].replace('-', '')}_sub"      # noqa: E731
    main = lambda cam: f"cam_{cam['id'].replace('-', '')}_main"    # noqa: E731

    async with SessionLocal() as db:
        state = await prewarm_live(db)
    # every wall (sub) stream of a recorder with room is connected without anyone watching; the main streams are not
    assert [state[c["id"]] for c in wide] == ["warm", "warm"]
    assert all(fake_gateway["paths"][sub(c)]["sourceOnDemand"] is False for c in wide)
    assert main(wide[0]) not in fake_gateway["paths"]
    # a recorder keeps one connection free for a camera opened full screen (2 allowed -> 1 kept warm)
    assert sorted(state[c["id"]] for c in tight) == ["over_budget", "warm"]
    assert DEVICE_PASSWORD not in str(state)

    # a viewer joining a warm stream does not restart it; the main stream a viewer opens stays on demand
    fake_gateway["paths"][sub(wide[0])]["marker"] = 1
    for quality in ("auto", "high"):
        r = await client.post(f"{API}/media/sessions", json={"camera_id": wide[0]["id"], "quality": quality}, headers=admin)
        assert r.status_code == 200, r.text
    assert fake_gateway["paths"][sub(wide[0])].get("marker") == 1
    assert fake_gateway["paths"][main(wide[0])]["sourceOnDemand"] is True
    async with SessionLocal() as db:
        await prewarm_live(db)
    assert fake_gateway["paths"][sub(wide[0])].get("marker") == 1 and main(wide[0]) in fake_gateway["paths"]

    # a changed address is repeated into the gateway, and a disabled camera is released
    fake_gateway["paths"][sub(wide[1])]["source"] = "rtsp://old"
    async with SessionLocal() as db:
        await db.execute(update(Camera).where(Camera.id == wide[0]["id"]).values(enabled=False))
        await db.commit()
        await prewarm_live(db)
    assert fake_gateway["paths"][sub(wide[1])]["source"].startswith("rtsp://viewer:")
    assert sub(wide[0]) not in fake_gateway["paths"]

    # the gateway being down is reported, not hidden
    async def down(prefix):
        raise mediamtx_client.MediaGatewayError("unreachable")

    monkeypatch.setattr(mediamtx_client, "list_config_names", down)
    async with SessionLocal() as db:
        try:
            await prewarm_live(db)
            raise AssertionError("expected MediaGatewayError")
        except mediamtx_client.MediaGatewayError:
            pass


async def test_a_wall_of_cameras_gets_its_streams_in_one_request(client, allow_loopback, fake_gateway, monkeypatch):
    reads = []

    async def list_configs():
        reads.append(1)
        return dict(fake_gateway["paths"])

    monkeypatch.setattr(mediamtx_client, "list_configs", list_configs)
    admin = await login(client)
    site_id = await _site(client, admin)
    cams = (await _recorder(client, admin, allow_loopback, site_id, max_concurrent_streams=1)).json()["cameras"]
    other = (await _recorder(client, admin, allow_loopback, site_id)).json()["cameras"][0]
    async with SessionLocal() as db:
        rows = (await db.execute(select(func.count()).select_from(AuditLog).where(AuditLog.action == "stream.session.created"))).scalar()

    ids = [cams[0]["id"], "nope", cams[1]["id"], other["id"], cams[0]["id"]]
    r = await client.post(f"{API}/media/sessions/batch", json={"camera_ids": ids, "quality": "auto"}, headers=admin)
    assert r.status_code == 200, r.text
    s = r.json()["sessions"]
    assert set(s) == set(ids) and len(reads) == 1 and DEVICE_PASSWORD not in r.text
    # each camera gets the answer the single request gives, on its own path and with its own token
    for cam in (cams[0], other):
        path = f"cam_{cam['id'].replace('-', '')}_sub"
        assert f"/{path}/whep?token={s[cam['id']]['token']}" in s[cam["id"]]["whep_url"] and s[cam["id"]]["quality"] == "sub"
        assert fake_gateway["paths"][path]["source"].startswith("rtsp://viewer:")
    assert s[cams[0]["id"]]["token"] != s[other["id"]]["token"]
    # one camera's problem is its own answer, not the whole wall's; the recorder's limit counts inside one request too
    assert s["nope"]["error"] == {"status": 404, "reason_code": "NOT_FOUND", "message": "Camera not found"}
    assert s[cams[1]["id"]]["error"]["status"] == 409 and s[cams[1]["id"]]["error"]["reason_code"] == "RECORDER_BUDGET_EXCEEDED"
    # one audit row per stream that was opened, and the chain is still whole
    async with SessionLocal() as db:
        after = (await db.execute(select(func.count()).select_from(AuditLog).where(AuditLog.action == "stream.session.created"))).scalar()
    assert after == rows + 2 and (await verify_chain())["ok"]

    # limits and roles: an empty or oversized list is refused, an auditor may not watch, the gateway being down is said
    assert (await client.post(f"{API}/media/sessions/batch", json={"camera_ids": []}, headers=admin)).status_code == 422
    assert (await client.post(f"{API}/media/sessions/batch", json={"camera_ids": ["x"] * 65}, headers=admin)).status_code == 422
    assert (await client.post(f"{API}/media/sessions/batch", json={"camera_ids": ids})).status_code == 401

    async def down():
        raise mediamtx_client.MediaGatewayError("unreachable")

    monkeypatch.setattr(mediamtx_client, "list_configs", down)
    r = await client.post(f"{API}/media/sessions/batch", json={"camera_ids": ids}, headers=admin)
    assert r.status_code == 503 and r.json()["detail"]["reason_code"] == "MEDIA_GATEWAY_UNAVAILABLE"


async def test_converted_picture_is_kept_running_only_when_allowed(fake_gateway, monkeypatch):
    from app.core.config import get_settings
    s = get_settings()
    h265 = ResolvedSource(url="rtsp://u:p@10.0.0.9/live", needs_transcode=True)
    audio_only = ResolvedSource(url="rtsp://u:p@10.0.0.9/live", audio_transcode=True)

    await paths.ensure_path("cam_a", h265, warm=True)
    assert "runOnDemand" in fake_gateway["paths"]["cam_a"] and "runOnInit" not in fake_gateway["paths"]["cam_a"]
    await paths.ensure_path("cam_b", audio_only, warm=True)   # sound only: the picture is copied, which is cheap
    cfg = fake_gateway["paths"]["cam_b"]
    assert cfg["runOnInit"].startswith("ffmpeg ") and "-c:v copy" in cfg["runOnInit"] and cfg["runOnInitRestart"] is True

    monkeypatch.setattr(s, "live_prewarm_transcode", True)
    await paths.ensure_path("cam_a", h265, warm=True)
    assert "runOnInit" in fake_gateway["paths"]["cam_a"]
    # a viewer asking for the same stream does not turn it back into an on-demand one
    before = dict(fake_gateway["paths"]["cam_a"])
    await paths.ensure_path("cam_a", h265)
    assert fake_gateway["paths"]["cam_a"] == before

    monkeypatch.setattr(s, "live_prewarm", False)    # switched off: streams start when watched, as before
    await paths.ensure_path("cam_c", ResolvedSource(url="rtsp://u:p@10.0.0.9/live"), warm=True)
    assert fake_gateway["paths"]["cam_c"]["sourceOnDemand"] is True
    async with SessionLocal() as db:
        assert await prewarm_live(db) == {}
