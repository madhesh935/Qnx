"""Flash a successful Arduino / ESP-IDF build to a USB-serial board and capture what the board itself prints afterwards.

Safety: flashing overwrites the firmware on the board, so the caller must pass confirm=True. The port must be one the OS
currently reports (PySerial), and the build must have been produced by the arduino or esp32 toolchain and have succeeded.
Everything recorded here is device-generated; nothing is simulated."""
from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any

from ..database import db
from ..toolchains import REGISTRY
from ..utils import audit, events
from . import devices
from . import workspace as ws
from .deploy import Steps


class FlashError(Exception):
    def __init__(self, status: int, msg: str):
        super().__init__(msg)
        self.status, self.msg = status, msg


FLASHABLE = ("arduino", "esp32")


def start(build_id: int, port: str, baud: int, read_s: float, confirm: bool) -> dict:
    b = db.get_record(build_id, "build")
    if not b:
        raise FlashError(404, "build not found")
    d = b["data"]
    if b["status"] != "success":
        raise FlashError(409, "that build did not succeed; nothing to flash")
    if d.get("toolchain") not in FLASHABLE:
        raise FlashError(409, f"build used toolchain '{d.get('toolchain')}'. Only Arduino CLI and ESP-IDF builds can be flashed to a USB board "
                              "(QNX builds are deployed to a QNX target instead).")
    if not confirm:
        raise FlashError(428, "Flashing overwrites the program currently on the board. Confirm to continue.")
    known = {p["port"] for p in devices.list_serial(probe=False)}
    if port not in known:
        raise FlashError(409, f"{port} is not a serial port the system currently reports ({', '.join(sorted(known)) or 'none'}). Reconnect the board and rescan.")
    if baud not in (1200, 2400, 4800, 9600, 19200, 38400, 57600, 74880, 115200, 230400, 460800, 921600):
        raise FlashError(400, "unsupported baud rate")
    read_s = max(0.0, min(float(read_s), 30.0))
    project = ws.get_project(b["project_id"]) if b.get("project_id") else None
    if not project:
        raise FlashError(404, "the build's project no longer exists")
    manifest = ws.read_manifest(project)
    if d["toolchain"] == "arduino" and not manifest.get("fqbn"):
        raise FlashError(409, "the project manifest has no FQBN (e.g. arduino:avr:uno)")
    rec = db.add_record("flash", {"build_id": build_id, "port": port, "baud": baud, "read_s": read_s, "toolchain": d["toolchain"], "fqbn": manifest.get("fqbn"),
                                  "steps": [], "output": [], "serial": []}, project_id=b["project_id"], status="running", provenance="pending")
    threading.Thread(target=_job, args=(rec["id"], d["toolchain"], ws.project_dir(project), manifest.get("fqbn"), port, baud, read_s), daemon=True).start()
    audit.log("flash.start", port, build_id=build_id, toolchain=d["toolchain"], fqbn=manifest.get("fqbn"))
    return rec


def _job(rid: int, toolchain: str, pdir: Path, fqbn: str | None, port: str, baud: int, read_s: float) -> None:
    steps = Steps("flash", rid)
    base = db.get_record(rid)["data"]
    lines: list[str] = []
    serial_lines: list[dict[str, Any]] = []
    status, prov, err = "failed", "none", None
    try:
        steps.add("upload to board", "running", f"{toolchain} -> {port}")

        def on_line(_s: str, line: str) -> None:
            lines.append(line)
            events.publish("flash.line", id=rid, line=line)

        tc = REGISTRY[toolchain]
        res: dict[str, Any] = {}
        for attempt in range(1, 4):
            res = tc.deploy(pdir, port, fqbn, on_line=on_line) if toolchain == "arduino" else tc.deploy(pdir, port, on_line=on_line)
            tail = " ".join(res.get("output") or lines[-6:]).lower()
            busy = any(m in tail for m in ("unable to open port", "access is denied", "could not open port", "permission denied", "resource busy"))
            if res.get("success") or not busy or attempt == 3:
                break
            # The port can be held for a moment by another program (a status probe, a serial monitor closing): wait and try again.
            steps.add("upload to board", "running", f"port {port} busy, retrying ({attempt}/2)")
            time.sleep(2.0)
        if res.get("success"):
            steps.add("upload to board", "ok", f"exit {res.get('exit_code')}")
            status, prov = "success", "usb-device"
        else:
            err = "; ".join(res.get("errors") or []) or f"upload failed (exit {res.get('exit_code')})"
            steps.add("upload to board", "failed", err)
            lines = lines or list(res.get("output") or [])
        if res.get("success") and read_s > 0:
            steps.add("read serial from board", "running", f"{port} @ {baud} baud for {read_s:g} s")
            try:
                import serial
                time.sleep(2.0)  # the board resets after the upload / when the port opens
                with serial.Serial(port, baud, timeout=0.5) as ser:
                    t0 = time.monotonic()
                    while time.monotonic() - t0 < read_s:
                        raw = ser.readline()
                        if raw:
                            item = {"t": round(time.monotonic() - t0, 2), "text": raw.decode("utf-8", "replace").rstrip("\r\n")}
                            serial_lines.append(item)
                            events.publish("flash.serial", id=rid, **item)
                steps.add("read serial from board", "ok", f"{len(serial_lines)} line(s) received" if serial_lines else
                          "no serial output (the firmware may not print, or the baud rate differs)")
            except Exception as e:  # noqa: BLE001 - port busy, unplugged, permissions
                steps.add("read serial from board", "failed", f"{type(e).__name__}: {e}")
    except Exception as e:  # noqa: BLE001
        err = f"{type(e).__name__}: {e}"
        steps.add("flash", "failed", err)
    data = {**base, "steps": steps.items, "output": lines[-300:], "serial": serial_lines, "error": err,
            "label": "Flashed to and read from a real USB board" if status == "success" else None}
    db.update_record(rid, data=data, status=status, provenance=prov)
    audit.log("flash.done", port, ok=status == "success")
    events.publish("flash.done", id=rid, status=status, provenance=prov)
