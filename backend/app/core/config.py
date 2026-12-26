"""Application settings. All values can be overridden with environment variables."""
from __future__ import annotations

import base64
import json
import os
import secrets
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    env: str = "dev"  # dev | prod

    # Database. "{password}" is replaced by the content of db_password_file if set.
    database_url: str = "sqlite+aiosqlite:///./cctv.db"
    db_password_file: str = ""

    # Secrets: value or file (Docker secret). In dev they are generated if missing.
    master_key: str = ""  # base64 of 32 random bytes (KEK)
    master_key_file: str = ""
    jwt_secret: str = ""
    jwt_secret_file: str = ""
    key_version: int = 1
    dev_secrets_path: str = ".dev-secrets.json"

    access_token_minutes: int = 15
    refresh_token_days: int = 7
    playback_token_seconds: int = 120
    cookie_secure: bool = False
    cors_origins: str = "http://localhost:5173"

    # SSRF policy. Default deny: nothing is reachable until CIDRs are allowed
    # here (global) or on a site.
    allowed_cidrs: str = ""
    internal_service_nets: str = ""
    blocked_hostnames: str = "backend,worker,mediamtx,db,proxy,frontend"
    probe_ports: str = "80,81,88,443,554,1935,5544,7070,8000,8080,8081,8554,8899,10554,34567,37777"
    probe_timeout_seconds: float = 5.0
    # Brands added in the Add Device wizard (same format as adapters/vendor_http/profiles/*.yaml).
    custom_profiles_path: str = "custom-profiles.yaml"

    # Media gateway
    mediamtx_api_url: str = "http://localhost:9997"
    media_webrtc_base: str = "http://localhost:8889"
    media_hls_base: str = "http://localhost:8888"
    transcode_codecs: str = "h265,mjpeg,mpeg4"
    # Sound that WebRTC cannot carry: converted to Opus (picture untouched) so it can be heard. Empty = off.
    transcode_audio_codecs: str = "aac"
    # Converting a picture the browser cannot play (H.265) is the heaviest job of the server. It is shrunk to at most
    # this width first (0 = keep the recorder's size). Applies to recorder channels that use the recorder's own protocol.
    transcode_max_width: int = 1280
    # "" = on the processor (x264). "qsv" = on the Intel graphics chip (Quick Sync), about ten times less processor time
    # per channel; needs a recent Intel processor and its graphics driver. Try it with one channel first.
    transcode_hwaccel: str = ""
    # Live view: the stream of every enabled camera's wall tile is kept connected in the media gateway, so a tile shows
    # its picture at once instead of waiting for the camera to be dialled. A picture FFmpeg must convert (H.265) is kept
    # running only with live_prewarm_transcode. A recorder keeps one connection free (max_concurrent_streams - 1).
    live_prewarm: bool = True
    live_prewarm_transcode: bool = False
    live_prewarm_seconds: int = 30

    # Hik-Partner Pro cloud (devices by serial number). The stream is pulled by hpnet-worker (Windows only),
    # which the media gateway starts on demand; the AK / SK files are read by that worker only.
    hpnet_worker_path: str = ""   # hpnet-worker.exe; empty = the method reports that it is not set up
    hpnet_sdk_dir: str = ""       # folder that contains HPNetSDK.dll
    hpnet_ak_file: str = ""
    hpnet_sk_file: str = ""
    hpnet_domain: str = ""        # regional platform address, e.g. https://apiiind.hik-partner.com

    # Automatic recording of recorder (NVR / DVR) channels. The media gateway writes segments into the staging
    # folder; the worker then moves each finished segment to the group's storage (local folder or cloud bucket).
    # The staging folder must be the same disk for the worker and the media gateway (a shared volume in Docker).
    recordings_dir: str = "./recordings"          # staging folder as the backend / worker sees it
    recordings_gateway_dir: str = ""              # the same folder as the media gateway sees it; empty = recordings_dir
    recordings_local_root: str = "./recordings-store"   # "Local folder" storage profiles are sub-folders of this
    recording_segment_minutes: int = 10
    recording_reconcile_seconds: int = 30         # how often the gateway is told what to record
    recording_ship_seconds: int = 15              # how often finished segments are moved to storage
    recording_idle_seconds: int = 60              # a segment nobody wrote to for this long is finished

    # First-run admin
    bootstrap_admin_email: str = "admin@example.com"
    bootstrap_admin_password: str = ""
    # Single-user mode: the bootstrap admin is the only account. Its email/password follow the
    # BOOTSTRAP_ADMIN_* settings on every start, every other account is disabled and none can be created.
    single_user_mode: bool = False

    # Health monitor
    run_worker_in_api: bool = True
    health_interval_seconds: int = 45
    health_offline_after: int = 3

    def csv(self, value: str) -> list[str]:
        return [v.strip() for v in value.split(",") if v.strip()]

    @property
    def probe_port_list(self) -> list[int]:
        return [int(p) for p in self.csv(self.probe_ports)]

    @property
    def effective_database_url(self) -> str:
        url = self.database_url
        if "{password}" in url:
            url = url.replace("{password}", _read_secret("", self.db_password_file))
        return url


def _read_secret(value: str, file: str) -> str:
    if value:
        return value
    if file and Path(file).exists():
        return Path(file).read_text(encoding="utf-8").strip()
    return ""


@lru_cache
def get_settings() -> Settings:
    return Settings()


@lru_cache
def _secrets() -> tuple[bytes, str]:
    s = get_settings()
    master = _read_secret(s.master_key, s.master_key_file)
    jwt_secret = _read_secret(s.jwt_secret, s.jwt_secret_file)
    if not master or not jwt_secret:
        if s.env != "dev":
            raise RuntimeError("MASTER_KEY and JWT_SECRET (or *_FILE) must be set when ENV is not 'dev'")
        # Dev convenience only: generate once and keep in a local, git-ignored file.
        path = Path(s.dev_secrets_path)
        data = json.loads(path.read_text()) if path.exists() else {}
        data.setdefault("master_key", base64.b64encode(os.urandom(32)).decode())
        data.setdefault("jwt_secret", secrets.token_urlsafe(48))
        path.write_text(json.dumps(data))
        master = master or data["master_key"]
        jwt_secret = jwt_secret or data["jwt_secret"]
    key = base64.b64decode(master)
    if len(key) != 32:
        raise RuntimeError("MASTER_KEY must be base64 of exactly 32 bytes")
    return key, jwt_secret


def get_master_key() -> bytes:
    return _secrets()[0]


def get_jwt_secret() -> str:
    return _secrets()[1]
