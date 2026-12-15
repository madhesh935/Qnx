"""Device adapter interface: everything board-specific (what is possible, how to monitor, power control) lives behind it."""
from __future__ import annotations

import abc
from typing import Any

from ..devices import capability_detector as caps


class DeviceAdapter(abc.ABC):
    id = "base"
    transport = "ssh"          # ssh | serial
    monitor_platform = "linux"  # system_monitor flavour

    def __init__(self, board_id: str | None) -> None:
        self.board_id = board_id
        self.entry = caps.get(board_id)

    @abc.abstractmethod
    def describe(self) -> dict[str, Any]:
        """Static description (from the capability matrix) - what the board is *documented* to support."""

    def actions(self, runtime: dict | None = None) -> list[str]:
        return caps.usable_actions(self.board_id, runtime)

    def reboot_command(self) -> str | None:
        return None

    def shutdown_command(self) -> str | None:
        return None

    def supports(self, feature: str) -> bool:
        return feature in self.actions()
