from __future__ import annotations

import hashlib
import secrets
from datetime import timedelta

import jwt

from app.core.config import get_jwt_secret, get_settings
from app.core.db import utcnow

_ALG = "HS256"


def _encode(claims: dict, ttl: timedelta) -> str:
    now = utcnow()
    return jwt.encode({**claims, "iat": now, "exp": now + ttl}, get_jwt_secret(), algorithm=_ALG)


def create_access_token(user_id: str, role: str, session_id: str) -> str:
    return _encode({"typ": "access", "sub": user_id, "role": role, "sid": session_id},
                   timedelta(minutes=get_settings().access_token_minutes))


def create_playback_token(user_id: str, session_id: str, path: str) -> str:
    """Short-lived token bound to one media path and the read action."""
    return _encode({"typ": "playback", "sub": user_id, "sid": session_id, "path": path, "act": "read"},
                   timedelta(seconds=get_settings().playback_token_seconds))


def decode_token(token: str, expected_type: str) -> dict | None:
    try:
        claims = jwt.decode(token, get_jwt_secret(), algorithms=[_ALG])
    except jwt.PyJWTError:
        return None
    return claims if claims.get("typ") == expected_type else None


def new_refresh_token() -> str:
    return secrets.token_urlsafe(48)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()
