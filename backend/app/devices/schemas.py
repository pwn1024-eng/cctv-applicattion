from __future__ import annotations

from pydantic import BaseModel, Field, SecretStr


class DeviceTestIn(BaseModel):
    """Credential fields are write-only: no response model contains them."""
    host: str | None = Field(default=None, max_length=253)
    port: int | None = Field(default=None, ge=1, le=65535)
    rtsp_port: int | None = Field(default=None, ge=1, le=65535)   # when `port` is the device's API port
    username: str | None = Field(default=None, max_length=128)
    password: SecretStr | None = None
    vendor_hint: str | None = Field(default=None, max_length=64)
    rtsp_path: str | None = Field(default=None, max_length=512)
    rtsp_url: str | None = Field(default=None, max_length=1024)   # alternative to host/port/path
    stream_url: str | None = Field(default=None, max_length=1024)  # like rtsp_url, also rtmp(s) / http(s)
    method: str | None = Field(default=None, max_length=64)       # connection method (adapter id); empty = auto-detect
    site_id: str | None = None
    max_channels: int | None = Field(default=None, ge=1, le=64)


class CameraCreateIn(DeviceTestIn):
    name: str = Field(min_length=1, max_length=120)
    site_id: str
    location_id: str | None = None
    save_unverified: bool = False   # admin override: "Save anyway, mark as unverified"


class ChannelSelect(BaseModel):
    channel_no: int
    name: str | None = Field(default=None, max_length=120)


class RecorderCreateIn(DeviceTestIn):
    name: str = Field(min_length=1, max_length=120)
    site_id: str
    building_id: str | None = None
    channels: list[ChannelSelect] = []     # empty = all discovered channels
    max_concurrent_streams: int = Field(default=4, ge=1, le=64)


class CameraUpdateIn(DeviceTestIn):
    """Edit a saved camera. A blank username / password keeps the stored credential."""
    name: str = Field(min_length=1, max_length=120)
    save_unverified: bool = False


class RecorderUpdateIn(DeviceTestIn):
    """Edit a saved recorder. A blank username / password keeps the stored credential."""
    name: str = Field(min_length=1, max_length=120)
    max_concurrent_streams: int = Field(default=4, ge=1, le=64)


class CameraPatchIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    enabled: bool | None = None
    location_id: str | None = None


class PtzIn(BaseModel):
    """Speeds from -1 to 1: right, up and zoom-in are positive. All zero stops the movement."""
    pan: float = Field(default=0, ge=-1, le=1)
    tilt: float = Field(default=0, ge=-1, le=1)
    zoom: float = Field(default=0, ge=-1, le=1)


class BrandIn(BaseModel):
    """A brand entered in the wizard: its RTSP path, with {ch} where the channel number goes."""
    name: str = Field(min_length=1, max_length=40, pattern=r"^[A-Za-z0-9][A-Za-z0-9 ._+/&-]*$")
    main_path: str = Field(min_length=1, max_length=512)
    sub_path: str | None = Field(default=None, max_length=512)


class SiteIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    address: str | None = Field(default=None, max_length=255)
    timezone: str = "UTC"
    allowed_cidrs: list[str] = []


class BuildingIn(BaseModel):
    site_id: str
    name: str = Field(min_length=1, max_length=120)


class LocationIn(BaseModel):
    building_id: str
    name: str = Field(min_length=1, max_length=120)


class DashboardIn(BaseModel):
    name: str = Field(default="Default", max_length=80)
    grid_cols: int = Field(default=2, ge=1, le=6)
    grid_rows: int = Field(default=2, ge=1, le=6)
    layout: dict = {}
