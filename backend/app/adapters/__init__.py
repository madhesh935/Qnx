from __future__ import annotations

from .arduino_adapter import ArduinoAdapter
from .base_adapter import DeviceAdapter
from .esp32_adapter import Esp32Adapter
from .linux_sbc import LinuxSbcAdapter
from .qnx_adapter import QnxAdapter
from .raspberry_pi import RaspberryPiAdapter

MCU_ESP = {"esp32", "esp32_s3", "esp8266"}
MCU_ARD = {"arduino_uno", "arduino_mega", "stm32", "rpi_pico", "rp2350"}


def adapter_for(board_id: str | None, target_type: str | None = None) -> DeviceAdapter:
    """Pick the adapter from the board identity; QNX target types win over a generic Linux guess."""
    if (target_type or "").startswith("qnx") or board_id == "qnx8":
        return QnxAdapter("qnx8")
    if board_id and board_id.startswith("rpi") and board_id not in ("rpi_pico",):
        return RaspberryPiAdapter(board_id)
    if board_id in MCU_ESP:
        return Esp32Adapter(board_id)
    if board_id in MCU_ARD:
        return ArduinoAdapter(board_id)
    return LinuxSbcAdapter(board_id or "linux_sbc")
