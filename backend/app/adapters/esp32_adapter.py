from __future__ import annotations

from typing import Any

from .base_adapter import DeviceAdapter


class Esp32Adapter(DeviceAdapter):
    id = "esp32"
    transport = "serial"

    def describe(self) -> dict[str, Any]:
        e = self.entry or {}
        return {"adapter": self.id, "board": e.get("name", "ESP32 family"), "connections": e.get("connections"), "features": e.get("features"),
                "notes": ["Serial console and flashing (ESP-IDF idf.py / esptool) only. No SSH, no desktop, no /proc.", "USB VID/PID only identifies the bridge chip; confirm the exact module manually."]}

    def actions(self, runtime: dict | None = None) -> list[str]:
        return ["serial", "workspace", "compile", "deploy", "diagnostics", "disconnect"]
