from __future__ import annotations

from typing import Any

from .base_adapter import DeviceAdapter


class ArduinoAdapter(DeviceAdapter):
    id = "arduino"
    transport = "serial"

    def describe(self) -> dict[str, Any]:
        e = self.entry or {}
        return {"adapter": self.id, "board": e.get("name", "Arduino-class board"), "connections": e.get("connections"), "features": e.get("features"),
                "notes": ["Serial console and upload through arduino-cli only."]}

    def actions(self, runtime: dict | None = None) -> list[str]:
        return ["serial", "workspace", "compile", "deploy", "diagnostics", "disconnect"]
