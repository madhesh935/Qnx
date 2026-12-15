from __future__ import annotations

from typing import Any

from .base_adapter import DeviceAdapter


class RaspberryPiAdapter(DeviceAdapter):
    id = "raspberry_pi"

    def describe(self) -> dict[str, Any]:
        e = self.entry or {}
        notes = []
        if self.board_id == "rpi5":
            notes.append("GPIO via pinctrl/libgpiod only (RP1); RPi.GPIO and raspi-gpio are unsupported.")
            notes.append("USB-C is power-only: no USB gadget networking.")
        return {"adapter": self.id, "board": e.get("name"), "connections": e.get("connections"), "features": e.get("features"), "notes": notes}

    def reboot_command(self) -> str:
        return "reboot"

    def shutdown_command(self) -> str:
        return "shutdown -h now"
