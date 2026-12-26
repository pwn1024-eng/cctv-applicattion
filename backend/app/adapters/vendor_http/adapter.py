"""RTSP URL patterns loaded from profiles/*.yaml, tried against the single host supplied."""
from __future__ import annotations

import re
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

import yaml

from app.adapters.base import (HOST, PASSWORD, USERNAME, Capability, Channel, DeviceAdapter, ProbeResult, Secret, Target,
                               form_field, rtsp_port_for)
from app.adapters.rtsp_generic.adapter import AUTH_STATUSES, auth_failed, describe_stream
from app.adapters.rtsp_generic.client import RtspError
from app.core.config import get_settings

PROFILE_DIR = Path(__file__).parent / "profiles"
MAX_CANDIDATES = 6          # hard cap on patterns tried per probe
DEFAULT_MAX_CHANNELS = 16
HARD_MAX_CHANNELS = 64


@lru_cache
def load_profiles() -> list[dict]:
    profiles: list[dict] = []
    custom = Path(get_settings().custom_profiles_path)
    for file in sorted(PROFILE_DIR.glob("*.yaml")) + ([custom] if custom.exists() else []):
        for p in yaml.safe_load(file.read_text(encoding="utf-8")) or []:
            if p.get("id") and p.get("main") and not p.get("disabled"):
                profiles.append(p)
    return profiles


def brands() -> list[dict]:
    """Brand choices for the wizard: every profile's "brands" map (vendor hint -> display name)."""
    out: dict[str, dict] = {}
    for p in load_profiles():
        for key, label in (p.get("brands") or {}).items():
            out.setdefault(str(key).lower(), {"id": str(key).lower(), "label": str(label), "custom": bool(p.get("custom"))})
    return sorted(out.values(), key=lambda b: b["label"].lower())


def brand_slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


def builtin_vendor_names() -> set[str]:
    """Ids and vendor names of the shipped profiles; a brand added in the wizard may not take one of them."""
    return {str(v).lower() for p in load_profiles() if not p.get("custom") for v in [p["id"], *p.get("vendors", [])]}


def save_custom_brand(name: str, main_path: str, sub_path: str | None) -> dict:
    """Adds (or replaces) a brand entered in the wizard. Stored outside the code tree, in custom_profiles_path."""
    slug = brand_slug(name)
    file = Path(get_settings().custom_profiles_path)
    entries = (yaml.safe_load(file.read_text(encoding="utf-8")) or []) if file.exists() else []
    entries = [p for p in entries if p.get("id") != f"custom_{slug}"]
    profile = {"id": f"custom_{slug}", "custom": True, "vendors": [slug], "brands": {slug: name},
               "main": "rtsp://{host}:{port}" + main_path}
    if sub_path:
        profile["sub"] = "rtsp://{host}:{port}" + sub_path
    entries.append(profile)
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(yaml.safe_dump(entries, sort_keys=False, allow_unicode=True), encoding="utf-8")
    load_profiles.cache_clear()
    return {"id": slug, "label": name, "custom": True}


def _path(tpl: str, ch: int) -> str:
    """Profile template -> request path for one channel."""
    u = urlsplit(tpl.replace("{host}", "h").replace("{port}", "0").replace("{ch}", str(ch)))
    return (u.path or "/") + (f"?{u.query}" if u.query else "")


def _playback_match(stream_uri: str) -> tuple[dict, str, int] | None:
    """(profile, channel, port) of the profile with a playback pattern whose main pattern fits a stored stream template."""
    try:
        u = urlsplit(stream_uri.replace("{host}", "h"))
        port = u.port or 554
    except ValueError:
        return None
    path = (u.path or "/") + (f"?{u.query}" if u.query else "")
    for p in load_profiles():
        if not p.get("playback"):
            continue
        pattern = re.escape(_path(p["main"].replace("{ch}", "CHANNELNO"), 0)).replace("CHANNELNO", r"(\d+)")
        m = re.fullmatch(pattern, path)
        if m:
            return p, (m.group(1) if m.groups() else "1"), port
    return None


def playback_supported(stream_uri: str) -> bool:
    return _playback_match(stream_uri) is not None


def playback_template(stream_uri: str, start: datetime, end: datetime) -> str | None:
    """Credential-free playback URL ("{host}" placeholder kept) for a stored main-stream template.
    start / end are timezone-aware; see generic.yaml for how a profile wants them written."""
    found = _playback_match(stream_uri)
    if not found:
        return None
    profile, ch, port = found

    def fmt(t: datetime) -> str:
        t = t.astimezone(timezone.utc) if profile.get("playback_utc") else t.replace(tzinfo=None)
        return t.strftime(profile["playback_time"])

    return (profile["playback"].replace("{port}", str(port)).replace("{ch}", ch)
            .replace("{start}", fmt(start)).replace("{end}", fmt(end)))


class VendorProfileAdapter(DeviceAdapter):
    id = "vendor_http_profiles"
    priority = 30
    protocols = ("rtsp",)
    label = "Brand RTSP pattern"
    description = ("Uses the brand's known RTSP address pattern. Pick the brand, or type a new one and "
                   "enter its stream path once; it is then offered in the list.")
    fields = (form_field("vendor_hint", "Brand (pick one or type a new one)", "brand", "Hikvision, Dahua, Tapo…", required=True),
              HOST, form_field("port", "RTSP port (optional)", "number", "554"), USERNAME, PASSWORD)

    async def can_handle(self, target: Target) -> bool:
        return rtsp_port_for(target) is not None and not target.extra.get("rtsp_path")

    def _candidates(self, target: Target) -> list[dict]:
        hint = (target.extra.get("vendor_hint") or "").strip().lower()
        profiles = load_profiles()
        hinted = [p for p in profiles if hint and (hint == p["id"] or hint in [v.lower() for v in p.get("vendors", [])])]
        rest = [p for p in profiles if p not in hinted]
        return (hinted + rest)[:MAX_CANDIDATES]

    async def _streams(self, target: Target, secret: Secret, port: int, profile: dict, ch: int):
        """(status_of_main, streams). The sub stream is optional."""
        status, main = await describe_stream(target, secret, port, _path(profile["main"], ch), "main")
        if not main:
            return status, []
        streams = [main]
        if profile.get("sub"):
            try:
                _, sub = await describe_stream(target, secret, port, _path(profile["sub"], ch), "sub")
                if sub:
                    streams.append(sub)
            except RtspError:
                pass
        return 200, streams

    async def probe(self, target: Target, secret: Secret) -> ProbeResult:
        port = rtsp_port_for(target)
        tried: list[str] = []
        for profile in self._candidates(target):
            tried.append(profile["id"])
            try:
                status, streams = await self._streams(target, secret, port, profile, 1)
            except RtspError as e:
                return ProbeResult(False, e.reason_code, e.message, evidence={"tried": tried})
            if status in AUTH_STATUSES:
                return auth_failed(secret)  # stop immediately: never retry a rejected credential
            if streams:
                return ProbeResult(True, "OK", f"Matched RTSP pattern '{profile['id']}'", Capability("rtsp", streams),
                                   evidence={"tried": tried, "rtsp_port": port, "target_extra": {"profile_id": profile["id"]}})
        return ProbeResult(False, "PROTOCOL_UNSUPPORTED",
                           "No known RTSP URL pattern matched. Enter the exact stream path, or enable RTSP/ONVIF on the device.",
                           evidence={"tried": tried})

    async def list_channels(self, target: Target, secret: Secret) -> list[Channel]:
        port = rtsp_port_for(target)
        profile = next((p for p in load_profiles() if p["id"] == target.extra.get("profile_id")), None)
        if not profile:
            return []
        limit = 1 if "{ch}" not in profile["main"] else min(
            int(target.extra.get("max_channels") or DEFAULT_MAX_CHANNELS), HARD_MAX_CHANNELS)
        channels: list[Channel] = []
        misses = 0
        for ch in range(1, limit + 1):  # sequential on purpose: recorders have small connection limits
            try:
                status, streams = await self._streams(target, secret, port, profile, ch)
            except RtspError:
                break
            if status in AUTH_STATUSES:
                break
            if streams:
                misses = 0
                channels.append(Channel(ch, f"Channel {ch}", streams, online=True))
            else:
                misses += 1
                if misses >= 2:  # two consecutive missing channels = end of the recorder
                    break
        return channels
