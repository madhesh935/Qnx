"""GPIO control for Raspberry Pi OS (pinctrl / raspi-gpio / libgpiod) with board-aware backend selection and pin safety.

Raspberry Pi 5 uses the RP1 I/O chip: RPi.GPIO and raspi-gpio do not work there, so for a Pi 5 only `pinctrl` and libgpiod are ever
selected. Power/ground/ID-EEPROM pins can never be configured. Changing an output needs explicit confirmation."""
from __future__ import annotations

import re
import shlex
from typing import Any

from ..remote_access.ssh_manager import ssh
from ..utils import audit

# physical pin -> (label, bcm gpio | None, kind, alternate functions [typical, verify with pinctrl])
H = {
    1: ("3V3", None, "power", []), 2: ("5V", None, "power", []), 3: ("GPIO2", 2, "gpio", ["I2C1 SDA"]), 4: ("5V", None, "power", []), 5: ("GPIO3", 3, "gpio", ["I2C1 SCL"]),
    6: ("GND", None, "ground", []), 7: ("GPIO4", 4, "gpio", ["GPCLK0"]), 8: ("GPIO14", 14, "gpio", ["UART0 TXD"]), 9: ("GND", None, "ground", []), 10: ("GPIO15", 15, "gpio", ["UART0 RXD"]),
    11: ("GPIO17", 17, "gpio", ["SPI1 CE1"]), 12: ("GPIO18", 18, "gpio", ["PWM0 (ch2)", "PCM CLK", "SPI1 CE0"]), 13: ("GPIO27", 27, "gpio", []), 14: ("GND", None, "ground", []),
    15: ("GPIO22", 22, "gpio", []), 16: ("GPIO23", 23, "gpio", []), 17: ("3V3", None, "power", []), 18: ("GPIO24", 24, "gpio", []), 19: ("GPIO10", 10, "gpio", ["SPI0 MOSI"]),
    20: ("GND", None, "ground", []), 21: ("GPIO9", 9, "gpio", ["SPI0 MISO"]), 22: ("GPIO25", 25, "gpio", []), 23: ("GPIO11", 11, "gpio", ["SPI0 SCLK"]), 24: ("GPIO8", 8, "gpio", ["SPI0 CE0"]),
    25: ("GND", None, "ground", []), 26: ("GPIO7", 7, "gpio", ["SPI0 CE1"]), 27: ("ID_SD", 0, "reserved", ["I2C0 SDA - HAT ID EEPROM"]), 28: ("ID_SC", 1, "reserved", ["I2C0 SCL - HAT ID EEPROM"]),
    29: ("GPIO5", 5, "gpio", ["GPCLK1"]), 30: ("GND", None, "ground", []), 31: ("GPIO6", 6, "gpio", ["GPCLK2"]), 32: ("GPIO12", 12, "gpio", ["PWM0 (ch0)"]), 33: ("GPIO13", 13, "gpio", ["PWM0 (ch1)"]),
    34: ("GND", None, "ground", []), 35: ("GPIO19", 19, "gpio", ["PWM0 (ch1)", "SPI1 MISO", "PCM FS"]), 36: ("GPIO16", 16, "gpio", ["SPI1 CE2"]), 37: ("GPIO26", 26, "gpio", []),
    38: ("GPIO20", 20, "gpio", ["SPI1 MOSI", "PCM DIN"]), 39: ("GND", None, "ground", []), 40: ("GPIO21", 21, "gpio", ["SPI1 SCLK", "PCM DOUT"]),
}
HEADER = [{"pin": p, "label": v[0], "gpio": v[1], "kind": v[2], "alt": v[3], "configurable": v[2] == "gpio"} for p, v in sorted(H.items())]
GPIO_OK = {h["gpio"] for h in HEADER if h["configurable"]}


class GpioError(Exception):
    def __init__(self, status: int, msg: str):
        super().__init__(msg)
        self.status, self.msg = status, msg


def header(board_id: str | None) -> dict[str, Any]:
    if board_id in ("rpi5", "rpi4", "rpi3", "rpi_zero"):
        return {"board": board_id, "pins": HEADER, "note": "Standard 40-pin header (BCM numbering). Alternate functions are the typical ones; the live function is read from the device."}
    if board_id == "jetson":
        return {"board": board_id, "pins": HEADER, "note": "Jetson dev kits use a Raspberry Pi compatible 40-pin layout, but GPIO numbering differs and is not mapped by PocketLink: live control is disabled."}
    return {"board": board_id, "pins": [], "note": "No header map for this board."}


def detect(target_id: int) -> dict[str, Any]:
    r = ssh.exec(target_id, "tr -d '\\000' </proc/device-tree/model 2>/dev/null; echo '##'; for t in pinctrl raspi-gpio gpioget gpioset gpioinfo gpiodetect; do p=$(command -v $t 2>/dev/null) && echo \"$t=$p\"; done; "
                            "gpioget --version 2>&1 | head -1; echo '##CHIPS'; gpiodetect 2>/dev/null", timeout=15)
    parts = r["stdout"].split("##")
    model = parts[0].strip()
    tools = dict(x.split("=", 1) for x in (parts[1] if len(parts) > 1 else "").splitlines() if "=" in x)
    pi5 = bool(re.search(r"Raspberry Pi 5", model))
    avail: list[str] = []
    if "pinctrl" in tools:
        avail.append("pinctrl")
    if "raspi-gpio" in tools and not pi5:
        avail.append("raspi-gpio")
    if "gpioget" in tools:
        avail.append("libgpiod")
    backend = avail[0] if avail else None
    notes = []
    if pi5:
        notes.append("Raspberry Pi 5 detected: RPi.GPIO/raspi-gpio are NOT used (they do not support the RP1 chip). Backend is pinctrl or libgpiod.")
        if "raspi-gpio" in tools:
            notes.append("raspi-gpio is installed but ignored on Pi 5.")
    if not backend:
        notes.append("No GPIO tool found. On Raspberry Pi OS install 'pinctrl' (part of raspi-utils) or libgpiod ('sudo apt install gpiod').")
    return {"model": model or None, "is_pi5": pi5, "tools": tools, "available_backends": avail, "backend": backend, "writable": backend in ("pinctrl", "raspi-gpio"),
            "notes": notes + (["libgpiod CLI cannot hold an output level after the command exits; only reading is offered with that backend."] if backend == "libgpiod" else [])}


def _check_pin(gpio: int) -> None:
    if gpio not in GPIO_OK:
        kind = next((h["kind"] for h in HEADER if h["gpio"] == gpio), None)
        raise GpioError(400, f"GPIO{gpio} cannot be configured" + (f": it is a {kind} pin" if kind else " (not a general-purpose header pin)"))


def _parse_get(backend: str, gpio: int, text: str) -> dict[str, Any]:
    t = text.strip()
    if backend == "pinctrl":  # "17: op dh pd | hi // GPIO17 = output"
        m = re.search(rf"^\s*{gpio}:\s+(\S+)\s+(?:(\S+)\s+)?(?:(\S+)\s+)?\|\s*(hi|lo)", t, re.M)
        if m:
            func = m.group(1)
            pull = next((x for x in (m.group(2), m.group(3)) if x in ("pu", "pd", "pn")), None)
            return {"gpio": gpio, "function": func, "mode": "output" if func == "op" else "input" if func == "ip" else f"alt({func})", "level": 1 if m.group(4) == "hi" else 0, "pull": pull, "raw": t}
    if backend == "raspi-gpio":  # "GPIO 17: level=1 fsel=0 func=INPUT pull=DOWN"
        m = re.search(r"level=(\d)\s+fsel=\d+\s+func=(\S+)(?:\s+pull=(\S+))?", t)
        if m:
            return {"gpio": gpio, "function": m.group(2).lower(), "mode": "output" if m.group(2) == "OUTPUT" else "input" if m.group(2) == "INPUT" else f"alt({m.group(2)})", "level": int(m.group(1)), "pull": (m.group(3) or "").lower() or None, "raw": t}
    if backend == "libgpiod":
        m = re.search(r"(?:=|^)\s*(active|inactive|1|0)\s*$", t, re.M)
        if m:
            return {"gpio": gpio, "function": None, "mode": "unknown (libgpiod read)", "level": 1 if m.group(1) in ("active", "1") else 0, "pull": None, "raw": t}
    return {"gpio": gpio, "function": None, "mode": "unknown", "level": None, "pull": None, "raw": t, "parse_error": True}


def _cmd_get(backend: str, gpio: int, chip: str = "gpiochip0") -> str:
    return {"pinctrl": f"pinctrl get {gpio}", "raspi-gpio": f"raspi-gpio get {gpio}", "libgpiod": f"gpioget --chip {shlex.quote(chip)} {gpio}"}[backend]


def read_pin(target_id: int, backend: str, gpio: int) -> dict[str, Any]:
    _check_pin(gpio)
    r = ssh.exec(target_id, _cmd_get(backend, gpio), timeout=10)
    if r["exit_code"] != 0:
        raise GpioError(502, f"{backend} failed: {(r['stderr'] or r['stdout']).strip()[:200]}")
    return _parse_get(backend, gpio, r["stdout"])


def read_all(target_id: int, backend: str) -> dict[int, dict[str, Any]]:
    """Read every configurable header GPIO in one round trip (used for live monitoring)."""
    if backend == "libgpiod":
        cmds = "; ".join(f"echo '##{g}'; gpioget --chip gpiochip0 {g} 2>&1" for g in sorted(GPIO_OK))
    else:
        cmds = "; ".join(f"echo '##{g}'; {_cmd_get(backend, g)} 2>&1" for g in sorted(GPIO_OK))
    r = ssh.exec(target_id, cmds, timeout=20)
    out = {}
    for blk in r["stdout"].split("##")[1:]:
        g, _, body = blk.partition("\n")
        if g.strip().isdigit():
            out[int(g)] = _parse_get(backend, int(g), body)
    return out


def set_mode(target_id: int, backend: str, gpio: int, mode: str, pull: str | None, level: int | None, confirm_external: bool, target_name: str = "") -> dict[str, Any]:
    _check_pin(gpio)
    if backend not in ("pinctrl", "raspi-gpio"):
        raise GpioError(409, f"backend '{backend}' cannot change pin state (read-only). Install pinctrl (Raspberry Pi OS) for control.")
    if mode not in ("input", "output"):
        raise GpioError(400, "mode must be input or output")
    if pull not in (None, "up", "down", "none"):
        raise GpioError(400, "pull must be up, down or none")
    if mode == "output":
        if level not in (0, 1):
            raise GpioError(400, "output level must be 0 or 1")
        if not confirm_external:
            raise GpioError(428, "Driving an output can energise external equipment. Confirm that nothing connected to this pin can be damaged or harmed.")
    pulls = {"up": "pu", "down": "pd", "none": "pn"}
    if backend == "pinctrl":
        cmd = f"pinctrl set {gpio} op {'dh' if level else 'dl'}" if mode == "output" else f"pinctrl set {gpio} ip {pulls.get(pull or 'none')}"
    else:
        cmd = f"raspi-gpio set {gpio} op {'dh' if level else 'dl'}" if mode == "output" else f"raspi-gpio set {gpio} ip {pulls.get(pull or 'none')}"
    r = ssh.exec(target_id, cmd, timeout=10)
    audit.log("gpio.set", target_name, gpio=gpio, mode=mode, level=level, ok=r["exit_code"] == 0)
    if r["exit_code"] != 0:
        raise GpioError(502, f"{cmd.split()[0]} failed: {(r['stderr'] or r['stdout']).strip()[:200]}")
    return {"command": cmd, "readback": read_pin(target_id, backend, gpio)}


def test_pin(target_id: int, backend: str, gpio: int, confirm_external: bool, target_name: str = "") -> dict[str, Any]:
    """Basic routine: remember state, drive high, read, drive low, read, restore. Requires output confirmation."""
    if not confirm_external:
        raise GpioError(428, "The test drives the pin high and low. Confirm nothing connected can be damaged.")
    before = read_pin(target_id, backend, gpio)
    steps = []
    try:
        for lvl in (1, 0):
            set_mode(target_id, backend, gpio, "output", None, lvl, True, target_name)
            rb = read_pin(target_id, backend, gpio)
            steps.append({"drive": lvl, "readback_level": rb["level"], "ok": rb["level"] == lvl})
    finally:
        if before["mode"] == "input":
            set_mode(target_id, backend, gpio, "input", before.get("pull") and {"pu": "up", "pd": "down"}.get(before["pull"]), None, False, target_name)
        elif before["mode"] == "output":
            set_mode(target_id, backend, gpio, "output", None, before["level"] or 0, True, target_name)
    return {"gpio": gpio, "before": before, "steps": steps, "passed": all(s["ok"] for s in steps),
            "note": "Readback of a driven output only confirms the pin register/level, not that external hardware responded."}
