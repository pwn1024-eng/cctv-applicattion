"""Private ("P6S" / ZView) protocol of Accuvision recorders on the command port (6060).

Everything here was read from recorded EasyVMS traffic and from the vendor's own client library; no vendor code is
used or shipped. Facts verified so far:

* Every message is a 36-byte header followed by an XML body (``<Command ID="n">...</Command>``, GB2312):
  magic ``05 01 11 54``, u32 ``0x1001``, u32 sequence, u32 0, big-endian u32 body length, u32 3, 12 zero bytes.
* Sign-in: LoginGetFlag (ID 26) -> LoginGetFlagReply (27) carries a decimal challenge ``LoginFlag``; the client answers
  with UserLogin (ID 24) whose ``LoginFlag`` is the hex of :func:`login_flag`. The reply is UserLoginReply (25).

The challenge answer is the vendor's own cipher (a DES variant, below) with the password as the key.

* Live video: RealStreamCreateRequest (ID 136) -> reply (137) with a ``MediaSession``; a second connection to the media
  port (6066) sends a media packet carrying that session number and is answered with a result; RealStreamStartRequest
  (138) then makes the recorder send media packets on it. A media packet is a 32-byte header (magic 0x05011150,
  version 0x1001, two big-endian lengths, 16 zero bytes), a 48-byte descriptor (kind at byte 28: 1 key frame, 2 delta
  frame, 8 audio, 128 stream header; the wall-clock time as year, month, day, hour, minute, second, millisecond u16s
  at bytes 12-25) and the data. Video data is a 28-byte vendor header followed by Annex-B H.264.

Run as a script this module is the worker the media gateway starts while someone watches a stream
(``p6s.py live --url p6s://user:pass@host:6060/<channel from 0>/<stream type> --out rtsp://...``).
"""
from __future__ import annotations

import argparse
import collections
import os
import queue
import re
import secrets
import socket
import struct
import subprocess
import sys
import threading
import time
import uuid
from urllib.parse import unquote

_IP = (
    58, 50, 42, 34, 26, 18, 10, 2, 60, 52, 44, 36, 28, 20, 12, 4,
    62, 54, 46, 38, 30, 22, 14, 6, 64, 56, 48, 40, 32, 24, 16, 8,
    57, 49, 41, 33, 25, 17, 9, 1, 59, 51, 43, 35, 27, 19, 11, 3,
    61, 53, 45, 37, 29, 21, 13, 5, 63, 55, 47, 39, 31, 23, 15, 7,
)
_FP = (
    40, 8, 48, 16, 56, 24, 64, 32, 39, 7, 47, 15, 55, 23, 63, 31,
    38, 6, 46, 14, 54, 22, 62, 30, 37, 5, 45, 13, 53, 21, 61, 29,
    36, 4, 44, 12, 52, 20, 60, 28, 35, 3, 43, 11, 51, 19, 59, 27,
    34, 2, 42, 10, 50, 18, 58, 26, 33, 1, 41, 9, 49, 17, 57, 25,
)
_E = (
    32, 1, 2, 3, 4, 5, 4, 5, 6, 7, 8, 9,
    8, 9, 10, 11, 12, 13, 12, 13, 14, 15, 16, 17,
    16, 17, 18, 19, 20, 21, 20, 21, 22, 23, 24, 25,
    24, 25, 26, 27, 28, 29, 28, 29, 30, 31, 32, 1,
)
_P = (
    16, 7, 20, 21, 29, 12, 28, 17, 1, 15, 23, 26, 5, 18, 31, 10,
    2, 8, 24, 14, 32, 27, 3, 9, 19, 13, 30, 6, 22, 11, 4, 25,
)
_PC1 = (
    57, 49, 41, 33, 25, 17, 9, 1, 58, 50, 42, 34, 26, 18, 10, 2,
    59, 51, 43, 35, 27, 19, 11, 3, 60, 52, 44, 36, 63, 55, 47, 39,
    31, 23, 15, 7, 62, 54, 46, 38, 30, 22, 14, 6, 61, 53, 45, 37,
    29, 21, 13, 5, 28, 20, 12, 4,
)
_PC2 = (
    14, 17, 11, 24, 1, 5, 3, 28, 15, 6, 21, 10, 23, 19, 12, 4,
    26, 8, 16, 7, 27, 20, 13, 2, 41, 52, 31, 37, 47, 55, 30, 40,
    51, 45, 33, 48, 44, 49, 39, 56, 34, 53, 46, 42, 50, 36, 29, 32,
)
_SHIFT = (
    1, 1, 2, 2, 2, 2, 2, 2, 1, 2, 2, 2, 2, 2, 2, 1,
)
_S1 = (
    14, 4, 13, 1, 2, 15, 11, 8, 3, 10, 6, 12, 5, 9, 0, 7,
    0, 15, 7, 4, 14, 2, 13, 1, 10, 6, 12, 11, 9, 5, 3, 8,
    4, 1, 14, 8, 13, 6, 2, 11, 15, 12, 9, 7, 3, 10, 5, 0,
    15, 12, 8, 2, 4, 9, 1, 7, 5, 11, 3, 14, 10, 0, 6, 13,
)
_S2 = (
    15, 1, 8, 14, 6, 11, 3, 4, 9, 7, 2, 13, 12, 0, 5, 10,
    3, 13, 4, 7, 15, 2, 8, 14, 12, 0, 1, 10, 6, 9, 11, 5,
    0, 14, 7, 11, 10, 4, 13, 1, 5, 8, 12, 6, 9, 3, 2, 15,
    13, 8, 10, 1, 3, 15, 4, 2, 11, 6, 7, 12, 0, 5, 14, 9,
)
_S3 = (
    10, 0, 9, 14, 6, 3, 15, 5, 1, 13, 12, 7, 11, 4, 2, 8,
    13, 7, 0, 9, 3, 4, 6, 10, 2, 8, 5, 14, 12, 11, 15, 1,
    13, 6, 4, 9, 8, 15, 3, 0, 11, 1, 2, 12, 5, 10, 14, 7,
    1, 10, 13, 0, 6, 9, 8, 7, 4, 15, 14, 3, 11, 5, 2, 12,
)
_S4 = (
    7, 13, 14, 3, 0, 6, 9, 10, 1, 2, 8, 5, 11, 12, 4, 15,
    13, 8, 11, 5, 6, 15, 0, 3, 4, 7, 2, 12, 1, 10, 14, 9,
    10, 6, 9, 0, 12, 11, 7, 13, 15, 1, 3, 14, 5, 2, 8, 4,
    3, 15, 0, 6, 10, 1, 13, 8, 9, 4, 5, 11, 12, 7, 2, 14,
)
_S5 = (
    2, 12, 4, 1, 7, 10, 11, 6, 8, 5, 3, 15, 13, 0, 14, 9,
    14, 11, 2, 12, 4, 7, 13, 1, 5, 0, 15, 10, 3, 9, 8, 6,
    4, 2, 1, 11, 10, 13, 7, 8, 15, 9, 12, 5, 6, 3, 0, 14,
    11, 8, 12, 7, 1, 14, 2, 13, 6, 15, 0, 9, 10, 4, 5, 3,
)
_S6 = (
    12, 1, 10, 15, 9, 2, 6, 8, 0, 13, 3, 4, 14, 7, 5, 11,
    10, 15, 4, 2, 7, 12, 9, 5, 6, 1, 13, 14, 0, 11, 3, 8,
    9, 14, 15, 5, 2, 8, 12, 3, 7, 0, 4, 10, 1, 13, 11, 6,
    4, 3, 2, 12, 9, 5, 15, 10, 11, 14, 1, 7, 6, 0, 8, 13,
)
_S7 = (
    4, 11, 2, 14, 15, 0, 8, 13, 3, 12, 9, 7, 5, 10, 6, 1,
    13, 0, 11, 7, 4, 9, 1, 10, 14, 3, 5, 12, 2, 15, 8, 6,
    1, 4, 11, 13, 12, 3, 7, 14, 10, 15, 6, 8, 0, 5, 9, 2,
    6, 11, 13, 8, 1, 4, 10, 7, 9, 5, 0, 15, 14, 2, 3, 12,
)
_S8 = (
    13, 2, 8, 4, 6, 15, 11, 1, 10, 9, 3, 14, 5, 0, 12, 7,
    1, 15, 13, 8, 10, 3, 7, 4, 12, 5, 6, 11, 0, 14, 9, 2,
    7, 11, 4, 1, 9, 12, 14, 2, 0, 6, 10, 13, 15, 3, 5, 8,
    2, 1, 14, 7, 4, 10, 8, 13, 15, 12, 9, 0, 3, 5, 6, 11,
)
_SBOXES = (_S1, _S2, _S3, _S4, _S5, _S6, _S7, _S8)
_MASK32 = 0xFFFFFFFF
CHALLENGE_OFFSET = 177   # the answer starts with hex(challenge + 177)


def _to_bits(block: bytes) -> list[int]:
    """Bits least-significant first within each byte (the vendor's convention)."""
    return [(block[i >> 3] >> (i & 7)) & 1 for i in range(len(block) * 8)]


def _from_bits(bits: list[int]) -> bytes:
    out = bytearray(len(bits) // 8)
    for i, v in enumerate(bits):
        if v:
            out[i >> 3] |= 1 << (i & 7)
    return bytes(out)


def _subkeys(key8: bytes) -> list[list[int]]:
    kb = _to_bits(key8)
    cd = [kb[i - 1] for i in _PC1]
    c, d = cd[:28], cd[28:]
    keys = []
    for s in _SHIFT:
        c, d = c[s:] + c[:s], d[s:] + d[:s]
        cd = c + d
        keys.append([cd[i - 1] for i in _PC2])
    return keys


def _feistel(r: list[int], k: list[int]) -> list[int]:
    x = [r[i - 1] ^ kb for i, kb in zip(_E, k)]
    out: list[int] = []
    for n in range(8):
        s = x[n * 6:n * 6 + 6]
        v = _SBOXES[n][(s[0] * 2 + s[5]) * 16 + s[1] * 8 + s[2] * 4 + s[3] * 2 + s[4]]
        out += [v & 1, (v >> 1) & 1, (v >> 2) & 1, (v >> 3) & 1]   # nibble written low bit first (non-standard)
    return [out[i - 1] for i in _P]


def _des(block: bytes, key8: bytes, decrypt: bool = False) -> bytes:
    """The vendor's DES: standard tables, but low-bit-first bit order, low-bit-first S-box output and no final swap."""
    keys = _subkeys(key8)
    bits = [_to_bits(block)[i - 1] for i in _IP]
    l, r = bits[:32], bits[32:]
    if decrypt:
        keys.reverse()
        l, r = r, l
    for k in keys:
        l, r = r, [a ^ b for a, b in zip(l, _feistel(r, k))]
    pre = r + l if decrypt else l + r
    return _from_bits([pre[i - 1] for i in _FP])


def encrypt_challenge(password: bytes, plain: bytes) -> bytes:
    """ECB-encrypts ``plain`` (a multiple of 8 bytes) with the password as key: DES for up to 8 bytes, otherwise
    two-key triple DES (key bytes 0-7 and 8-15; longer passwords are cut at 16)."""
    key = password[:16].ljust(16, b"\0")
    k1, k2 = key[:8], key[8:]
    out = b""
    for i in range(0, len(plain), 8):
        block = _des(plain[i:i + 8], k1)
        if len(password) > 8:
            block = _des(_des(block, k2, decrypt=True), k1)
        out += block
    return out


def login_flag(challenge: int, password: str, nonce: int | None = None) -> str:
    """The ``LoginFlag`` for UserLogin: hex of the encrypted ``"%8x" % (challenge + 177) + "%8x" % random``."""
    if nonce is None:
        nonce = secrets.randbelow(0x7FFF) + 1
    plain = f"{(challenge + CHALLENGE_OFFSET) & _MASK32:8x}{nonce:8x}".encode("ascii")
    return encrypt_challenge(password.encode("utf-8"), plain).hex()


# ---------------------------------------------------------------- client

SCHEME = "p6s://"
COMMAND_PORT = 6060
MEDIA_PORT = 6066
# RealStreamCreateRequest Type: 1 is the main stream, 2 the sub stream (verified on an AHB-8408HGB-AI: the same picture
# size at about a sixth of the bitrate). The wall plays the sub stream; full screen plays the main stream.
STREAM_TYPES = {"main": 1, "sub": 2}
_SOURCE = re.compile(r"^p6s://(?:([A-Za-z0-9._~%-]*):([A-Za-z0-9._~%-]*)@)?([0-9A-Za-z:.\[\]-]+):(\d{1,5})/(\d{1,3})/(\d)$")
_XML_HEAD = '<?xml version="1.0" encoding="GB2312" standalone="yes" ?>\n'
_COMMAND_MAGIC = bytes.fromhex("05011154")
_MEDIA_MAGIC = 0x05011150
_VIDEO_HEADER = 28
KIND_KEY, KIND_DELTA, KIND_AUDIO, KIND_HEADER = 1, 2, 8, 128


class P6sError(Exception):
    """``reason`` is one of the ProbeResult reason codes (AUTH_FAILED, TIMEOUT, NETWORK_UNREACHABLE, PROTOCOL_UNSUPPORTED)."""

    def __init__(self, reason: str, message: str) -> None:
        super().__init__(message)
        self.reason, self.message = reason, message


def _attr(text: str, name: str) -> str | None:
    key = f'{name}="'
    i = text.find(key)
    return text[i + len(key):text.find('"', i + len(key))] if i >= 0 else None


def _recv_exact(sock: socket.socket, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("the recorder closed the connection")
        buf += chunk
    return bytes(buf)


class Session:
    """A command connection (port 6060). A reader thread answers the recorder's heartbeats and queues every other reply."""

    def __init__(self, host: str, port: int = COMMAND_PORT, timeout: float = 8.0) -> None:
        try:
            self.sock = socket.create_connection((host, port), timeout=timeout)
        except socket.timeout:
            raise P6sError("TIMEOUT", "The recorder did not answer on its command port in time.") from None
        except OSError:
            raise P6sError("NETWORK_UNREACHABLE", "Could not connect to the recorder's command port.") from None
        self.sock.settimeout(None)
        self.timeout = timeout
        self._seq = 0
        self._send_lock = threading.Lock()
        self._replies: queue.Queue = queue.Queue()
        self._closed = False
        threading.Thread(target=self._read_loop, daemon=True).start()

    def _frame(self, seq: int, cmd_id: int, inner: str) -> bytes:
        body = (_XML_HEAD + f'<Command ID="{cmd_id}">\n    {inner}\n</Command>\n').encode("gb2312") + b"\0"
        return _COMMAND_MAGIC + struct.pack(">IIIIII", 0x1001, seq, 0, len(body), 3, 0) + b"\0" * 8 + body

    def _send(self, data: bytes) -> None:
        with self._send_lock:
            self.sock.sendall(data)

    def _read_loop(self) -> None:
        try:
            while True:
                head = _recv_exact(self.sock, 36)
                length = struct.unpack_from(">I", head, 16)[0]
                text = _recv_exact(self.sock, length).rstrip(b"\0").decode("gb2312", "replace")
                cmd = _attr(text, "ID")
                if cmd == "78":   # HeartBeatNotice: echoed with the same sequence number
                    self._send(self._frame(struct.unpack_from(">I", head, 8)[0], 79,
                                           '<HeartBeatNoticeReply CmdReply="0" NetDataFlow="0" NetHistoryDataFlow="0" />'))
                else:
                    self._replies.put((int(cmd) if cmd and cmd.isdigit() else -1, text))
        except (OSError, ConnectionError):
            pass
        finally:
            self._replies.put(None)

    def ask(self, cmd_id: int, inner: str) -> str:
        """Sends a command and returns the reply with ID cmd_id + 1."""
        self._seq += 1
        try:
            self._send(self._frame(self._seq, cmd_id, inner))
        except OSError:
            raise P6sError("NETWORK_UNREACHABLE", "The connection to the recorder was lost.") from None
        end = time.monotonic() + self.timeout
        while True:
            try:
                item = self._replies.get(timeout=max(0.1, end - time.monotonic()))
            except queue.Empty:
                raise P6sError("TIMEOUT", "The recorder did not answer in time.") from None
            if item is None:
                raise P6sError("NETWORK_UNREACHABLE", "The connection to the recorder was lost.")
            if item[0] == cmd_id + 1:
                return item[1]
            if time.monotonic() > end:
                raise P6sError("TIMEOUT", "The recorder did not answer in time.")

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self.timeout = min(self.timeout, 2.0)
        try:
            self.ask(28, "<Logout />")   # waits for the recorder's answer: closing first can reset the connection under it
        except (P6sError, OSError):
            pass
        try:
            self.sock.close()
        except OSError:
            pass

    def __enter__(self) -> "Session":
        return self

    def __exit__(self, *exc) -> None:
        self.close()


def sign_in(host: str, port: int, username: str, password: str, timeout: float = 8.0) -> Session:
    """A signed-in Session. One attempt only: a rejected password is never retried. Raises P6sError."""
    session = Session(host, port, timeout)
    try:
        challenge = _attr(session.ask(26, "<LoginGetFlag />"), "LoginFlag")
        if not challenge or not challenge.lstrip("-").isdigit():
            raise P6sError("PROTOCOL_UNSUPPORTED", "The recorder's private protocol did not answer as expected.")
        mac = ":".join(f"{(uuid.getnode() >> shift) & 0xFF:02x}" for shift in range(40, -8, -8))
        ip = session.sock.getsockname()[0]
        flag = login_flag(int(challenge), password)
        reply = session.ask(24, f'<UserLogin UserName="{_xml_attr(username)}" UserIP="{ip}" UserMAC="{mac}" LoginFlag="{flag}" />')
        if _attr(reply, "CmdReply") != "0":
            raise P6sError("AUTH_FAILED", "The recorder rejected the username or password.")
    except BaseException:
        session.close()
        raise
    return session


def _xml_attr(value: str) -> str:
    return value.replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;").replace(">", "&gt;")


def _media_packet(body: bytes) -> bytes:
    return struct.pack(">IIII", _MEDIA_MAGIC, 0x1001, len(body), 0) + b"\0" * 16 + body


def _read_media_packet(sock: socket.socket) -> tuple[int, bytes, bytes]:
    """(kind, descriptor, data) of the next media packet on the media port."""
    head = _recv_exact(sock, 32)
    magic, _version, len1, len2 = struct.unpack_from(">IIII", head, 0)
    if magic != _MEDIA_MAGIC or len1 > 4096 or len2 > 16_000_000:
        raise ConnectionError("unexpected data on the media port")
    body = _recv_exact(sock, len1 + len2)
    part1 = body[:len1]
    kind = struct.unpack_from(">I", part1, 28)[0] if len1 >= 32 else 0
    return kind, part1, body[len1:]


class LiveStream:
    """One live channel. ``channel`` counts from 0; ``stream_type`` is the RealStreamCreateRequest Type."""

    def __init__(self, session: Session, host: str, channel: int, stream_type: int = 1, mode: int = 0,
                 media_port: int = MEDIA_PORT) -> None:
        self.session, self.host, self.channel, self.stream_type, self.mode = session, host, channel, stream_type, mode
        self.media_port = media_port
        self.media: socket.socket | None = None
        self.media_session: str | None = None

    def open(self) -> "LiveStream":
        reply = self.session.ask(136, f'<RealStreamCreateRequest Channel="{self.channel}" Mode="{self.mode}" Type="{self.stream_type}" />')
        sid = _attr(reply, "MediaSession")
        if not sid or _attr(reply, "Result") != "0":
            raise P6sError("PROTOCOL_UNSUPPORTED", f"The recorder refused to open channel {self.channel + 1}.")
        self.media_session = sid
        try:
            self.media = socket.create_connection((self.host, self.media_port), timeout=self.session.timeout)
            self.media.sendall(_media_packet(struct.pack(">I", int(sid))))
            _kind, result, _ = _read_media_packet(self.media)
            if result[:4] != b"\0\0\0\0":
                raise P6sError("PROTOCOL_UNSUPPORTED", "The recorder's media port refused the stream.")
            self.session.ask(138, f'<RealStreamStartRequest MediaSession="{sid}" />')
        except socket.timeout:
            self.close()
            raise P6sError("TIMEOUT", "The recorder's media port did not answer in time.") from None
        except (OSError, ConnectionError):
            self.close()
            raise P6sError("NETWORK_UNREACHABLE", "Could not open the recorder's media port.") from None
        except P6sError:
            self.close()
            raise
        return self

    def packets(self):
        """Yields (kind, descriptor, data) forever (until the connection ends)."""
        self.media.settimeout(15)
        while True:
            yield _read_media_packet(self.media)

    def pictures(self):
        """Yields (is_key_frame, Annex-B access unit) in order, starting at the first key frame: the recorder joins a
        channel in the middle of a group of pictures, and a decoder cannot size the picture from the frames before it."""
        started = False
        for kind, _descriptor, data in self.packets():
            started = started or kind == KIND_KEY
            if started and kind in (KIND_KEY, KIND_DELTA) and len(data) > _VIDEO_HEADER:
                yield kind == KIND_KEY, data[_VIDEO_HEADER:]

    def video(self):
        """Yields H.264 / H.265 Annex-B access units in order, starting at the first key frame."""
        for _key, unit in self.pictures():
            yield unit

    def close(self) -> None:
        if self.media is not None:
            try:
                self.media.close()
            except OSError:
                pass
            self.media = None
        if self.media_session:
            for cmd, name in ((140, "RealStreamStopRequest"), (142, "RealStreamDestroyRequest")):
                try:
                    self.session.ask(cmd, f'<{name} MediaSession="{self.media_session}" />')
                except P6sError:
                    break
            self.media_session = None

    def __enter__(self) -> "LiveStream":
        return self.open()

    def __exit__(self, *exc) -> None:
        self.close()


# ---------------------------------------------------------------- gateway integration

def _arg(value: str) -> str:
    """A command-line argument for the gateway. Forward slashes: the gateway treats a backslash as an escape."""
    return str(value).strip().replace("\\", "/")


def stream_cmd(source: str, transcode: bool) -> str:
    """runOnDemand command for the media gateway. $RTSP_PORT and $MTX_PATH are set by MediaMTX."""
    if not _SOURCE.match(source):
        raise ValueError("Not a valid P6S stream address")
    args = [sys.executable, os.path.abspath(__file__), "live", "--url", source]
    if transcode:
        args.append("--transcode")
    from app.core.config import get_settings   # not at the top: this file also runs on its own as the worker
    s = get_settings()
    if s.transcode_max_width > 0:
        args += ["--max-width", str(s.transcode_max_width)]
    if s.transcode_hwaccel.strip().lower() in _HWACCELS:
        args += ["--hwaccel", s.transcode_hwaccel.strip().lower()]
    return " ".join(f'"{_arg(a)}"' for a in args) + " --out rtsp://localhost:$RTSP_PORT/$MTX_PATH"


def detect_codec(unit: bytes) -> str:
    """"H265" or "H264" from the first NAL unit of a picture. The stream's own header always says H264, even for the
    recorder's H.265 channels, so the picture data decides: H.265 opens with a VPS / SPS / PPS / AUD or an IDR slice."""
    start = 4 if unit[:4] == b"\x00\x00\x00\x01" else 3
    first = unit[start] if len(unit) > start else 0
    return "H265" if first in (0x40, 0x42, 0x44, 0x46, 0x26, 0x28) else "H264"


_HWACCELS = ("qsv",)
_BACKLOG_PICTURES = 60   # about two to three seconds of video: more than this waiting for ffmpeg means it cannot keep up
_OUTPUT_STALL_SECONDS = 30   # ffmpeg that has published no picture for this long is given up (see _Output)


def _ffmpeg_args(out: str, transcode: bool, hevc: bool = False, max_width: int = 0, hwaccel: str = "") -> list[str]:
    """ffmpeg reads the pictures on stdin and publishes them to the gateway. Written for the least delay: a short look at the
    stream before it starts (the default waits for up to five seconds of picture). The input is NOT switched to
    ``nobuffer`` / ``low_delay``: both lose or stall pictures on streams that reorder them (B-frames).
    A transcode shrinks wide pictures to ``max_width`` first (the commas of the width limit are escaped for ffmpeg).
    ``-progress`` makes ffmpeg report every published picture on its stdout, which _Output watches.
    A transcode stamps each picture with the time it arrives (``setpts``) and keeps the pictures it is given
    (``-fps_mode passthrough``). The raw stream carries no usable timing, and with ffmpeg's default constant frame rate it
    answered the jump of the first stamps by repeating the first picture tens of thousands of times: the stream was
    live, but the viewer saw one frozen frame (the recorder's own clock stuck) for as long as ffmpeg took to catch up."""
    hw = transcode and hwaccel == "qsv"
    arrival = "setpts=(RTCTIME-RTCSTART)/(TB*1000000)"
    before = ["-hwaccel", "qsv", "-hwaccel_output_format", "qsv", "-c:v", "hevc_qsv" if hevc else "h264_qsv"] if hw else []
    if not transcode:
        video = ["-c:v", "copy"]
    elif hw:
        video = ["-vf", (f"scale_qsv=w=min({max_width}\\,iw):h=-1," if max_width > 0 else "") + arrival] + [
            "-c:v", "h264_qsv", "-profile:v", "baseline", "-g", "30", "-b:v", "4M", "-async_depth", "1", "-fps_mode", "passthrough"]
    else:
        video = ["-vf", (f"scale=min({max_width}\\,iw):-2," if max_width > 0 else "") + arrival] + [
            "-c:v", "libx264", "-preset", "ultrafast", "-tune", "zerolatency", "-profile:v", "baseline", "-pix_fmt", "yuv420p", "-g", "30",
            "-fps_mode", "passthrough"]
    return (["ffmpeg", "-hide_banner", "-loglevel", "error", "-progress", "pipe:1", "-fflags", "+genpts",
             "-probesize", "2000000", "-analyzeduration", "1000000", "-use_wallclock_as_timestamps", "1"] + before
            + ["-f", "hevc" if hevc else "h264", "-i", "pipe:0", "-an"] + video + ["-f", "rtsp", "-rtsp_transport", "tcp", out])


class _Output:
    """Watches what ffmpeg publishes (its ``-progress`` report on stdout) and ends it when that stops.

    An ffmpeg that keeps reading pictures but publishes nothing used to live for ever: the hardware (QSV) decoder stops
    giving out pictures after the stream skipped ahead (see _Backlog), and sometimes never gets going at all when many
    channels start together on a busy server. The gateway only restarts a worker that has exited, so the channel stayed
    dark. Now ffmpeg is ended when it has published no picture for ``stall`` seconds, the worker exits, and the gateway
    starts it again with a fresh stream from the recorder, which is known to play."""

    def __init__(self, proc: subprocess.Popen, stall: float = _OUTPUT_STALL_SECONDS) -> None:
        self.proc, self.stall = proc, stall
        self.frames = 0
        self.last = time.monotonic()   # when ffmpeg last put out a picture (its start until the first one)
        self.stalled = False
        threading.Thread(target=self._read, daemon=True).start()
        threading.Thread(target=self._watch, daemon=True).start()

    def _read(self) -> None:
        for line in self.proc.stdout:   # one "key=value" per line, a block every half second
            if line.startswith(b"frame="):
                try:
                    n = int(line[6:].strip())
                except ValueError:
                    continue
                if n > self.frames:
                    self.frames, self.last = n, time.monotonic()

    def _watch(self) -> None:
        while self.proc.poll() is None:
            if time.monotonic() - self.last > self.stall:
                self.stalled = True
                print(f"p6s: ffmpeg has published nothing for {int(self.stall)} s, restarting the stream", file=sys.stderr, flush=True)
                self.proc.kill()   # the feeding thread's next write fails and the worker exits
                return
            time.sleep(1)


class _Backlog:
    """Hands pictures from the thread that reads the recorder to the thread that feeds ffmpeg.

    ffmpeg that cannot keep up (a heavy transcode on a busy server) used to block the reader: the recorder's connection
    filled up and the picture on screen fell further behind every second, up to minutes. Now only about
    ``limit`` pictures may wait. When more would, the waiting ones are dropped and the stream resumes at the next key
    frame, so what is shown is never more than a few seconds old."""

    def __init__(self, limit: int = _BACKLOG_PICTURES) -> None:
        self.limit, self.dropped = limit, 0
        self._items: collections.deque[bytes] = collections.deque()
        self._cv = threading.Condition()
        self._need_key = False   # after a drop, pictures are skipped until the next key frame
        self._error: BaseException | None = None
        self._ended = False

    def put(self, key: bool, unit: bytes) -> None:
        with self._cv:
            if self._need_key and not key:
                self.dropped += 1
                return
            if len(self._items) >= self.limit:
                self.dropped += len(self._items)
                self._items.clear()
                if not key:
                    self._need_key = True
                    self.dropped += 1
                    return
            self._need_key = False
            self._items.append(unit)
            self._cv.notify()

    def end(self, error: BaseException | None = None) -> None:
        with self._cv:
            self._error, self._ended = error or ConnectionError("the recorder stopped sending video"), True
            self._cv.notify_all()

    def get(self) -> bytes:
        """The next picture; once the reader has ended and everything is delivered, raises what ended it."""
        with self._cv:
            while not self._items:
                if self._ended:
                    raise self._error  # type: ignore[misc]
                self._cv.wait()
            return self._items.popleft()


def run_live(source: str, out: str, transcode: bool = False, max_width: int = 0, hwaccel: str = "") -> int:
    """Worker body: pulls the channel from the recorder and publishes it to ``out`` through ffmpeg. Returns an exit code."""
    m = _SOURCE.match(source)
    if not m:
        print("invalid source", file=sys.stderr)
        return 2
    user, password, host, port, channel, stream_type = m.groups()
    ffmpeg = None
    output: _Output | None = None
    try:
        with sign_in(host.strip("[]"), int(port), unquote(user or ""), unquote(password or "")) as session, \
                LiveStream(session, host.strip("[]"), int(channel), int(stream_type)) as live:
            backlog = _Backlog()

            def pump() -> None:   # reads the recorder at its own pace, whatever ffmpeg is doing
                try:
                    for key, picture in live.pictures():
                        backlog.put(key, picture)
                    backlog.end()
                except BaseException as e:   # handed to the loop below, which reports it
                    backlog.end(e)

            threading.Thread(target=pump, daemon=True).start()
            reported = 0
            while True:
                unit = backlog.get()
                if ffmpeg is None:   # started with the first picture, when the stream's codec is known
                    codec = detect_codec(unit)
                    print(f"p6s: channel {int(channel) + 1} sends {codec}, first picture {unit[:12].hex()}", file=sys.stderr, flush=True)
                    ffmpeg = subprocess.Popen(
                        _ffmpeg_args(os.path.expandvars(out), transcode or codec != "H264", codec in ("H265", "HEVC"), max_width, hwaccel),
                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                    output = _Output(ffmpeg)
                ffmpeg.stdin.write(unit)
                if backlog.dropped - reported >= backlog.limit:   # the server is too busy for this channel
                    reported = backlog.dropped
                    print(f"p6s: ffmpeg is behind, {reported} pictures skipped so far to stay live", file=sys.stderr, flush=True)
    except P6sError as e:
        print(f"{e.reason}: {e.message}", file=sys.stderr)
        return 1
    except (OSError, ConnectionError) as e:   # includes a closed ffmpeg pipe and a stalled media connection
        if not (output and output.stalled):   # a stall was already reported by the watchdog
            print(f"stream ended: {type(e).__name__}", file=sys.stderr)
        return 1
    finally:
        if ffmpeg is not None:
            try:
                ffmpeg.stdin.close()
            except OSError:
                pass
            ffmpeg.terminate()
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="P6S stream worker")
    sub = ap.add_subparsers(dest="mode", required=True)
    live = sub.add_parser("live")
    live.add_argument("--url", required=True)
    live.add_argument("--out", required=True)
    live.add_argument("--transcode", action="store_true")
    live.add_argument("--max-width", type=int, default=0)
    live.add_argument("--hwaccel", default="")
    args = ap.parse_args(argv)
    return run_live(args.url, args.out, args.transcode, max(0, args.max_width), args.hwaccel if args.hwaccel in _HWACCELS else "")


if __name__ == "__main__":
    sys.exit(main())
