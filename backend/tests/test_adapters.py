import socket
import struct
import subprocess
import sys
import threading
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from ipaddress import ip_address

import httpx
import pytest

from conftest import DEVICE_PASSWORD, DEVICE_USER, fake_onvif

from app.adapters.base import Capability, Channel, DeviceAdapter, ProbeResult, ResolvedSource, Secret, StreamInfo, Target
from app.adapters.cloud import hik_partner
from app.adapters.onvif.adapter import OnvifAdapter, group_channels, parse_profiles, uri_to_template
from app.adapters.rtsp_generic.adapter import RtspGenericAdapter
from app.adapters.rtsp_generic.client import parse_sdp
from app.adapters.stream_url.adapter import StreamUrlAdapter
from app.adapters.vendors.accuvision import adapter as accuvision
from app.adapters.vendors.accuvision import p6s
from app.adapters.vendors.accuvision.adapter import AccuvisionAdapter
from app.adapters.vendors.http_api import VendorApiAdapter
from app.adapters.vendor_http.adapter import VendorProfileAdapter
from app.connections.detection import run_detection
from app.connections.registry import AdapterRegistry, registry
from app.media.paths import path_config

GOOD = Secret(DEVICE_USER, DEVICE_PASSWORD)


def _target(server, **extra):
    return Target("127.0.0.1", server.port, extra={"open_ports": [server.port], **extra})


def test_parse_sdp():
    sdp = ("v=0\r\nm=video 0 RTP/AVP 96\r\na=rtpmap:96 H265/90000\r\na=x-dimensions:2560,1440\r\na=framerate:20\r\n"
           "m=audio 0 RTP/AVP 97\r\na=rtpmap:97 MPEG4-GENERIC/16000\r\n")
    assert parse_sdp(sdp) == {"codec": "h265", "audio_codec": "aac", "width": 2560, "height": 1440, "fps": 20.0}
    assert parse_sdp("m=video 0 RTP/AVP 26\r\nm=audio 0 RTP/AVP 0\r\n")["codec"] == "mjpeg"


async def test_rtsp_generic_digest_auth_ok(rtsp_server):
    result = await RtspGenericAdapter().probe(_target(rtsp_server, rtsp_path="/live"), GOOD)
    assert result.ok and result.reason_code == "OK"
    stream = result.capability.streams[0]
    assert stream.codec == "h264" and stream.audio_codec == "pcma" and stream.fps == 25.0
    assert stream.uri == "rtsp://{host}:%d/live" % rtsp_server.port
    assert DEVICE_PASSWORD not in stream.uri and DEVICE_USER not in stream.uri


async def test_rtsp_wrong_password_is_auth_failed_with_single_attempt(rtsp_server):
    result = await RtspGenericAdapter().probe(_target(rtsp_server, rtsp_path="/live"), Secret(DEVICE_USER, "wrong"))
    assert not result.ok and result.reason_code == "AUTH_FAILED"
    assert "wrong" not in result.message
    assert rtsp_server.requests == 2   # one anonymous + one authenticated, never more


async def test_rtsp_missing_credentials_and_bad_path(rtsp_server):
    assert (await RtspGenericAdapter().probe(_target(rtsp_server, rtsp_path="/live"), Secret())).reason_code == "AUTH_FAILED"
    result = await RtspGenericAdapter().probe(_target(rtsp_server, rtsp_path="/nope"), GOOD)
    assert result.reason_code == "PROTOCOL_UNSUPPORTED"


async def test_rtsp_closed_port_is_network_unreachable(rtsp_server):
    port = rtsp_server.port
    await rtsp_server.stop()
    result = await RtspGenericAdapter().probe(Target("127.0.0.1", port, extra={"rtsp_path": "/live"}), GOOD)
    assert result.reason_code in ("NETWORK_UNREACHABLE", "TIMEOUT")


async def test_profile_adapter_discovers_recorder_channels(rtsp_server):
    adapter = VendorProfileAdapter()
    target = _target(rtsp_server)
    result = await adapter.probe(target, GOOD)
    assert result.ok and result.evidence["target_extra"] == {"profile_id": "generic_dvr_pattern_a"}
    target.extra.update(result.evidence["target_extra"])
    channels = await adapter.list_channels(target, GOOD)
    assert [c.channel_no for c in channels] == [1, 2]
    assert [s.label for s in channels[0].streams] == ["main", "sub"]
    assert channels[1].streams[0].codec == "h265" and channels[1].streams[1].codec == "h264"


async def test_profile_adapter_stops_on_auth_failure(rtsp_server):
    result = await VendorProfileAdapter().probe(_target(rtsp_server), Secret(DEVICE_USER, "wrong"))
    assert result.reason_code == "AUTH_FAILED"
    assert rtsp_server.requests == 2   # did not walk through the other URL patterns


def test_onvif_profile_parsing_groups_by_video_source():
    xml = """<s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope" xmlns:trt="http://www.onvif.org/ver10/media/wsdl"
      xmlns:tt="http://www.onvif.org/ver10/schema"><s:Body><trt:GetProfilesResponse>
      <trt:Profiles token="p1"><tt:Name>Main1</tt:Name>
        <tt:VideoSourceConfiguration token="v1"><tt:Name>vs</tt:Name><tt:SourceToken>src1</tt:SourceToken></tt:VideoSourceConfiguration>
        <tt:VideoEncoderConfiguration token="e1"><tt:Name>enc</tt:Name><tt:Encoding>H264</tt:Encoding>
          <tt:Resolution><tt:Width>1920</tt:Width><tt:Height>1080</tt:Height></tt:Resolution>
          <tt:RateControl><tt:FrameRateLimit>25</tt:FrameRateLimit></tt:RateControl></tt:VideoEncoderConfiguration></trt:Profiles>
      <trt:Profiles token="p2"><tt:Name>Sub1</tt:Name>
        <tt:VideoSourceConfiguration token="v1"><tt:SourceToken>src1</tt:SourceToken></tt:VideoSourceConfiguration>
        <tt:VideoEncoderConfiguration token="e2"><tt:Encoding>H264</tt:Encoding>
          <tt:Resolution><tt:Width>640</tt:Width><tt:Height>360</tt:Height></tt:Resolution></tt:VideoEncoderConfiguration></trt:Profiles>
      <trt:Profiles token="p3"><tt:Name>Main2</tt:Name>
        <tt:VideoSourceConfiguration token="v2"><tt:SourceToken>src2</tt:SourceToken></tt:VideoSourceConfiguration>
        <tt:VideoEncoderConfiguration token="e3"><tt:Encoding>JPEG</tt:Encoding>
          <tt:Resolution><tt:Width>1280</tt:Width><tt:Height>720</tt:Height></tt:Resolution></tt:VideoEncoderConfiguration></trt:Profiles>
      </trt:GetProfilesResponse></s:Body></s:Envelope>"""
    profiles = parse_profiles(ET.fromstring(xml))
    assert [(p["token"], p["name"], p["source"], p["codec"], p["width"], p["fps"]) for p in profiles] == [
        ("p1", "Main1", "src1", "h264", 1920, 25), ("p2", "Sub1", "src1", "h264", 640, None),
        ("p3", "Main2", "src2", "mjpeg", 1280, None)]
    groups = group_channels(profiles)
    assert [[p["token"] for p in g] for g in groups] == [["p1", "p2"], ["p3"]]


def test_onvif_stream_uri_never_keeps_device_supplied_host():
    tpl, port, path = uri_to_template("rtsp://10.9.9.9:8554/Streaming/Channels/101?transportmode=unicast")
    assert tpl == "rtsp://{host}:8554/Streaming/Channels/101?transportmode=unicast" and port == 8554
    assert uri_to_template("http://evil/x") is None


def test_registry_autoloads_builtin_adapters_in_priority_order():
    reg = AdapterRegistry()
    reg.autoload()
    assert [a.id for a in reg.ordered()] == ["onvif", "vendor_api", "accuvision", "rtsp_generic", "vendor_http_profiles",
                                             "stream_url", "push", "hik_partner"]
    methods = {m["id"]: m for m in reg.methods()}
    assert [(f["key"], f["label"]) for f in methods["hik_partner"]["fields"]][:2] == [
        ("host", "Device serial number"), ("port", "Channel number")]   # the serial number goes in the host field
    keys = {m: [f["key"] for f in methods[m]["fields"]] for m in methods}
    assert list(methods)[0] == "auto" and methods["onvif"]["available"] and keys["stream_url"] == ["url", "username", "password"]
    assert keys["vendor_api"] == ["vendor_hint", "host", "port", "rtsp_port", "username", "password"]   # its own API fields
    assert [o["label"] for o in methods["vendor_api"]["fields"][0]["options"]][1:] == ["Hikvision ISAPI", "Dahua HTTP API", "Axis VAPIX"]
    assert methods["onvif"]["fields"][1]["label"].startswith("ONVIF port") and methods["vendor_http_profiles"]["fields"][0]["type"] == "brand"
    assert "rtsp_generic" not in methods and methods["cloud"]["available"] is False
    assert methods["push"] == {**methods["push"], "available": True, "fields": [], "test": False}
    assert keys["accuvision"] == ["host", "port", "rtsp_port", "username", "password"] and methods["accuvision"]["available"]


def test_hik_partner_playback_uses_zero_based_channel(monkeypatch):
    monkeypatch.setattr(hik_partner, "configured", lambda: True)
    start = datetime(2024, 5, 1, 10, 15, tzinfo=timezone.utc)
    end = datetime(2024, 5, 1, 11, 15, tzinfo=timezone.utc)

    assert hik_partner.playback_template("hpnet://{host}/1/0", start, end) == (
        "hpnet://{host}/0/0/20240501T101500/20240501T111500")
    assert hik_partner.playback_template("hpnet://{host}/2/0", start, end) == (
        "hpnet://{host}/1/0/20240501T101500/20240501T111500")


# ---- Accuvision (ZView platform): what its own web client sends, answered by a fake recorder ----

_ACCU_DEVICE_INFO = ("<?xml version='1.0'?><DeviceInfo xmlns='http://www.zwcloud.wang/ver10/XMLSchema'><DeviceName>NVR</DeviceName>"
                     "<Model>AHB-8408HGB-AI</Model><FirmwareVersion>V3.1.2</FirmwareVersion><VideoInputChannels>2</VideoInputChannels>"
                     "<AlarmInputChannels>4</AlarmInputChannels><AlarmOutputChannels>1</AlarmOutputChannels>"
                     "<TwoWayAudio>true</TwoWayAudio></DeviceInfo>")
_ACCU_PORTS = "<Port Version='1.0'><HTTP>80</HTTP><Command>6060</Command><Media>6066</Media><RTSP>{rtsp}</RTSP></Port>"
_ACCU_OSD = "<OSD><DisplayName><Enabled>true</Enabled><Name>{name}</Name></DisplayName></OSD>"
_JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 16 + b"\xff\xd9"


def _accuvision_device(rtsp_port: int, names=("Gate", "Yard")):
    """A fake recorder web API: Basic auth with the test credentials, the client's XML answers, PTZ and snapshots."""
    calls: list[tuple[str, str, str]] = []   # (method, path, body)

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append((req.method, req.url.path, req.content.decode()))
        if req.headers.get("authorization") != "Basic " + __import__("base64").b64encode(f"{DEVICE_USER}:{DEVICE_PASSWORD}".encode()).decode():
            return httpx.Response(401, headers={"www-authenticate": 'Basic realm="IP-Camera"'}, text="<HTML>401</HTML>")
        path = req.url.path
        if path == "/System/DeviceInfo":
            return httpx.Response(200, text=_ACCU_DEVICE_INFO)
        if path == "/Network/Port":
            return httpx.Response(200, text=_ACCU_PORTS.format(rtsp=rtsp_port))
        if path.startswith("/Pictures/") and path.endswith("/OSD"):
            ch = int(path.split("/")[2])
            return httpx.Response(200, text=_ACCU_OSD.format(name=names[ch - 1]))
        if path.startswith("/PTZ/") and req.method == "PUT":
            return httpx.Response(200, text="<ResponseStatus><statusCode>0</statusCode></ResponseStatus>")
        if path.startswith("/Snapshot/1/"):
            return httpx.Response(200, headers={"content-type": "image/jpeg"}, content=_JPEG)
        if path.startswith("/Snapshot/"):
            return httpx.Response(200, text="<ResponseStatus><statusCode>-3</statusCode></ResponseStatus>")
        return httpx.Response(404, text="<HTML>404</HTML>")

    return handler, calls


def _accuvision_rtsp(rtsp_server):
    """The platform's stream paths on the fake recorder: channel 1 has main + sub, channel 2 only main (upper case)."""
    rtsp_server.paths.update({"/live/0/main": "H264", "/live/0/sub": "H264", "/live/1/MAIN": "H265"})


def _mock_accuvision(monkeypatch, handler):
    """Points the adapter at the fake recorder; the Basic credentials are still sent, as against a real one."""
    monkeypatch.setattr(AccuvisionAdapter, "_client", lambda self, secret: httpx.AsyncClient(
        transport=httpx.MockTransport(handler), auth=httpx.BasicAuth(secret.username, secret.password or "") if secret.username else None))


def test_accuvision_parsers():
    info = accuvision.parse_device_info(_ACCU_DEVICE_INFO)
    assert info["Model"] == "AHB-8408HGB-AI" and info["channels"] == 2 and info["two_way_audio"] and info["FirmwareVersion"] == "V3.1.2"
    assert accuvision.parse_device_info("<ResponseStatus><statusCode>-17</statusCode></ResponseStatus>") is None
    assert accuvision.parse_device_info("<!DOCTYPE html><html>login</html>") is None
    assert accuvision.parse_ports(_ACCU_PORTS.format(rtsp=554)) == {"http": 80, "command": 6060, "media": 6066, "rtsp": 554}
    assert accuvision.parse_osd_name(_ACCU_OSD.format(name="Gate")) == "Gate" and accuvision.parse_osd_name("<x/>") is None
    assert accuvision.parse_config_json('{"DeviceType":"AHB-8408","Channel":{"IP":"8","Analog":"8"}}') == {
        "DeviceType": "AHB-8408", "ip_channels": 8, "analog_channels": 8}
    assert accuvision.parse_config_json("nope") == {}


async def test_accuvision_identifies_recorder_and_streams_over_rtsp(rtsp_server, monkeypatch):
    _accuvision_rtsp(rtsp_server)
    handler, calls = _accuvision_device(rtsp_server.port)
    _mock_accuvision(monkeypatch, handler)
    adapter = AccuvisionAdapter()
    target = Target("127.0.0.1", 80, extra={"open_ports": [80, rtsp_server.port], "method": "accuvision", "rtsp_port": rtsp_server.port})
    assert await adapter.can_handle(target) and not await adapter.can_handle(_target(rtsp_server))   # only when chosen or hinted
    assert await adapter.can_handle(Target("10.1.1.1", None, extra={"vendor_hint": "Accuvision"}))

    result = await adapter.probe(target, GOOD)
    assert result.ok and result.capability.protocol == "http_api" and result.capability.supports_ptz
    assert result.evidence["device"] == {"Manufacturer": "Accuvision", "Model": "AHB-8408HGB-AI", "FirmwareVersion": "V3.1.2", "SerialNumber": None}
    assert result.evidence["target_extra"]["video"] == "rtsp" and result.evidence["target_extra"]["channel_count"] == 2
    assert [s.uri for s in result.capability.streams] == [f"rtsp://{{host}}:{rtsp_server.port}/live/0/main",
                                                          f"rtsp://{{host}}:{rtsp_server.port}/live/0/sub"]
    assert [c[1] for c in calls] == ["/System/DeviceInfo", "/Network/Port"]   # one sign-in, nothing guessed

    target.extra.update(result.evidence["target_extra"])
    channels = await adapter.list_channels(target, GOOD)
    assert [(c.channel_no, c.name, [s.label for s in c.streams]) for c in channels] == [(1, "Gate", ["main", "sub"]), (2, "Yard", ["main"])]
    assert channels[1].streams[0].codec == "h265" and channels[1].streams[0].uri.endswith("/live/1/MAIN")
    assert DEVICE_PASSWORD not in "".join(s.uri for c in channels for s in c.streams)


async def test_accuvision_rejected_credentials_stop_at_once(rtsp_server, monkeypatch):
    _accuvision_rtsp(rtsp_server)
    handler, calls = _accuvision_device(rtsp_server.port)
    _mock_accuvision(monkeypatch, handler)
    target = Target("127.0.0.1", None, extra={"open_ports": [80, 8080, rtsp_server.port], "method": "accuvision"})
    result = await AccuvisionAdapter().probe(target, Secret(DEVICE_USER, "wrong"))
    assert result.reason_code == "AUTH_FAILED" and "wrong" not in result.message
    assert len(calls) == 1 and rtsp_server.requests == 0   # not retried on 8080, no RTSP attempt either


async def test_accuvision_without_rtsp_or_onvif_explains_what_to_enable(rtsp_server, monkeypatch):
    handler, calls = _accuvision_device(554)
    _mock_accuvision(monkeypatch, handler)
    monkeypatch.setattr(OnvifAdapter, "_client", lambda self, *a: httpx.AsyncClient(
        transport=httpx.MockTransport(lambda req: httpx.Response(500, text="<HTML>500 Server Error</HTML>"))))
    target = Target("127.0.0.1", 80, extra={"open_ports": [80], "method": "accuvision"})   # 554 closed, as on the real unit
    result = await AccuvisionAdapter().probe(target, GOOD)
    assert not result.ok and result.reason_code == "PROTOCOL_UNSUPPORTED"
    assert "RTSP port 554 is closed" in result.message and "6060 / 6066" in result.message and "private protocol" in result.message
    assert result.evidence["device"]["Model"] == "AHB-8408HGB-AI"   # the report still names the device
    assert rtsp_server.requests == 0


# ---- Accuvision private protocol (ports 6060 / 6066): a fake recorder speaking it ----

class FakeP6sRecorder:
    """Command and media ports on loopback: sign-in checked with the recorder's cipher, one live channel of canned packets."""
    CHALLENGE, SESSION = 1000, 777
    KEY_FRAME = b"\x00\x00\x00\x01\x67key"
    DELTA_FRAME = b"\x00\x00\x00\x01\x41delta"

    def __init__(self, password: str) -> None:
        self.password = password
        self.started = threading.Event()
        self.commands: list[int] = []
        self.command_srv = socket.create_server(("127.0.0.1", 0))
        self.media_srv = socket.create_server(("127.0.0.1", 0))
        self.command_port, self.media_port = (self.command_srv.getsockname()[1], self.media_srv.getsockname()[1])
        for srv, handler in ((self.command_srv, self._command), (self.media_srv, self._media)):
            threading.Thread(target=self._accept, args=(srv, handler), daemon=True).start()

    def close(self) -> None:
        self.command_srv.close()
        self.media_srv.close()

    @staticmethod
    def _accept(srv, handler) -> None:
        while True:
            try:
                conn, _ = srv.accept()
            except OSError:
                return
            threading.Thread(target=handler, args=(conn,), daemon=True).start()

    @staticmethod
    def _read(conn, n: int) -> bytes:
        buf = b""
        while len(buf) < n:
            chunk = conn.recv(n - len(buf))
            if not chunk:
                raise ConnectionError
            buf += chunk
        return buf

    def _command(self, conn) -> None:
        reply = lambda seq, cid, inner: conn.sendall(p6s.Session._frame(None, seq, cid, inner))  # noqa: E731
        try:
            while True:
                head = self._read(conn, 36)
                body = self._read(conn, struct.unpack_from(">I", head, 16)[0]).decode("gb2312").rstrip("\0")
                seq, cid = struct.unpack_from(">I", head, 8)[0], int(p6s._attr(body, "ID"))
                self.commands.append(cid)
                if cid == 26:
                    reply(seq, 27, f'<LoginGetFlagReply LoginFlag="{self.CHALLENGE}" Ret="-1" />')
                elif cid == 24:
                    expected = p6s.encrypt_challenge(self.password.encode(), f"{self.CHALLENGE + 177:8x}00000000".encode())[:8].hex()
                    ok = p6s._attr(body, "LoginFlag").startswith(expected)
                    reply(seq, 25, f'<UserLoginReply CmdReply="{0 if ok else 1}" TCPPort="6066" CmdPort="6060" />')
                elif cid == 136:
                    reply(seq, 137, f'<RealStreamCreateReply Result="0" MediaSession="{self.SESSION}" />')
                elif cid == 138:
                    reply(seq, 139, '<RealStreamStartReply Result="0" />')
                    self.started.set()
                elif cid in (140, 142):
                    reply(seq, cid + 1, "<Reply Result=\"0\" />")
                elif cid == 28:
                    reply(seq, 29, "<LogoutReply />")
                    return
        except (OSError, ConnectionError):
            pass
        finally:
            conn.close()

    @staticmethod
    def _packet(kind: int, data: bytes, body_first: bytes | None = None) -> bytes:
        part1 = body_first if body_first is not None else bytes(28) + struct.pack(">I", kind) + bytes(16)
        return struct.pack(">IIII", 0x05011150, 0x1001, len(part1), len(data)) + bytes(16) + part1 + data

    def _media(self, conn) -> None:
        try:
            head = self._read(conn, 32)
            body = self._read(conn, struct.unpack_from(">II", head, 8)[0] + struct.unpack_from(">I", head, 12)[0])
            result = 0 if struct.unpack(">I", body[:4])[0] == self.SESSION else 1
            conn.sendall(self._packet(3, b"", body_first=struct.pack(">I", result)))
            self.started.wait(5)
            vendor = bytes(28)
            conn.sendall(self._packet(2, vendor + b"\x00\x00\x00\x01\x41stale")   # joined mid-group: before the key frame
                         + self._packet(128, b"\x00\x00\x01\xb6H264") + self._packet(1, vendor + self.KEY_FRAME)
                         + self._packet(8, vendor + b"audio") + self._packet(2, vendor + self.DELTA_FRAME))
            time.sleep(0.2)
        except (OSError, ConnectionError):
            pass
        finally:
            conn.close()


@pytest.fixture
def p6s_recorder():
    rec = FakeP6sRecorder(DEVICE_PASSWORD)
    yield rec
    rec.close()


def test_p6s_sign_in_then_live_video(p6s_recorder):
    with p6s.sign_in("127.0.0.1", p6s_recorder.command_port, DEVICE_USER, DEVICE_PASSWORD) as session:
        with p6s.LiveStream(session, "127.0.0.1", 0, 1, media_port=p6s_recorder.media_port) as live:
            frames = []
            with pytest.raises(ConnectionError):   # the fake recorder ends the stream after its canned packets
                for unit in live.video():
                    frames.append(unit)
    assert p6s.detect_codec(p6s_recorder.KEY_FRAME) == "H264" and p6s.detect_codec(bytes.fromhex("0000000140010c01ffff0160")) == "H265"
    assert "hevc" in p6s._ffmpeg_args("rtsp://x/y", True, hevc=True) and "h264" in p6s._ffmpeg_args("rtsp://x/y", False)
    assert frames == [p6s_recorder.KEY_FRAME, p6s_recorder.DELTA_FRAME]   # stale delta frame, header and audio packets are not video
    assert {136, 138, 140, 142, 28}.issubset(p6s_recorder.commands)


def test_p6s_backlog_drops_to_the_next_key_frame_instead_of_falling_behind():
    backlog = p6s._Backlog(limit=3)
    for n in range(3):
        backlog.put(n == 0, b"p%d" % n)               # K D D: fills the buffer
    assert backlog.dropped == 0
    backlog.put(False, b"p3")                          # ffmpeg is behind: the waiting pictures are dropped ...
    assert backlog.dropped == 4
    backlog.put(False, b"p4")                          # ... and delta frames are skipped, a decoder cannot start on them
    backlog.put(True, b"K2")                           # until the next key frame, where the stream resumes
    backlog.put(False, b"p6")
    assert [backlog.get() for _ in range(2)] == [b"K2", b"p6"] and backlog.dropped == 5


def test_p6s_backlog_delivers_what_is_queued_then_reports_why_the_reader_ended():
    backlog = p6s._Backlog()
    backlog.put(True, b"K")
    backlog.end(p6s.P6sError("TIMEOUT", "no answer"))
    assert backlog.get() == b"K"
    with pytest.raises(p6s.P6sError):
        backlog.get()
    clean = p6s._Backlog()
    clean.end()
    with pytest.raises(ConnectionError):               # an ordinary end of the stream is reported like a lost connection
        clean.get()


def test_p6s_transcode_is_cheap_and_low_delay_and_copy_stays_a_copy():
    soft = p6s._ffmpeg_args("rtsp://x/y", True, hevc=True, max_width=1280)
    assert soft[soft.index("-preset") + 1] == "ultrafast" and soft[soft.index("-vf") + 1].startswith("scale=min(1280\\,iw):-2,") and "nobuffer" not in " ".join(soft) and "low_delay" not in soft   # both lose or stall pictures of streams with B-frames
    assert int(soft[soft.index("-probesize") + 1]) <= 2_000_000   # ffmpeg's default look at the stream delays the first picture by seconds
    unscaled = p6s._ffmpeg_args("rtsp://x/y", True, hevc=True)   # 0 = keep the recorder's size
    assert "scale" not in unscaled[unscaled.index("-vf") + 1]
    hw = p6s._ffmpeg_args("rtsp://x/y", True, hevc=True, max_width=1280, hwaccel="qsv")
    assert "hevc_qsv" in hw and "h264_qsv" in hw and "libx264" not in hw
    copy = p6s._ffmpeg_args("rtsp://x/y", False, max_width=1280, hwaccel="qsv")
    assert "copy" in copy and not any("scale" in a or "qsv" in a for a in copy)   # a picture that already plays is never re-encoded
    for transcoded in (soft, hw):   # pictures are stamped with their arrival time and never repeated to hold a frame rate
        assert transcoded[transcoded.index("-fps_mode") + 1] == "passthrough"
        assert transcoded[transcoded.index("-vf") + 1].endswith("setpts=(RTCTIME-RTCSTART)/(TB*1000000)")
    assert "-fps_mode" not in copy and "-vf" not in copy


def test_p6s_ffmpeg_that_publishes_nothing_is_ended_and_a_publishing_one_is_left_alone():
    args = p6s._ffmpeg_args("rtsp://x/y", False)
    assert args[args.index("-progress") + 1] == "pipe:1"   # ffmpeg reports each published picture on stdout
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    silent = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, creationflags=flags)
    try:
        out = p6s._Output(silent, stall=0.5)
        silent.wait(timeout=10)   # ended by the watchdog: it never published
        assert out.stalled
    finally:
        silent.kill()
    busy = subprocess.Popen([sys.executable, "-u", "-c", "import time\nfor n in range(600): print(f'frame={n + 1}'); time.sleep(0.1)"],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, creationflags=flags)
    try:
        out = p6s._Output(busy, stall=5)   # well above the time a loaded machine takes to start the child
        deadline = time.monotonic() + 20
        while out.frames < 5 and time.monotonic() < deadline:
            time.sleep(0.1)
        time.sleep(6)   # longer than the stall: a publishing ffmpeg must survive it
        assert busy.poll() is None and not out.stalled and out.frames >= 5   # publishing: left alone
    finally:
        busy.kill()


def test_p6s_worker_command_carries_the_transcode_limits(monkeypatch):
    from app.core.config import get_settings
    monkeypatch.setattr(get_settings(), "transcode_max_width", 960)
    monkeypatch.setattr(get_settings(), "transcode_hwaccel", "QSV")
    cmd = path_config(ResolvedSource("p6s://admin:x@10.1.1.1:6060/0/1"))["runOnDemand"]
    assert '"--max-width" "960"' in cmd and '"--hwaccel" "qsv"' in cmd and cmd.endswith("rtsp://localhost:$RTSP_PORT/$MTX_PATH")
    monkeypatch.setattr(get_settings(), "transcode_hwaccel", "something-else")
    assert "--hwaccel" not in path_config(ResolvedSource("p6s://admin:x@10.1.1.1:6060/0/1"))["runOnDemand"]


def test_p6s_wrong_password_is_rejected_once(p6s_recorder):
    with pytest.raises(p6s.P6sError) as e:
        p6s.sign_in("127.0.0.1", p6s_recorder.command_port, DEVICE_USER, "wrong")
    assert e.value.reason == "AUTH_FAILED" and p6s_recorder.commands.count(24) == 1


def test_p6s_unreachable_recorder_is_reported():
    with pytest.raises(p6s.P6sError) as e:
        p6s.sign_in("127.0.0.1", 1, DEVICE_USER, DEVICE_PASSWORD, timeout=1)
    assert e.value.reason in ("NETWORK_UNREACHABLE", "TIMEOUT")   # Windows takes a moment to refuse a closed port


async def test_accuvision_uses_its_private_protocol_when_rtsp_and_onvif_are_off(p6s_recorder, monkeypatch):
    handler, _ = _accuvision_device(554)
    _mock_accuvision(monkeypatch, handler)
    monkeypatch.setattr(OnvifAdapter, "_client", lambda self, *a: httpx.AsyncClient(
        transport=httpx.MockTransport(lambda req: httpx.Response(500, text="<HTML>500 Server Error</HTML>"))))
    real_sign_in = p6s.sign_in
    monkeypatch.setattr(p6s, "sign_in", lambda host, port, user, pw, timeout=8.0: real_sign_in(host, p6s_recorder.command_port, user, pw, timeout))
    adapter = AccuvisionAdapter()
    target = Target("127.0.0.1", 80, extra={"open_ports": [80], "method": "accuvision"})
    result = await adapter.probe(target, GOOD)
    assert result.ok and "private protocol" in result.message
    assert [(s.label, s.uri, s.codec) for s in result.capability.streams] == [
        ("main", "p6s://{host}:6060/0/1", "h264"), ("sub", "p6s://{host}:6060/0/2", "h264")]
    extra = result.evidence["target_extra"]
    assert extra["video"] == "p6s" and extra["channel_count"] == 2
    bad = await adapter.probe(target, Secret(DEVICE_USER, "wrong"))   # the web API already refuses it: no private-protocol attempt
    assert not bad.ok and bad.reason_code == "AUTH_FAILED"
    channels = await adapter.list_channels(Target("127.0.0.1", 80, extra={**extra, "max_channels": 8}), GOOD)
    assert [(c.channel_no, c.name, [s.uri for s in c.streams]) for c in channels] == [
        (1, "Gate", ["p6s://{host}:6060/0/1", "p6s://{host}:6060/0/2"]), (2, "Yard", ["p6s://{host}:6060/1/1", "p6s://{host}:6060/1/2"])]


def test_p6s_stream_goes_through_the_worker_and_rejects_unsafe_addresses():
    cfg = path_config(ResolvedSource("p6s://admin:p%40ss@10.1.1.1:6060/0/1"))
    assert "source" not in cfg and cfg["runOnDemandRestart"] and "p6s.py" in cfg["runOnDemand"]
    assert "p6s://admin:p%40ss@10.1.1.1:6060/0/1" in cfg["runOnDemand"] and cfg["runOnDemand"].endswith("rtsp://localhost:$RTSP_PORT/$MTX_PATH")
    assert "--transcode" in path_config(ResolvedSource("p6s://admin:x@10.1.1.1:6060/0/1", needs_transcode=True))["runOnDemand"]
    with pytest.raises(ValueError):
        path_config(ResolvedSource('p6s://a" & calc@10.1.1.1:6060/0/1'))


async def test_accuvision_ptz_and_snapshot_over_the_web_api(monkeypatch):
    handler, calls = _accuvision_device(554)
    _mock_accuvision(monkeypatch, handler)
    adapter, target = AccuvisionAdapter(), Target("10.1.1.1", 80)
    service = await adapter.ptz_service(target, GOOD, 3)
    assert service == {"port": 80, "channel": 3} and calls == []   # nothing is asked of the recorder for this
    await adapter.ptz(target, GOOD, service, pan=0.5, tilt=-1)
    assert [(m, p, b) for m, p, b in calls] == [("PUT", "/PTZ/3/TurnRight", "Param1=1&Param2=5"), ("PUT", "/PTZ/3/TurnDown", "Param1=1&Param2=10")]
    await adapter.ptz(target, GOOD, service)
    assert [p for _, p, _ in calls[2:]] == ["/PTZ/3/TurnDown", "/PTZ/3/TurnRight"] and all(b.startswith("Param1=0") for _, _, b in calls[2:])
    await adapter.ptz(target, GOOD, service, zoom=0.05)
    assert calls[-1] == ("PUT", "/PTZ/3/ZoomIn", "Param1=1&Param2=1")
    assert await adapter.snapshot(target, GOOD, 1) == _JPEG
    try:
        await adapter.snapshot(target, GOOD, 2)
        raise AssertionError("a non-JPEG answer must not be returned as a picture")
    except accuvision.AdapterError as e:
        assert e.reason_code == "PROTOCOL_UNSUPPORTED"
    try:
        await adapter.ptz(target, Secret(DEVICE_USER, "wrong"), service, pan=1)
        raise AssertionError("rejected credentials must be reported")
    except accuvision.AdapterError as e:
        assert e.reason_code == "AUTH_FAILED"
    assert DEVICE_PASSWORD not in "".join(b for _, _, b in calls)


async def test_new_vendor_plugin_needs_no_core_changes(rtsp_server, monkeypatch):
    """A vendor adapter is just a DeviceAdapter subclass; detection picks it up through the registry."""
    from app.core.config import get_settings
    from app.security import ssrf

    class MockVendorAdapter(DeviceAdapter):
        id = "mock_vendor"
        priority = 40
        protocols = ("http_api",)

        async def can_handle(self, target):
            return target.extra.get("vendor_hint") == "mock_vendor"

        async def probe(self, target, secret):
            streams = [StreamInfo("main", "rtsp://{host}:554/mock/1", "h264", 1920, 1080, 25)]
            return ProbeResult(True, "OK", "Mock vendor API", Capability("http_api", streams))

        async def list_channels(self, target, secret):
            return [Channel(n, f"Mock {n}", [StreamInfo("main", "rtsp://{host}:554/mock/%d" % n, "h264")], True)
                    for n in (1, 2, 3)]

    async def fake_validate(host, allowed_cidrs):
        return ip_address("127.0.0.1")

    monkeypatch.setattr(ssrf, "validate_target", fake_validate)
    monkeypatch.setattr(get_settings(), "probe_ports", str(rtsp_server.port))
    registry.register(MockVendorAdapter())
    try:
        report = await run_detection("10.0.0.9", None, Secret(), allowed_cidrs=[],
                                     extra={"vendor_hint": "mock_vendor"}, discover_channels=True)
    finally:
        registry.unregister("mock_vendor")
    assert report.ok and report.selected == {"adapter": "mock_vendor", "protocol": "http_api"}
    assert len(report.channels) == 3
    assert all("uri" not in s for ch in report.public()["channels"] for s in ch["streams"])


async def test_chosen_method_runs_only_that_adapter(rtsp_server, monkeypatch):
    from app.core.config import get_settings
    from app.security import ssrf

    async def fake_validate(host, allowed_cidrs):
        return ip_address("127.0.0.1")

    monkeypatch.setattr(ssrf, "validate_target", fake_validate)
    monkeypatch.setattr(get_settings(), "probe_ports", str(rtsp_server.port))
    registry.autoload()
    report = await run_detection("10.0.0.9", rtsp_server.port, GOOD, allowed_cidrs=[],
                                 extra={"method": "vendor_http_profiles"}, discover_channels=True)
    assert report.ok and [a.adapter for a in report.attempts] == ["vendor_http_profiles"] and len(report.channels) == 2


_ISAPI = {
    "/ISAPI/System/deviceInfo": "<DeviceInfo xmlns='http://www.hikvision.com/ver20/XMLSchema'><deviceName>NVR</deviceName>"
                                "<model>DS-7608NI</model><firmwareVersion>V4.1</firmwareVersion></DeviceInfo>",
    "/ISAPI/Streaming/channels": "<StreamingChannelList xmlns='http://www.hikvision.com/ver20/XMLSchema'>" + "".join(
        f"<StreamingChannel><id>{i}</id><channelName>{n}</channelName></StreamingChannel>"
        for i, n in ((101, "Gate"), (102, "Gate"), (201, "Yard"), (202, "Yard"))) + "</StreamingChannelList>",
}


def _mock_http(monkeypatch, cls, handler):
    monkeypatch.setattr(cls, "_client", lambda self, *a: httpx.AsyncClient(transport=httpx.MockTransport(handler)))


async def test_vendor_api_reads_model_and_channel_names(rtsp_server, monkeypatch):
    _mock_http(monkeypatch, VendorApiAdapter, lambda req: httpx.Response(200, text=_ISAPI[req.url.path])
               if req.url.path in _ISAPI else httpx.Response(404))
    adapter = VendorApiAdapter()
    target = Target("127.0.0.1", 8081, extra={"open_ports": [8081, rtsp_server.port], "method": "vendor_api",
                                              "rtsp_port": rtsp_server.port})   # API port and RTSP port given separately
    assert await adapter.can_handle(target) and not await adapter.can_handle(_target(rtsp_server))   # only when chosen
    result = await adapter.probe(target, GOOD)
    assert result.ok and result.capability.protocol == "http_api" and result.evidence["device"]["Model"] == "DS-7608NI"
    assert result.evidence["target_extra"]["api_port"] == 8081
    target.extra.update(result.evidence["target_extra"])
    channels = await adapter.list_channels(target, GOOD)
    assert [(c.channel_no, c.name) for c in channels] == [(1, "Gate"), (2, "Yard")]
    assert channels[1].streams[0].codec == "h265" and DEVICE_PASSWORD not in channels[0].streams[0].uri


async def test_vendor_api_stops_on_rejected_credentials(rtsp_server, monkeypatch):
    calls = []
    _mock_http(monkeypatch, VendorApiAdapter, lambda req: calls.append(req.url.path) or httpx.Response(401))
    target = Target("127.0.0.1", None, extra={"open_ports": [80, rtsp_server.port], "method": "vendor_api",
                                              "rtsp_port": rtsp_server.port})
    result = await VendorApiAdapter().probe(target, Secret(DEVICE_USER, "wrong"))
    assert result.reason_code == "AUTH_FAILED" and len(calls) == 1 and rtsp_server.requests == 0
    no_http = Target("127.0.0.1", None, extra={"open_ports": [rtsp_server.port], "method": "vendor_api"})
    assert (await VendorApiAdapter().probe(no_http, GOOD)).reason_code == "PROTOCOL_UNSUPPORTED"


async def test_stream_url_adapter_hls_mjpeg_rtmp(monkeypatch):
    seen = []

    def handler(req):
        seen.append(str(req.url))
        if req.url.path == "/live/index.m3u8":
            return httpx.Response(200, headers={"content-type": "application/vnd.apple.mpegurl"}, text="#EXTM3U\n")
        if req.url.path == "/mjpg":
            return httpx.Response(200, headers={"content-type": "multipart/x-mixed-replace; boundary=x"}, content=b"--x")
        return httpx.Response(200, headers={"content-type": "text/html"}, text="<html>")

    _mock_http(monkeypatch, StreamUrlAdapter, handler)
    adapter = StreamUrlAdapter()

    def target(scheme, port, path):
        return Target("10.1.1.1", port, extra={"open_ports": [port], "rtsp_path": path,
                                               "stream": {"scheme": scheme, "port": port, "hostname": "cam.example.com"}})

    assert not await adapter.can_handle(Target("10.1.1.1", 554, extra={"open_ports": [554]}))   # never part of auto-detect
    hls = await adapter.probe(target("https", 443, "/live/index.m3u8"), Secret())
    assert hls.ok and hls.capability.protocol == "hls"
    assert hls.capability.streams[0].uri == "https://cam.example.com:443/live/index.m3u8"   # TLS keeps the certificate name
    assert seen[-1].startswith("https://cam.example.com")
    mjpeg = await adapter.probe(target("http", 8080, "/mjpg"), Secret())
    assert mjpeg.ok and mjpeg.capability.streams[0].codec == "mjpeg"
    assert mjpeg.capability.streams[0].uri == "http://{host}:8080/mjpg" and seen[-1].startswith("http://10.1.1.1:8080")
    assert (await adapter.probe(target("http", 80, "/index.html"), Secret())).reason_code == "PROTOCOL_UNSUPPORTED"
    rtmp = await adapter.probe(target("rtmp", 1935, "/live/key"), Secret())
    assert rtmp.ok and rtmp.capability.streams[0].uri == "rtmp://{host}:1935/live/key"
    closed = target("rtmp", 1935, "/live/key")
    closed.extra["open_ports"] = []
    assert (await adapter.probe(closed, Secret())).reason_code == "NETWORK_UNREACHABLE"


async def test_onvif_ptz_service_and_commands(monkeypatch):
    calls = fake_onvif(monkeypatch)
    adapter, target = OnvifAdapter(), Target("10.1.1.1", None, extra={"open_ports": [8000]})
    service = await adapter.ptz_service(target, GOOD)
    # the profile that carries the PTZ configuration; only the path of the device-reported address is kept
    assert service == {"port": 8000, "path": "/onvif/ptz", "profile": "p2"}
    assert await adapter.ptz_service(target, GOOD, channel_no=2) is None   # the device has one video source

    await adapter.ptz(target, GOOD, service, pan=-0.5)
    path, body = calls[-1]
    assert path == "/onvif/ptz" and "ContinuousMove" in body and "<tptz:ProfileToken>p2</tptz:ProfileToken>" in body
    assert '<tt:PanTilt x="-0.50" y="0.00"/>' in body and "tt:Zoom" not in body and "<tptz:Timeout>PT5S</tptz:Timeout>" in body
    await adapter.ptz(target, GOOD, service, zoom=1)
    assert '<tt:Zoom x="1.00"/>' in calls[-1][1] and "PanTilt" not in calls[-1][1]
    await adapter.ptz(target, GOOD, service)
    assert "<tptz:Stop " in calls[-1][1] and "ContinuousMove" not in calls[-1][1]
    assert DEVICE_PASSWORD not in "".join(body for _, body in calls)   # WS-Security sends a digest, never the password

    fake_onvif(monkeypatch, ptz=False)
    assert await adapter.ptz_service(target, GOOD) is None


def test_aac_sound_is_converted_without_touching_the_picture():
    direct = path_config(ResolvedSource("rtsp://u:p@10.1.1.1:554/main"))
    assert direct["source"] == "rtsp://u:p@10.1.1.1:554/main" and "runOnDemand" not in direct
    sound = path_config(ResolvedSource("rtsp://u:p@10.1.1.1:554/main", audio_transcode=True))["runOnDemand"]
    assert "-c:v copy -c:a libopus" in sound and "libx264" not in sound
    both = path_config(ResolvedSource("rtsp://u:p@10.1.1.1:554/main", needs_transcode=True, audio_transcode=True))["runOnDemand"]
    assert "libx264" in both and "-c:v copy" not in both and "-c:a libopus" in both
