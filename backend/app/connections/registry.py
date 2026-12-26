"""Adapter plugin registry. Core code only knows the DeviceAdapter interface."""
from __future__ import annotations

import importlib
import inspect
import logging
import pkgutil
from importlib.metadata import entry_points

from app.adapters.base import PASSWORD, USERNAME, DeviceAdapter, form_field

log = logging.getLogger(__name__)
ENTRY_POINT_GROUP = "cctv.adapters"

# Standard ways to connect a camera that need something this installation does not have.
# An adapter registered under the same id replaces the entry.
NOT_INSTALLED = (
    {"id": "cloud", "label": "Vendor cloud / P2P",
     "description": "Hik-Connect, EZVIZ, Tapo, Imou and similar, by serial number. Needs the vendor's developer "
                    "authorization and a cloud adapter."},
    {"id": "sdk", "label": "Vendor SDK (private protocol)",
     "description": "Private-protocol ports such as 8000, 37777 or 34567. Needs the vendor's licensed SDK and an SDK adapter."},
    {"id": "gb28181", "label": "GB/T 28181 (SIP)",
     "description": "The device registers to a SIP server. Needs a SIP signalling service."},
)


class AdapterRegistry:
    def __init__(self) -> None:
        self._adapters: dict[str, DeviceAdapter] = {}

    def register(self, adapter: DeviceAdapter) -> None:
        self._adapters[adapter.id] = adapter

    def unregister(self, adapter_id: str) -> None:
        self._adapters.pop(adapter_id, None)

    def get(self, adapter_id: str) -> DeviceAdapter | None:
        return self._adapters.get(adapter_id)

    def ordered(self) -> list[DeviceAdapter]:
        return sorted(self._adapters.values(), key=lambda a: a.priority)

    def methods(self) -> list[dict]:
        """Connection methods for the Add Device wizard: auto-detect, every adapter that carries a
        label, then the industry methods no installed adapter covers (shown as not available)."""
        out = [{"id": "auto", "label": "Auto-detect", "available": True, "protocols": [], "test": True,
                "fields": [form_field("host", "IP address or hostname", placeholder="192.168.1.50"),
                           form_field("port", "Port (optional)", "number", "auto-detect (554, 8554, 80, 8000…)"),
                           USERNAME, PASSWORD,
                           form_field("vendor_hint", "Brand (optional)", "brand", "Hikvision, Dahua, Tapo…"),
                           form_field("rtsp_path", "RTSP path or full RTSP URL (optional)",
                                 placeholder="/stream1  or  rtsp://host:554/path", camera_only=True)],
                "description": "The server tries ONVIF, a direct RTSP stream and the known brand stream patterns in turn. "
                               "Pick a brand to have its pattern tried first."}]
        out += [{"id": a.id, "label": a.label, "available": True, "protocols": list(a.protocols),
                 "fields": list(a.fields), "description": a.description, "test": a.tests_connection}
                for a in self.ordered() if a.label]
        out += [{**m, "available": False, "protocols": [], "fields": [], "test": True}
                for m in NOT_INSTALLED if m["id"] not in self._adapters]
        return out

    def autoload(self) -> None:
        """Load every adapter under app.adapters.* plus any 'cctv.adapters' entry points."""
        import app.adapters as pkg

        for module_info in pkgutil.walk_packages(pkg.__path__, pkg.__name__ + "."):
            try:
                module = importlib.import_module(module_info.name)
            except Exception:  # a broken plugin must not stop the platform
                log.exception("Failed to import adapter module %s", module_info.name)
                continue
            for obj in vars(module).values():
                if (inspect.isclass(obj) and issubclass(obj, DeviceAdapter) and not inspect.isabstract(obj)
                        and obj.__module__ == module.__name__ and obj.id):
                    self.register(obj())
        for ep in entry_points(group=ENTRY_POINT_GROUP):
            try:
                self.register(ep.load()())
            except Exception:
                log.exception("Failed to load adapter entry point %s", ep.name)
        log.info("Adapters loaded: %s", ", ".join(a.id for a in self.ordered()))


registry = AdapterRegistry()
