# Adapter Guide

Core code only knows `app.adapters.base.DeviceAdapter`. A new manufacturer or protocol is added
without editing `core`, `devices`, `connections` or `media`.

## Option 1: a URL pattern (no code)

Most local/OEM recorders only need an RTSP URL pattern. Add an entry to
`backend/app/adapters/vendor_http/profiles/generic.yaml` (or a new `*.yaml` beside it):

```yaml
- id: my_brand
  vendors: [mybrand]                       # matched against the wizard's "vendor hint"
  main: "rtsp://{host}:{port}/live/ch{ch}/0"
  sub:  "rtsp://{host}:{port}/live/ch{ch}/1"
```

Placeholders: `{host}`, `{port}`, `{ch}`. Never write credentials in a pattern; the backend injects
them in memory. A pattern without `{ch}` describes a single camera. At most 6 patterns are tried per
test, hinted ones first.

## Option 2: a plugin (code)

Create `backend/app/adapters/vendors/<name>/adapter.py` (with an `__init__.py`). Any non-abstract
`DeviceAdapter` subclass in that package is loaded at start-up. Out-of-tree packages can instead
declare an entry point in the group `cctv.adapters`.

```python
from app.adapters.base import Capability, Channel, DeviceAdapter, ProbeResult, Secret, StreamInfo, Target


class VendorXAdapter(DeviceAdapter):
    id = "vendor_x"
    priority = 40                    # lower is tried first (onvif 10, rtsp 20, patterns 30)
    protocols = ("http_api",)

    async def can_handle(self, target: Target) -> bool:
        return 8000 in target.extra.get("open_ports", [])

    async def probe(self, target: Target, secret: Secret) -> ProbeResult:
        # Talk to target.host (already validated and pinned to an IP). One authenticated attempt only.
        streams = [StreamInfo("main", "rtsp://{host}:554/vendorx/1/main", codec="h264")]
        return ProbeResult(True, "OK", "Vendor X API", Capability("http_api", streams))

    async def list_channels(self, target: Target, secret: Secret) -> list[Channel]:
        return [Channel(1, "Channel 1", [StreamInfo("main", "rtsp://{host}:554/vendorx/1/main", "h264")], online=True)]
```

Rules

- Return streams as credential-free templates with a `{host}` placeholder. Do not return a host the
  device reports: the platform always connects to the validated target.
- Use the reason codes from `ProbeResult`. Return `AUTH_FAILED` immediately when credentials are
  rejected and do not retry; return `VENDOR_AUTH_REQUIRED` (and set
  `requires_vendor_authorization = True`) when a vendor account/API authorization is missing.
- Data needed again in `list_channels` goes in `ProbeResult.evidence["target_extra"]`; it is merged
  into `target.extra`.
- Use timeouts on every I/O call, `follow_redirects=False`, and never log `secret`.
- Never bypass device authentication, region locks or lockout protections.
- Optional capabilities: implement `snapshot(target, secret, channel_no) -> bytes` to serve
  `GET /cameras/{id}/snapshot`, and `ptz_service(target, secret, channel_no) -> dict | None` plus
  `ptz(target, secret, service, pan, tilt, zoom)` to move cameras through the vendor's API instead of ONVIF.
  Raise `app.adapters.base.AdapterError(reason_code, message)` on failure. `vendors/accuvision/adapter.py` is
  a complete example (HTTP API for identity, names, PTZ and pictures; RTSP or ONVIF for the video).

`backend/tests/test_adapters.py::test_new_vendor_plugin_needs_no_core_changes` shows a complete mock
adapter being selected by detection through the registry alone.
