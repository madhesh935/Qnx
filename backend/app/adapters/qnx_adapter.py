from __future__ import annotations

from typing import Any

from .base_adapter import DeviceAdapter


class QnxAdapter(DeviceAdapter):
    id = "qnx"
    monitor_platform = "qnx"

    def describe(self) -> dict[str, Any]:
        e = self.entry or {}
        return {"adapter": self.id, "board": e.get("name", "QNX target"), "connections": e.get("connections"), "features": e.get("features"),
                "notes": ["Terminal and files need sshd / an sftp-server in the QNX image.", "No graphical desktop is assumed.", "Monitoring uses pidin/df/uname (parsing unverified on hardware)."]}

    def actions(self, runtime: dict | None = None) -> list[str]:
        base = ["terminal", "files", "workspace", "compile", "deploy", "monitor", "diagnostics", "disconnect"]
        return base + (["reboot"] if self.reboot_command() else [])

    def reboot_command(self) -> str:
        return "shutdown -b"       # QNX shutdown utility; UNVERIFIED on a real target

    def shutdown_command(self) -> str | None:
        return None                 # no portable QNX poweroff invocation is assumed
