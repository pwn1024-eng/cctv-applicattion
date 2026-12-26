import os

import pytest
from cryptography.exceptions import InvalidTag

from app.adapters.base import Secret
from app.connections.resolver import build_source_url
from app.core.logging import redact
from app.security import ssrf
from app.security.crypto import decrypt_secret, encrypt_secret, rewrap
from app.security.ratelimit import SlidingWindowLimiter
from app.security.tokens import create_playback_token, decode_token


def test_crypto_roundtrip_and_ciphertext_is_opaque():
    kek = os.urandom(32)
    enc = encrypt_secret({"username": "admin", "password": "hunter2-very-secret"}, kek, 1)
    assert b"hunter2" not in enc.ciphertext and b"admin" not in enc.ciphertext
    assert decrypt_secret(enc, kek) == {"username": "admin", "password": "hunter2-very-secret"}


def test_crypto_rejects_wrong_key_and_tampering():
    kek = os.urandom(32)
    enc = encrypt_secret({"password": "x"}, kek, 1)
    with pytest.raises(InvalidTag):
        decrypt_secret(enc, os.urandom(32))
    enc.ciphertext = bytes([enc.ciphertext[0] ^ 1]) + enc.ciphertext[1:]
    with pytest.raises(InvalidTag):
        decrypt_secret(enc, kek)


def test_crypto_rewrap_for_key_rotation():
    old, new = os.urandom(32), os.urandom(32)
    enc = encrypt_secret({"password": "p"}, old, 1)
    rotated = rewrap(enc, old, new, 2)
    assert rotated.key_version == 2 and decrypt_secret(rotated, new) == {"password": "p"}
    with pytest.raises(InvalidTag):
        decrypt_secret(rotated, old)


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost", "169.254.169.254", "::1", "0.0.0.0",
                                  "::ffff:127.0.0.1", "224.0.0.1", "[::1]"])
async def test_ssrf_always_blocked_even_when_allow_listed(host):
    with pytest.raises(ssrf.TargetBlocked):
        await ssrf.validate_target(host, ["0.0.0.0/0", "::/0"])


async def test_ssrf_default_deny_and_allow_list():
    with pytest.raises(ssrf.TargetNotAllowed):
        await ssrf.validate_target("192.168.1.50", [])
    with pytest.raises(ssrf.TargetNotAllowed):
        await ssrf.validate_target("192.168.2.50", ["192.168.1.0/24"])
    assert str(await ssrf.validate_target("192.168.1.50", ["192.168.1.0/24"])) == "192.168.1.50"


async def test_ssrf_unresolvable_host_is_rejected():
    with pytest.raises(ssrf.TargetBlocked):
        await ssrf.validate_target("no-such-host.invalid", ["0.0.0.0/0"])


def test_port_allow_list():
    ssrf.check_port(554)
    ssrf.check_port(None)
    with pytest.raises(ssrf.PortNotAllowed):
        ssrf.check_port(22)
    with pytest.raises(ssrf.PortNotAllowed):
        ssrf.check_port(9997)   # MediaMTX control API port must never be probeable


def test_source_url_injects_and_escapes_credentials():
    url = build_source_url("rtsp://{host}:554/cam/realmonitor?channel=1&subtype=0", "192.168.1.50",
                           Secret("user name", "p@ss/w:rd"))
    assert url == "rtsp://user%20name:p%40ss%2Fw%3Ard@192.168.1.50:554/cam/realmonitor?channel=1&subtype=0"
    assert build_source_url("rtsp://{host}:554/live", "fd00::1", Secret()) == "rtsp://[fd00::1]:554/live"


def test_log_redaction():
    out = redact('pulling rtsp://admin:hunter2@10.0.0.5:554/x with password=hunter2 and "token": "abc.def"')
    assert "hunter2" not in out and "abc.def" not in out and "rtsp://***:***@10.0.0.5" in out


def test_playback_token_is_typed_and_bound():
    token = create_playback_token("u1", "s1", "cam_x_main")
    claims = decode_token(token, "playback")
    assert claims["path"] == "cam_x_main" and claims["act"] == "read"
    assert decode_token(token, "access") is None          # cannot be used as an API token
    assert decode_token(token + "x", "playback") is None  # tampered


def test_sliding_window_limiter():
    limiter = SlidingWindowLimiter(2, 60)
    assert limiter.hit("k") and limiter.hit("k") and not limiter.hit("k")
    assert limiter.hit("other")
