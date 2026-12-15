"""Universal USB device discovery.

Sources (best available per platform; anything unavailable is reported, never guessed):
  Linux   : /sys/bus/usb/devices (no libusb needed), /sys/class/net for USB network interfaces
  Windows : PowerShell Win32_PnPEntity + Get-NetAdapter                    (code written; not run on Windows here)
  macOS   : system_profiler SPUSBDataType -json                             (code written; not run on macOS here)
  any     : PyUSB (needs libusb) as a fallback, PySerial for COM/tty ports, psutil for network interfaces
"""
from __future__ import annotations

import json
import os
import platform
import re
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

from ..utils import events
from . import capability_detector as caps

GADGET_DRIVERS = {"cdc_ether": "CDC-ECM", "rndis_host": "RNDIS", "cdc_ncm": "CDC-NCM", "cdc_eem": "CDC-EEM", "usbnet": "usbnet", "ax88179_178a": "USB-Ethernet adapter", "r8152": "USB-Ethernet adapter"}
CLASS_NAMES = {"02": "CDC communications (serial/network)", "0a": "CDC data", "e0": "wireless/RNDIS", "08": "mass storage", "03": "HID", "ff": "vendor specific", "09": "hub", "01": "audio", "06": "image"}


def _read(p: Path) -> str | None:
    try:
        return p.read_text().strip()
    except OSError:
        return None


# ----------------------------------------------------------------------------------------------- Linux sysfs
def sysfs_usb_devices(root: str | Path = "/sys/bus/usb/devices") -> list[dict]:
    root = Path(root)
    out = []
    if not root.is_dir():
        return out
    for d in sorted(root.iterdir()):
        if ":" in d.name or d.name.startswith("usb"):  # interfaces and root hubs
            continue
        vid, pid = _read(d / "idVendor"), _read(d / "idProduct")
        if not vid:
            continue
        ifaces = []
        for i in sorted(d.glob(f"{d.name}:*")):
            drv = i / "driver"
            tty = [x.name for x in i.iterdir() if x.name.startswith("tty") and x.name != "tty"]
            if (i / "tty").is_dir():
                tty += [y.name for y in (i / "tty").iterdir()]
            ifaces.append({"name": i.name, "class": _read(i / "bInterfaceClass"), "subclass": _read(i / "bInterfaceSubClass"),
                           "driver": os.path.basename(os.path.realpath(drv)) if drv.exists() else None,
                           "net": sorted(x.name for x in (i / "net").iterdir()) if (i / "net").is_dir() else [], "tty": sorted(tty)})
        out.append({"id": d.name, "vid": vid.lower(), "pid": (pid or "").lower(), "manufacturer": _read(d / "manufacturer"), "product": _read(d / "product"),
                    "serial": _read(d / "serial"), "device_class": _read(d / "bDeviceClass"), "speed_mbps": _read(d / "speed"), "interfaces": ifaces, "source": "sysfs"})
    return out


def sysfs_usb_netifs(net_root: str | Path = "/sys/class/net") -> list[dict]:
    out = []
    net_root = Path(net_root)
    if not net_root.is_dir():
        return out
    for n in sorted(net_root.iterdir()):
        dev = n / "device"
        try:
            real = os.path.realpath(dev) if dev.exists() else ""
        except OSError:
            real = ""
        if "/usb" not in real:
            continue
        drv = os.path.basename(os.path.realpath(dev / "driver")) if (dev / "driver").exists() else None
        out.append({"name": n.name, "driver": drv, "protocol": GADGET_DRIVERS.get(drv or "", drv), "mac": _read(n / "address"), "operstate": _read(n / "operstate"),
                    "usb_path": real.split("/")[-2] if real else None})
    return out


# ------------------------------------------------------------------------------------------ Windows / macOS
def _ps(cmd: str, timeout: float = 20) -> Any:
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", cmd + " | ConvertTo-Json -Depth 3 -Compress"], capture_output=True, text=True, timeout=timeout)
        if r.returncode == 0 and r.stdout.strip():
            data = json.loads(r.stdout)
            return data if isinstance(data, list) else [data]
    except (subprocess.SubprocessError, OSError, ValueError):
        pass
    return []


def windows_usb_devices() -> list[dict]:
    rows = _ps("Get-CimInstance Win32_PnPEntity | Where-Object { $_.DeviceID -like 'USB\\VID_*' } | Select-Object Name,Manufacturer,DeviceID,Status,PNPClass")
    out = []
    for r in rows:
        m = re.match(r"USB\\VID_([0-9A-Fa-f]{4})&PID_([0-9A-Fa-f]{4})(?:&MI_(\d+))?\\(.+)", r.get("DeviceID", ""))
        if not m or m.group(3):  # skip composite sub-interfaces; keep parent
            continue
        out.append({"id": r["DeviceID"], "vid": m.group(1).lower(), "pid": m.group(2).lower(), "manufacturer": r.get("Manufacturer"), "product": r.get("Name"),
                    "serial": m.group(4) if "&" not in m.group(4) else None, "pnp_class": r.get("PNPClass"), "status": r.get("Status"), "interfaces": [], "source": "windows-pnp"})
    return out


def windows_netifs() -> list[dict]:
    rows = _ps("Get-NetAdapter | Select-Object Name,InterfaceDescription,Status,MacAddress,InterfaceIndex")
    out = []
    for r in rows:
        desc = r.get("InterfaceDescription") or ""
        if re.search(r"RNDIS|Remote NDIS|USB Ethernet|CDC|USB.*(LAN|NCM|ECM)|Linux.*USB", desc, re.I):
            out.append({"name": r["Name"], "driver": None, "protocol": "RNDIS" if re.search("RNDIS|Remote NDIS", desc, re.I) else "USB network", "mac": r.get("MacAddress"),
                        "operstate": (r.get("Status") or "").lower(), "description": desc})
    return out


def macos_usb_devices() -> list[dict]:
    try:
        r = subprocess.run(["system_profiler", "SPUSBDataType", "-json"], capture_output=True, text=True, timeout=20)
        data = json.loads(r.stdout)
    except (subprocess.SubprocessError, OSError, ValueError):
        return []
    out = []

    def walk(items: list) -> None:
        for it in items:
            vid = (it.get("vendor_id") or "").replace("0x", "")[:4].lower()
            pid = (it.get("product_id") or "").replace("0x", "")[:4].lower()
            if vid and pid:
                out.append({"id": it.get("location_id", it.get("_name")), "vid": vid, "pid": pid, "manufacturer": it.get("manufacturer"), "product": it.get("_name"),
                            "serial": it.get("serial_num"), "interfaces": [], "source": "macos-system_profiler"})
            walk(it.get("_items", []))
    walk(data.get("SPUSBDataType", []))
    return out


def pyusb_devices() -> list[dict]:
    try:
        import usb.core
        import usb.util
    except Exception:  # noqa: BLE001 - optional dependency / missing libusb
        return []
    out = []
    try:
        for d in usb.core.find(find_all=True) or []:
            def s(i: int) -> str | None:
                try:
                    return usb.util.get_string(d, i) if i else None
                except Exception:  # noqa: BLE001 - permission / no string descriptor
                    return None
            out.append({"id": f"{d.bus}-{d.address}", "vid": f"{d.idVendor:04x}", "pid": f"{d.idProduct:04x}", "manufacturer": s(d.iManufacturer), "product": s(d.iProduct),
                        "serial": s(d.iSerialNumber), "interfaces": [], "source": "pyusb"})
    except Exception:  # noqa: BLE001 - libusb backend missing
        return []
    return out


def usb_devices() -> list[dict]:
    sysname = platform.system()
    devs = sysfs_usb_devices() if sysname == "Linux" else windows_usb_devices() if sysname == "Windows" else macos_usb_devices() if sysname == "Darwin" else []
    return devs or pyusb_devices()


def usb_netifs() -> list[dict]:
    sysname = platform.system()
    base = sysfs_usb_netifs() if sysname == "Linux" else windows_netifs() if sysname == "Windows" else []
    try:
        import psutil
        addrs, stats = psutil.net_if_addrs(), psutil.net_if_stats()
    except Exception:  # noqa: BLE001
        addrs, stats = {}, {}
    if sysname == "Darwin":  # macOS: heuristics from interface names created by USB ethernet (enX with USB hardware port)
        try:
            txt = subprocess.run(["networksetup", "-listallhardwareports"], capture_output=True, text=True, timeout=10).stdout
            for blk in txt.split("\n\n"):
                m = re.search(r"Hardware Port: (.*)\nDevice: (\w+)", blk)
                if m and re.search(r"USB|RNDIS|Gadget", m.group(1), re.I):
                    base.append({"name": m.group(2), "driver": None, "protocol": "USB network", "description": m.group(1), "mac": None, "operstate": None})
        except (subprocess.SubprocessError, OSError):
            pass
    import socket
    for n in base:
        ipv4 = [{"address": a.address, "netmask": a.netmask} for a in addrs.get(n["name"], []) if a.family == socket.AF_INET]
        ipv6 = [a.address.split("%")[0] for a in addrs.get(n["name"], []) if a.family == socket.AF_INET6]
        n["ipv4"], n["ipv6"] = ipv4, ipv6
        st = stats.get(n["name"])
        n["is_up"] = st.isup if st else (n.get("operstate") in ("up", "connected"))
        n["speed_mbps"] = st.speed if st else None
    return base


# -------------------------------------------------------------------------------------------- unified view
def serial_ports() -> list[dict]:
    try:
        from serial.tools import list_ports
    except Exception:  # noqa: BLE001
        return []
    return [{"port": p.device, "vid": f"{p.vid:04x}" if p.vid is not None else None, "pid": f"{p.pid:04x}" if p.pid is not None else None, "serial": p.serial_number,
             "description": None if p.description in (None, "n/a") else p.description, "manufacturer": p.manufacturer} for p in sorted(list_ports.comports(), key=lambda x: x.device)]


def _connection_options(entry: dict) -> tuple[list[dict], str | None]:
    """Possible ways to talk to this device, derived from facts (interfaces actually present) - not from guesses."""
    opts: list[dict] = []
    if entry["net_interfaces"]:
        opts.append({"method": "usb-ethernet", "label": "USB network (SSH over the virtual Ethernet link)", "available": True,
                     "detail": ", ".join(f"{n['name']} ({n.get('protocol') or 'unknown driver'})" for n in entry["net_interfaces"])})
    if entry["ports"]:
        opts.append({"method": "serial", "label": "USB serial console", "available": True, "detail": ", ".join(entry["ports"])})
    gadget_like = any("Gadget" in (b["label"] + b["basis"]) for b in entry["probable_boards"])
    if gadget_like and not entry["net_interfaces"]:
        opts.append({"method": "usb-ethernet", "label": "USB gadget network", "available": False,
                     "detail": "A Linux USB gadget is present but no network interface appeared: on Windows install/assign the RNDIS driver (or use an ECM-capable gadget); on Linux check dmesg."})
    rec = None
    if any(o["method"] == "usb-ethernet" and o["available"] for o in opts):
        rec = "usb-ethernet"
    elif any(o["method"] == "serial" for o in opts):
        rec = "serial"
    return opts, rec


def snapshot(usb: list[dict] | None = None, serials: list[dict] | None = None, nets: list[dict] | None = None) -> dict:
    usb = usb_devices() if usb is None else usb
    serials = serial_ports() if serials is None else serials
    nets = usb_netifs() if nets is None else nets
    entries: dict[str, dict] = {}
    used_ports: set[str] = set()
    used_nets: set[str] = set()
    for u in usb:
        key = f"usb:{u['vid']}:{u['pid']}:{u.get('serial') or u['id']}"
        ports = [s["port"] for s in serials if s["vid"] == u["vid"] and s["pid"] == u["pid"] and (not s["serial"] or not u.get("serial") or s["serial"] == u["serial"])]
        ports += [f"/dev/{t}" for i in u.get("interfaces", []) for t in i.get("tty", []) if f"/dev/{t}" not in ports]
        nifs = [n for n in nets if n["name"] in {x for i in u.get("interfaces", []) for x in i.get("net", [])}]
        used_ports.update(ports)
        used_nets.update(n["name"] for n in nifs)
        entries[key] = {"key": key, "kind": "usb", "usb_id": u["id"], "vid": u["vid"], "pid": u["pid"], "name": u.get("product") or f"USB device {u['vid']}:{u['pid']}", "manufacturer": u.get("manufacturer"),
                        "serial_number": u.get("serial"), "ports": sorted(set(ports)), "net_interfaces": nifs, "interface_classes": sorted({CLASS_NAMES.get((i.get("class") or "").lower(), i.get("class") or "?") for i in u.get("interfaces", [])}),
                        "probable_boards": caps.probable_boards(u["vid"], u["pid"]), "source": u["source"], "status": "connected"}
    for n in nets:  # USB network interfaces not linked to a USB device (Windows / macOS)
        if n["name"] not in used_nets:
            key = f"net:{n['name']}"
            entries[key] = {"key": key, "kind": "usb-net", "vid": None, "pid": None, "name": n.get("description") or n["name"], "manufacturer": None, "serial_number": None, "ports": [],
                            "net_interfaces": [n], "interface_classes": [], "probable_boards": [], "source": "netif", "status": "connected"}
    for s in serials:  # serial ports not belonging to a listed USB device (non-USB or enumeration gap)
        if s["port"] not in used_ports:
            key = f"serial:{s['port']}"
            entries[key] = {"key": key, "kind": "serial", "vid": s["vid"], "pid": s["pid"], "name": s["description"] or s["port"], "manufacturer": s["manufacturer"], "serial_number": s["serial"],
                            "ports": [s["port"]], "net_interfaces": [], "interface_classes": [], "probable_boards": caps.probable_boards(s["vid"], s["pid"]), "source": "pyserial",
                            "status": "connected", "is_usb": s["vid"] is not None}
    out = list(entries.values())
    for e in out:
        e["connection_options"], e["recommended"] = _connection_options(e)
        e["identification"] = "probable (USB VID/PID heuristic) - confirm manually" if e["probable_boards"] else "unidentified"
    return {"devices": out, "platform": platform.system(), "sources": {"usb": (usb[0]["source"] if usb else "none-found"), "pyserial": bool(serials)}, "taken_at": time.time()}


# ------------------------------------------------------------------------------------------- live watching
class Watcher:
    """Polls the snapshot and publishes device.connected / device.disconnected / netif.changed events."""

    def __init__(self, interval: float = 1.5, snap=snapshot) -> None:
        self.interval, self._snap = interval, snap
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.last: dict[str, dict] = {}
        self.last_net: dict[str, tuple] = {}

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self.tick(initial=True)
        self._thread = threading.Thread(target=self._run, daemon=True, name="usb-watcher")
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        while not self._stop.wait(self.interval):
            try:
                self.tick()
            except Exception:  # noqa: BLE001 - discovery must never kill the watcher
                pass

    def tick(self, initial: bool = False) -> list[dict]:
        cur = {d["key"]: d for d in self._snap()["devices"]}
        evs = []
        if not initial:
            for k, d in cur.items():
                if k not in self.last:
                    evs.append(events.publish("device.connected", device=d))
            for k, d in self.last.items():
                if k not in cur:
                    evs.append(events.publish("device.disconnected", device=d))
            nets = {n["name"]: (n.get("is_up"), tuple(a["address"] for a in n.get("ipv4", []))) for d in cur.values() for n in d["net_interfaces"]}
            for name, st in nets.items():
                if self.last_net.get(name) not in (None, st):
                    evs.append(events.publish("netif.changed", interface=name, is_up=st[0], ipv4=list(st[1])))
            self.last_net = nets
        else:
            self.last_net = {n["name"]: (n.get("is_up"), tuple(a["address"] for a in n.get("ipv4", []))) for d in cur.values() for n in d["net_interfaces"]}
        self.last = cur
        return evs


watcher = Watcher()
