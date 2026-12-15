"""ADC readings from IIO devices that are ACTUALLY present (external ADC chips, or native ADCs such as the BeagleBone's).
Raspberry Pi has no native general-purpose ADC; nothing is ever reported for it unless an IIO device exists."""
from __future__ import annotations

from typing import Any

from ..remote_access.ssh_manager import ssh


def read_all(target_id: int, root: str = "/sys/bus/iio/devices") -> dict[str, Any]:
    r = ssh.exec(target_id, f"for d in {root}/iio:device*; do [ -d \"$d\" ] || continue; echo \"DEV $(basename $d) name=$(cat $d/name 2>/dev/null)\"; "
                            f"for c in $d/in_voltage*_raw; do [ -f \"$c\" ] || continue; n=$(basename $c _raw); echo \"  CH $n raw=$(cat $c 2>/dev/null) scale=$(cat $d/${{n}}_scale 2>/dev/null || cat $d/in_voltage_scale 2>/dev/null)\"; done; done", timeout=15)
    devs, cur = [], None
    for ln in r["stdout"].splitlines():
        if ln.startswith("DEV "):
            parts = ln.split(" ", 2)
            cur = {"device": parts[1], "name": parts[2].replace("name=", "") if len(parts) > 2 else None, "channels": []}
            devs.append(cur)
        elif ln.strip().startswith("CH ") and cur:
            p = ln.split()
            raw = next((x[4:] for x in p if x.startswith("raw=")), "")
            scale = next((x[6:] for x in p if x.startswith("scale=")), "")
            try:
                rv, sv = float(raw), float(scale)
                volts = rv * sv / 1000.0  # IIO voltage scale is in millivolts per LSB
            except ValueError:
                rv, volts = None, None
            cur["channels"].append({"channel": p[1], "raw": rv, "scale_mv_per_lsb": scale or None, "volts": volts})
    return {"devices": devs, "present": bool(devs), "note": None if devs else
            "No IIO ADC devices found. Raspberry Pi boards have no native general-purpose ADC inputs: attach an external ADC (e.g. ADS1115 over I2C, MCP3008 over SPI) and enable its kernel driver/overlay so it appears under /sys/bus/iio."}


def overview(target_id: int) -> dict[str, Any]:
    from . import i2c_manager, spi_manager, uart_manager
    return {"uart": uart_manager.list_ports(target_id), "i2c": i2c_manager.list_buses(target_id), "spi": spi_manager.list_devices(target_id), "adc": read_all(target_id)}
