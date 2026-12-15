"""I2C diagnostics via i2c-tools (i2cdetect / i2cget). Scanning and register reads are explicit, confirmed actions."""
from __future__ import annotations

import re
from typing import Any

from ..remote_access.ssh_manager import ssh
from ..utils import audit


class I2cError(Exception):
    def __init__(self, status: int, msg: str):
        super().__init__(msg)
        self.status, self.msg = status, msg


def list_buses(target_id: int) -> dict[str, Any]:
    r = ssh.exec(target_id, "ls /dev/i2c-* 2>/dev/null; echo '##TOOLS'; for t in i2cdetect i2cget i2cset; do command -v $t; done; echo '##CFG'; grep -hE '^\\s*(dtparam=i2c|dtoverlay=i2c)' /boot/firmware/config.txt /boot/config.txt 2>/dev/null; "
                            "echo '##LIST'; i2cdetect -l 2>/dev/null", timeout=10)
    p = r["stdout"].split("##")
    buses = [int(m.group(1)) for x in p[0].split() for m in [re.match(r"/dev/i2c-(\d+)$", x)] if m]
    tools = [x for x in (p[1].splitlines()[1:] if len(p) > 1 else []) if x.strip()]
    return {"buses": buses, "i2c_tools_installed": any("i2cdetect" in t for t in tools), "config_lines": [x for x in (p[2].splitlines()[1:] if len(p) > 2 else []) if x.strip()],
            "adapters": [x for x in (p[3].splitlines()[1:] if len(p) > 3 else []) if x.strip()],
            "note": None if buses else "No /dev/i2c-* nodes: enable I2C (raspi-config > Interface Options > I2C, or 'dtparam=i2c_arm=on') and load i2c-dev."}


def scan(target_id: int, bus: int, confirm: bool, target_name: str = "") -> dict[str, Any]:
    if not 0 <= bus <= 255:
        raise I2cError(400, "invalid bus")
    if not confirm:
        raise I2cError(428, "Scanning probes every address with SMBus read cycles, which can upset some devices. Confirm that it is safe for what is attached.")
    r = ssh.exec(target_id, f"i2cdetect -y -r {bus}", timeout=30)
    audit.log("i2c.scan", target_name, bus=bus, ok=r["exit_code"] == 0)
    if r["exit_code"] != 0:
        raise I2cError(502, f"i2cdetect failed: {(r['stderr'] or r['stdout']).strip()[:200]}")
    found = []
    for ln in r["stdout"].splitlines()[1:]:
        m = re.match(r"([0-7]0):\s+(.*)", ln)
        if m:
            base = int(m.group(1), 16)
            for i, tok in enumerate(m.group(2).split()):
                if re.fullmatch(r"[0-9a-f]{2}", tok):
                    found.append(f"0x{base + i:02x}")
    return {"bus": bus, "devices": found, "raw": r["stdout"]}


def read_register(target_id: int, bus: int, address: int, register: int, size: str, target_name: str = "") -> dict[str, Any]:
    if not 0x03 <= address <= 0x77:
        raise I2cError(400, "address must be 0x03..0x77")
    if not 0 <= register <= 0xFF:
        raise I2cError(400, "register must be 0..255")
    if size not in ("b", "w"):
        raise I2cError(400, "size must be b (byte) or w (word)")
    r = ssh.exec(target_id, f"i2cget -y {int(bus)} 0x{address:02x} 0x{register:02x} {size}", timeout=10)
    audit.log("i2c.read", target_name, bus=bus, address=address, register=register, ok=r["exit_code"] == 0)
    if r["exit_code"] != 0:
        return {"ok": False, "error": (r["stderr"] or r["stdout"]).strip()[:200]}
    return {"ok": True, "value": r["stdout"].strip(), "bus": bus, "address": f"0x{address:02x}", "register": f"0x{register:02x}"}
