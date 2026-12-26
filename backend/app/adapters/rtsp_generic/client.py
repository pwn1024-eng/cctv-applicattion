"""Minimal async RTSP client: DESCRIBE with Basic/Digest auth and SDP parsing."""
from __future__ import annotations

import asyncio
import base64
import hashlib
import os
import re
from dataclasses import dataclass

from app.adapters.base import fmt_host

_MAX_BODY = 65536


class RtspError(Exception):
    def __init__(self, reason_code: str, message: str):
        super().__init__(message)
        self.reason_code = reason_code
        self.message = message


@dataclass
class RtspResponse:
    status: int
    headers: dict[str, list[str]]
    body: str


async def _read_response(reader: asyncio.StreamReader) -> RtspResponse:
    head = (await reader.readuntil(b"\r\n\r\n")).decode("utf-8", "replace")
    lines = head.split("\r\n")
    m = re.match(r"RTSP/\d\.\d\s+(\d{3})", lines[0])
    if not m:
        raise RtspError("PROTOCOL_UNSUPPORTED", "The port answered but does not speak RTSP")
    headers: dict[str, list[str]] = {}
    for line in lines[1:]:
        if ":" in line:
            k, v = line.split(":", 1)
            headers.setdefault(k.strip().lower(), []).append(v.strip())
    try:
        length = min(int(headers.get("content-length", ["0"])[0] or 0), _MAX_BODY)
    except ValueError:
        length = 0
    body = (await reader.readexactly(length)).decode("utf-8", "replace") if length > 0 else ""
    return RtspResponse(int(m.group(1)), headers, body)


def _md5(s: str) -> str:
    return hashlib.md5(s.encode()).hexdigest()


def build_auth_header(method: str, uri: str, challenges: list[str], username: str, password: str) -> str | None:
    digest = next((c for c in challenges if c.lower().startswith("digest")), None)
    if digest:
        p = {k.lower(): (a or b) for k, a, b in re.findall(r'(\w+)=(?:"([^"]*)"|([^,\s]*))', digest[6:])}
        realm, nonce = p.get("realm", ""), p.get("nonce", "")
        ha1 = _md5(f"{username}:{realm}:{password}")
        ha2 = _md5(f"{method}:{uri}")
        parts = [f'username="{username}"', f'realm="{realm}"', f'nonce="{nonce}"', f'uri="{uri}"']
        if "auth" in [q.strip() for q in p.get("qop", "").split(",")]:
            cnonce, nc = os.urandom(8).hex(), "00000001"
            response = _md5(f"{ha1}:{nonce}:{nc}:{cnonce}:auth:{ha2}")
            parts += ["qop=auth", f"nc={nc}", f'cnonce="{cnonce}"']
        else:
            response = _md5(f"{ha1}:{nonce}:{ha2}")
        parts.append(f'response="{response}"')
        if p.get("opaque"):
            parts.append(f'opaque="{p["opaque"]}"')
        return "Digest " + ", ".join(parts)
    if any(c.lower().startswith("basic") for c in challenges):
        return "Basic " + base64.b64encode(f"{username}:{password}".encode()).decode()
    return None


async def describe(host: str, port: int, path: str, username: str | None, password: str | None,
                   timeout: float = 5.0) -> RtspResponse:
    """DESCRIBE a path. At most one authenticated attempt is made (lockout safety)."""
    uri = f"rtsp://{fmt_host(host)}:{port}{path}"

    async def once(auth: str | None, cseq: int) -> RtspResponse:
        reader, writer = await asyncio.open_connection(host, port)
        try:
            req = (f"DESCRIBE {uri} RTSP/1.0\r\nCSeq: {cseq}\r\nUser-Agent: cctv-platform\r\n"
                   f"Accept: application/sdp\r\n" + (f"Authorization: {auth}\r\n" if auth else "") + "\r\n")
            writer.write(req.encode())
            await writer.drain()
            return await _read_response(reader)
        finally:
            writer.close()

    async def run() -> RtspResponse:
        resp = await once(None, 1)
        if resp.status == 401 and username:
            header = build_auth_header("DESCRIBE", uri, resp.headers.get("www-authenticate", []), username, password or "")
            if header:
                resp = await once(header, 2)
        return resp

    try:
        return await asyncio.wait_for(run(), timeout)
    except TimeoutError:
        raise RtspError("TIMEOUT", f"RTSP port {port} did not answer in time") from None
    except (asyncio.IncompleteReadError, asyncio.LimitOverrunError):
        raise RtspError("PROTOCOL_UNSUPPORTED", f"Port {port} closed the connection or is not RTSP") from None
    except OSError:
        raise RtspError("NETWORK_UNREACHABLE", f"Could not connect to RTSP port {port}") from None


_VIDEO = {"h264": "h264", "h265": "h265", "hevc": "h265", "jpeg": "mjpeg", "mp4v-es": "mpeg4", "vp8": "vp8", "vp9": "vp9"}
_AUDIO = {"mpeg4-generic": "aac", "mp4a-latm": "aac", "pcmu": "pcmu", "pcma": "pcma", "opus": "opus", "g726-16": "g726",
          "g726-32": "g726"}
_STATIC_AUDIO = {"0": "pcmu", "8": "pcma"}


def parse_sdp(sdp: str) -> dict:
    """Extract codec, audio codec and (when the device advertises them) fps and dimensions."""
    out: dict = {"codec": None, "audio_codec": None, "width": None, "height": None, "fps": None}
    section = None
    for raw in sdp.splitlines():
        line = raw.strip()
        if line.startswith("m="):
            parts = line[2:].split()
            section = parts[0] if parts else None
            payloads = parts[3:]
            if section == "video" and "26" in payloads:
                out["codec"] = "mjpeg"
            if section == "audio":
                out["audio_codec"] = next((_STATIC_AUDIO[p] for p in payloads if p in _STATIC_AUDIO), None)
        elif line.startswith("a=rtpmap:") and section in ("video", "audio"):
            m = re.match(r"a=rtpmap:\d+\s+([^/\s]+)", line)
            name = m.group(1).lower() if m else ""
            if section == "video" and name in _VIDEO:
                out["codec"] = _VIDEO[name]
            elif section == "audio" and name in _AUDIO:
                out["audio_codec"] = _AUDIO[name]
        elif line.startswith("a=framerate:") and section == "video":
            try:
                out["fps"] = float(line.split(":", 1)[1])
            except ValueError:
                pass
        elif line.startswith("a=x-dimensions:") and section == "video":
            m = re.match(r"a=x-dimensions:\s*(\d+)\s*,\s*(\d+)", line)
            if m:
                out["width"], out["height"] = int(m.group(1)), int(m.group(2))
    return out
