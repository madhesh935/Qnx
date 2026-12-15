"""Device capability matrix (static reference) + board identification helpers.

VID/PID identifies a USB bridge chip, bootloader or gadget driver - never a unique board. Results are 'probable' and
must be confirmed by the user (existing ConfirmedDevice flow) or by runtime probes (SSH: /proc/device-tree/model, uname).
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from typing import Any

from ..config import PROFILES_DIR


@lru_cache(maxsize=1)
def matrix() -> dict[str, Any]:
    return json.loads((PROFILES_DIR / "device_matrix.json").read_text())


def reload() -> None:
    matrix.cache_clear()


def devices() -> list[dict]:
    return matrix()["devices"]


def get(board_id: str | None) -> dict | None:
    return next((d for d in devices() if d["id"] == board_id), None) if board_id else None


def probable_boards(vid: str | None, pid: str | None) -> list[dict]:
    """vid/pid are lowercase 4-hex strings without 0x."""
    if not vid:
        return []
    out = []
    for d in devices():
        for u in d["usb_ids"]:
            if u["vid"] == vid and (u["pid"] is None or u["pid"] == pid):
                out.append({"board_id": d["id"], "label": d["name"], "confidence": "low", "basis": f"USB {vid}:{pid} = {u['note']}"})
    for g in matrix()["generic_usb_ids"]:
        if g["vid"] == vid and (g["pid"] is None or g["pid"] == pid):
            out.append({"board_id": None, "label": g["note"], "confidence": "low", "basis": f"USB {vid}:{pid}"})
    return out


def identify_from_runtime(model: str | None, uname_m: str | None = None, os_release: str | None = None) -> dict | None:
    """Identify an SSH-reachable board from facts the device reports about itself (much stronger than VID/PID)."""
    m = (model or "").replace("\x00", "").strip()
    pairs = [(r"Raspberry Pi 5", "rpi5"), (r"Raspberry Pi 4|Raspberry Pi 400|Compute Module 4", "rpi4"), (r"Raspberry Pi 3", "rpi3"),
             (r"Raspberry Pi Zero", "rpi_zero"), (r"BeagleBone Black", "beaglebone_black"), (r"NVIDIA Jetson|Jetson|NVIDIA .*Orin|NVIDIA .*Xavier", "jetson")]
    for rx, bid in pairs:
        if re.search(rx, m, re.I):
            return {"board_id": bid, "model": m, "basis": "device-tree model reported by the device"}
    if os_release and re.search(r"\bQNX\b", os_release):
        return {"board_id": "qnx8", "model": m or None, "basis": "OS reports QNX"}
    if m:
        return {"board_id": "linux_sbc", "model": m, "basis": "device-tree model (unrecognised board)"}
    return None


def usable_actions(board_id: str | None, runtime: dict | None = None) -> list[str]:
    """Quick actions that make sense for a device. Only actions the matrix/runtime say are *possible* are returned."""
    d = get(board_id)
    runtime = runtime or {}
    acts: list[str] = []
    if not d:
        return ["terminal"] if runtime.get("ssh") else []
    c, f = d["connections"], d["features"]
    ok = lambda s: s["status"] in ("supported", "supported_with_setup", "unknown")
    if ok(c["ssh"]) and d["category"] != "mcu":
        acts += ["terminal"]
        if ok(c["sftp"]):
            acts += ["files", "workspace", "deploy"]
        if d["category"] == "sbc" and ok(c["vnc_desktop"]):
            acts.append("desktop")
        if ok(f["hardware_monitor"]):
            acts.append("monitor")
        if f.get("gpio_backends"):
            acts += ["gpio", "peripherals"]
        if f.get("package_manager"):
            acts.append("packages")
        acts += ["diagnostics", "reboot", "shutdown"]
        if d["id"].startswith("rpi"):
            acts.append("pi_connect")
        if d["toolchain"] and "qnx" in (d["toolchain"] or ""):
            acts.append("compile")
    else:
        if ok(c["usb_serial"]) or ok(c["uart_console"]):
            acts += ["serial", "workspace", "compile", "deploy"]
    acts.append("disconnect")
    # runtime refinements: do not offer what the probe proved absent
    if runtime.get("graphical") is False and "desktop" in acts:
        acts.remove("desktop")
    return list(dict.fromkeys(acts))
