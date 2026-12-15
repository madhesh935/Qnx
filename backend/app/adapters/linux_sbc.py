from __future__ import annotations

from typing import Any

from .base_adapter import DeviceAdapter


class LinuxSbcAdapter(DeviceAdapter):
    id = "linux_sbc"

    def describe(self) -> dict[str, Any]:
        e = self.entry or {}
        return {"adapter": self.id, "board": e.get("name", "Linux device"), "connections": e.get("connections"), "features": e.get("features"),
                "notes": ["Generic Linux: capabilities are discovered at runtime (SSH); nothing board-specific is assumed."]}

    def reboot_command(self) -> str:
        return "reboot"

    def shutdown_command(self) -> str:
        return "shutdown -h now"
