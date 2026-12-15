"""SPI interfaces and authorised test transfers (python3-spidev on the device)."""
from __future__ import annotations

import re
from typing import Any

from ..remote_access.ssh_manager import ssh
from ..utils import audit


class SpiError(Exception):
    def __init__(self, status: int, msg: str):
        super().__init__(msg)
        self.status, self.msg = status, msg


def list_devices(target_id: int) -> dict[str, Any]:
    r = ssh.exec(target_id, "ls /dev/spidev* 2>/dev/null; echo '##CFG'; grep -hE '^\\s*(dtparam=spi|dtoverlay=spi)' /boot/firmware/config.txt /boot/config.txt 2>/dev/null; echo '##PY'; python3 -c 'import spidev; print(1)' 2>&1 | tail -1", timeout=12)
    p = r["stdout"].split("##")
    devs = [x for x in p[0].split() if re.match(r"/dev/spidev\d+\.\d+$", x)]
    py = (p[2].splitlines()[1:] or [""])[0].strip() == "1" if len(p) > 2 else False
    return {"devices": devs, "spidev_python_installed": py, "config_lines": [x for x in (p[1].splitlines()[1:] if len(p) > 1 else []) if x.strip()],
            "note": None if devs else "No /dev/spidev*: enable SPI (raspi-config > Interface Options > SPI or 'dtparam=spi=on')."}


def transfer(target_id: int, bus: int, cs: int, speed_hz: int, mode: int, tx_hex: str, confirm: bool, target_name: str = "") -> dict[str, Any]:
    if not confirm:
        raise SpiError(428, "A test transfer clocks data to whatever is attached to this chip-select. Confirm.")
    if not (0 <= bus <= 9 and 0 <= cs <= 9):
        raise SpiError(400, "invalid bus/chip-select")
    if not 1000 <= speed_hz <= 32_000_000:
        raise SpiError(400, "speed must be 1 kHz .. 32 MHz")
    if mode not in (0, 1, 2, 3):
        raise SpiError(400, "mode must be 0..3")
    if not tx_hex or len(tx_hex) % 2 or len(tx_hex) > 512 or not re.fullmatch(r"[0-9a-fA-F]+", tx_hex):
        raise SpiError(400, "tx must be 1..256 bytes of hex")
    py = f"import spidev,sys;s=spidev.SpiDev();s.open({bus},{cs});s.max_speed_hz={speed_hz};s.mode={mode};rx=s.xfer2(list(bytes.fromhex('{tx_hex}')));s.close();print(bytes(rx).hex())"
    r = ssh.exec(target_id, f'python3 -c "{py}"', timeout=15)
    audit.log("spi.transfer", target_name, bus=bus, cs=cs, tx_bytes=len(tx_hex) // 2, ok=r["exit_code"] == 0)
    if r["exit_code"] != 0:
        raise SpiError(502, (r["stderr"] or r["stdout"]).strip()[-200:] or "transfer failed")
    return {"bus": bus, "cs": cs, "speed_hz": speed_hz, "mode": mode, "tx_hex": tx_hex.lower(), "rx_hex": r["stdout"].strip()}
