"""Image validation, storage-device enumeration and Raspberry Pi Imager integration.

DESIGN DECISION: PocketLink does NOT write raw images to disks itself. A bug in a raw writer destroys the user's data and cannot be
tested safely without sacrificial hardware, so the flashing step is delegated to the official Raspberry Pi Imager (launched from here).
PocketLink adds what it can verify reliably: image format/size/checksum validation and a clear list of candidate removable drives
(system disks are excluded), so the user can recognise the right drive in the Imager."""
from __future__ import annotations

import gzip
import hashlib
import json
import platform
import shutil
import subprocess
from pathlib import Path
from typing import Any

IMAGER_URL = "https://www.raspberrypi.com/software/"


def validate_image(path: str, expected_sha256: str | None = None) -> dict[str, Any]:
    p = Path(path).expanduser()
    if not p.is_file():
        return {"ok": False, "error": f"file not found: {p}"}
    with open(p, "rb") as f:
        head = f.read(8)
        f.seek(510)
        mbr = f.read(2)
    kind = ("xz" if head.startswith(b"\xfd7zXZ\x00") else "gzip" if head[:2] == b"\x1f\x8b" else "zip" if head[:4] == b"PK\x03\x04" else "raw disk image (MBR)" if mbr == b"\x55\xaa" else "unknown")
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    digest = h.hexdigest()
    res: dict[str, Any] = {"ok": kind != "unknown", "path": str(p), "size_bytes": p.stat().st_size, "format": kind, "sha256": digest,
                           "note": "Compressed formats (.xz/.gz/.zip) are accepted by Raspberry Pi Imager directly." if kind in ("xz", "gzip", "zip") else None}
    if kind == "gzip":
        try:
            with gzip.open(p, "rb") as g:
                g.read(1024)
        except OSError as e:
            res.update(ok=False, error=f"gzip stream is corrupt: {e}")
    if kind == "unknown":
        res["error"] = "Not a recognised disk image (expected .img, .img.xz, .img.gz or .zip)."
    if expected_sha256:
        res["checksum_match"] = digest.lower() == expected_sha256.strip().lower()
        if not res["checksum_match"]:
            res["ok"] = False
            res["error"] = "SHA-256 does not match the expected value."
    return res


def list_disks() -> dict[str, Any]:
    sysname = platform.system()
    disks: list[dict] = []
    if sysname == "Linux" and shutil.which("lsblk"):
        try:
            data = json.loads(subprocess.run(["lsblk", "-J", "-b", "-o", "NAME,PATH,SIZE,MODEL,TRAN,RM,HOTPLUG,TYPE,RO,MOUNTPOINTS"], capture_output=True, text=True, timeout=15).stdout)
        except (subprocess.SubprocessError, ValueError, OSError):
            data = {"blockdevices": []}

        def mounts(d: dict) -> list[str]:
            m = [x for x in (d.get("mountpoints") or []) if x]
            for c in d.get("children", []) or []:
                m += mounts(c)
            return m
        for d in data.get("blockdevices", []):
            if d.get("type") != "disk":
                continue
            m = mounts(d)
            system = any(x in ("/", "/boot", "/boot/efi", "/boot/firmware", "[SWAP]") or x.startswith(("/usr", "/var", "/home")) for x in m)
            removable = bool(d.get("rm")) or bool(d.get("hotplug")) or d.get("tran") == "usb"
            disks.append({"path": d["path"], "size_bytes": int(d.get("size") or 0), "model": (d.get("model") or "").strip() or None, "transport": d.get("tran"), "removable": removable,
                          "read_only": bool(d.get("ro")), "mountpoints": m, "system_disk": system, "candidate": removable and not system and not d.get("ro")})
    elif sysname == "Windows":
        try:
            r = subprocess.run(["powershell", "-NoProfile", "-Command", "Get-Disk | Select-Object Number,FriendlyName,Size,BusType,IsSystem,IsBoot,IsReadOnly | ConvertTo-Json -Compress"], capture_output=True, text=True, timeout=20)
            rows = json.loads(r.stdout or "[]")
            rows = rows if isinstance(rows, list) else [rows]
            for d in rows:
                sysd = bool(d.get("IsSystem") or d.get("IsBoot"))
                disks.append({"path": f"\\\\.\\PhysicalDrive{d['Number']}", "size_bytes": d.get("Size"), "model": d.get("FriendlyName"), "transport": d.get("BusType"), "removable": d.get("BusType") in ("USB", "SD"),
                              "read_only": bool(d.get("IsReadOnly")), "mountpoints": [], "system_disk": sysd, "candidate": d.get("BusType") in ("USB", "SD") and not sysd})
        except (subprocess.SubprocessError, ValueError, OSError):
            pass
    return {"disks": disks, "platform": sysname, "note": "Only removable, non-system, writable disks are marked as candidates. PocketLink does not write to them: use Raspberry Pi Imager.",
            "verified_on": "Linux (lsblk)" if sysname == "Linux" else "not verified on this platform"}


def imager_status() -> dict[str, Any]:
    p = shutil.which("rpi-imager")
    return {"installed": bool(p), "path": p, "download_url": IMAGER_URL, "install_hint": None if p else f"Install the official Raspberry Pi Imager from {IMAGER_URL} (Linux: 'sudo apt install rpi-imager')."}


def launch_imager() -> dict[str, Any]:
    p = shutil.which("rpi-imager")
    if not p:
        return {"launched": False, **imager_status()}
    subprocess.Popen([p], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    return {"launched": True, "path": p}
