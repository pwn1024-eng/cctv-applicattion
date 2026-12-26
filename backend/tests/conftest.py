import asyncio
import hashlib
import os
import re
import tempfile
from ipaddress import ip_address
from urllib.parse import urlsplit

# Environment must be set before the app is imported.
_tmp = tempfile.mkdtemp(prefix="cctv-test-").replace("\\", "/")
os.environ.update({
    "ENV": "dev",
    "DATABASE_URL": f"sqlite+aiosqlite:///{_tmp}/test.db",
    "DEV_SECRETS_PATH": f"{_tmp}/secrets.json",
    "RUN_WORKER_IN_API": "false",
    "CUSTOM_PROFILES_PATH": f"{_tmp}/custom-profiles.yaml",
    "BOOTSTRAP_ADMIN_EMAIL": "admin@example.com",
    "BOOTSTRAP_ADMIN_PASSWORD": "Admin-Password-123",
    "SINGLE_USER_MODE": "false",   # a local backend/.env may enable it
    "ALLOWED_CIDRS": "",
    "BLOCKED_HOSTNAMES": "",   # compose service names; resolving them is slow outside Docker
    "MASTER_KEY": "",
    "JWT_SECRET": "",
})

import pytest  # noqa: E402
import pytest_asyncio  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402

ADMIN_EMAIL = "admin@example.com"
ADMIN_PASSWORD = "Admin-Password-123"
DEVICE_USER = "viewer"
DEVICE_PASSWORD = "s3cret/P@ss"

_SDP = ("v=0\r\no=- 0 0 IN IP4 127.0.0.1\r\ns=fake\r\nm=video 0 RTP/AVP 96\r\na=rtpmap:96 {codec}/90000\r\n"
        "a=framerate:25\r\nm=audio 0 RTP/AVP 8\r\n")


def _md5(s: str) -> str:
    return hashlib.md5(s.encode()).hexdigest()


class FakeRtspServer:
    """Digest-authenticated RTSP server that answers DESCRIBE like a 2-channel recorder."""
    NONCE = "f4k3n0nc3"

    def __init__(self):
        self.paths = {
            "/Streaming/Channels/101": "H264", "/Streaming/Channels/102": "H264",
            "/Streaming/Channels/201": "H265", "/Streaming/Channels/202": "H264",
            "/live": "H264",
        }
        self.requests = 0
        self.port = 0
        self._server = None

    async def start(self):
        self._server = await asyncio.start_server(self._handle, "127.0.0.1", 0)
        self.port = self._server.sockets[0].getsockname()[1]

    async def stop(self):
        if self._server:
            self._server.close()
            await self._server.wait_closed()
            self._server = None

    def _authorized(self, method: str, uri: str, header: str | None) -> bool:
        if not header or not header.startswith("Digest "):
            return False
        p = dict(re.findall(r'(\w+)="([^"]*)"', header))
        expected = _md5(f"{_md5(f'{DEVICE_USER}:fake:{DEVICE_PASSWORD}')}:{self.NONCE}:{_md5(f'{method}:{uri}')}")
        return p.get("username") == DEVICE_USER and p.get("response") == expected

    async def _handle(self, reader, writer):
        try:
            head = (await reader.readuntil(b"\r\n\r\n")).decode()
            self.requests += 1
            lines = head.split("\r\n")
            method, uri, _ = lines[0].split(" ")
            headers = {k.strip().lower(): v.strip() for k, v in (l.split(":", 1) for l in lines[1:] if ":" in l)}
            cseq = headers.get("cseq", "1")
            if not self._authorized(method, uri, headers.get("authorization")):
                out = (f"RTSP/1.0 401 Unauthorized\r\nCSeq: {cseq}\r\n"
                       f'WWW-Authenticate: Digest realm="fake", nonce="{self.NONCE}"\r\n\r\n')
            else:
                u = urlsplit(uri)
                codec = self.paths.get(u.path)
                if codec:
                    body = _SDP.format(codec=codec)
                    out = (f"RTSP/1.0 200 OK\r\nCSeq: {cseq}\r\nContent-Type: application/sdp\r\n"
                           f"Content-Length: {len(body)}\r\n\r\n{body}")
                else:
                    out = f"RTSP/1.0 404 Not Found\r\nCSeq: {cseq}\r\n\r\n"
            writer.write(out.encode())
            await writer.drain()
        except Exception:
            pass
        finally:
            writer.close()


@pytest_asyncio.fixture
async def rtsp_server():
    server = FakeRtspServer()
    await server.start()
    yield server
    await server.stop()


@pytest_asyncio.fixture
async def client():
    from app.auth.routes import login_limiter
    from app.connections.registry import registry
    from app.core.db import init_db
    from app.devices.routes import auth_fail_limiter, test_limiter
    from app.main import app, bootstrap_admin

    await init_db()
    await bootstrap_admin()
    registry.autoload()
    for limiter in (login_limiter, auth_fail_limiter, test_limiter):
        limiter.reset()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


@pytest.fixture
def allow_loopback(monkeypatch, rtsp_server):
    """Lets tests reach the fake device on 127.0.0.1 (normally always blocked) and limits probing to its port."""
    from app.core.config import get_settings
    from app.security import ssrf

    async def fake_validate(host, allowed_cidrs):
        return ip_address("127.0.0.1")

    monkeypatch.setattr(ssrf, "validate_target", fake_validate)
    monkeypatch.setattr(get_settings(), "probe_ports", str(rtsp_server.port))
    return rtsp_server


@pytest.fixture
def fake_gateway(monkeypatch):
    """Replaces the MediaMTX control API. Records configured paths."""
    from app.media import mediamtx_client

    state = {"paths": {}, "active": set()}

    async def get_path_config(name):
        return state["paths"].get(name)

    async def upsert_path(name, body):
        state["paths"][name] = body

    async def delete_path(name):
        state["paths"].pop(name, None)

    async def list_active_paths(ready_only=False):
        return set(state["active"])

    for fn in (get_path_config, upsert_path, delete_path, list_active_paths):
        monkeypatch.setattr(mediamtx_client, fn.__name__, fn)
    return state


_SOAP = '<s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope" xmlns:tt="http://www.onvif.org/ver10/schema"><s:Body>%s</s:Body></s:Envelope>'


def fake_onvif(monkeypatch, ptz=True) -> list[tuple[str, str]]:
    """Replaces the ONVIF adapter's HTTP client with a fake device: one video source with two profiles, the
    second of which drives the PTZ motor. Returns the (path, request body) of every call the device received."""
    import httpx

    from app.adapters.onvif.adapter import OnvifAdapter

    calls: list[tuple[str, str]] = []

    def handler(request):
        body = request.content.decode()
        calls.append((request.url.path, body))
        if "GetCapabilities" in body:
            answer = ("<GetCapabilitiesResponse><tt:Media><tt:XAddr>http://10.9.9.9/onvif/media</tt:XAddr></tt:Media>"
                      + ("<tt:PTZ><tt:XAddr>http://10.9.9.9/onvif/ptz</tt:XAddr></tt:PTZ>" if ptz else "")
                      + "</GetCapabilitiesResponse>")
        elif "GetProfiles" in body:
            source = "<tt:VideoSourceConfiguration><tt:SourceToken>src1</tt:SourceToken></tt:VideoSourceConfiguration>"
            answer = (f'<GetProfilesResponse><Profiles token="p1">{source}</Profiles><Profiles token="p2">{source}'
                      '<tt:PTZConfiguration token="z"/></Profiles></GetProfilesResponse>')
        else:
            answer = "<Done/>"
        return httpx.Response(200, text=_SOAP % answer)

    monkeypatch.setattr(OnvifAdapter, "_client", lambda self, *a: httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    return calls


async def login(client, email=ADMIN_EMAIL, password=ADMIN_PASSWORD) -> dict:
    r = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}
