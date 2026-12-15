"""USB Direct Connect: find the target behind a USB network interface (CDC-ECM / RNDIS / NCM), probe SSH, diagnose, and
explain how to enable USB gadget mode. Nothing here assumes a particular IP address works; it probes."""
from __future__ import annotations

import ipaddress
import platform
import re
import socket
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from ..devices import capability_detector as caps
from ..devices import discovery

KNOWN_TARGET_IPS = ["192.168.7.2", "192.168.6.2", "192.168.55.1"]  # BeagleBone (RNDIS/ECM), Jetson device-mode; hints only, always probed
MDNS_NAMES = ["raspberrypi.local"]


def probe_ssh(host: str, port: int = 22, timeout: float = 1.0) -> dict[str, Any]:
    """TCP connect + read the SSH identification string. A live SSH server always announces 'SSH-2.0-...'."""
    try:
        with socket.create_connection((host, port), timeout=timeout) as s:
            s.settimeout(timeout)
            try:
                banner = s.recv(255).decode(errors="replace").strip().splitlines()[0]
            except (socket.timeout, OSError, IndexError):
                banner = ""
        return {"host": host, "port": port, "open": True, "banner": banner or None, "ssh": banner.startswith("SSH-")}
    except OSError as e:
        return {"host": host, "port": port, "open": False, "banner": None, "ssh": False, "error": str(e)}


def _neighbors(ifname: str) -> list[str]:
    out: list[str] = []
    if platform.system() == "Linux":
        try:
            for ln in open("/proc/net/arp").read().splitlines()[1:]:
                p = ln.split()
                if len(p) >= 6 and p[5] == ifname and p[2] != "0x0":
                    out.append(p[0])
        except OSError:
            pass
    else:
        try:
            txt = subprocess.run(["arp", "-a"], capture_output=True, text=True, timeout=5).stdout
            out += re.findall(r"(\d+\.\d+\.\d+\.\d+)", txt)
        except (subprocess.SubprocessError, OSError):
            pass
    return out


def candidates_for(iface: dict, scan_limit_prefix: int = 24) -> list[dict]:
    """IPs that could be the device at the other end of this USB link, with the reason each was chosen."""
    cand: dict[str, str] = {}
    for a in iface.get("ipv4", []):
        try:
            net = ipaddress.ip_interface(f"{a['address']}/{a['netmask']}").network
        except ValueError:
            continue
        own = a["address"]
        for ip in KNOWN_TARGET_IPS:
            if ipaddress.ip_address(ip) in net and ip != own:
                cand.setdefault(ip, "documented default address for USB gadget networking on some boards")
        for ip in _neighbors(iface["name"]):
            if ipaddress.ip_address(ip) in net and ip != own:
                cand.setdefault(ip, "present in the host ARP/neighbour table on this interface")
        if net.prefixlen >= scan_limit_prefix and not net.is_link_local:
            for h in net.hosts():
                if str(h) != own:
                    cand.setdefault(str(h), "same small subnet (scanned)")
    return [{"host": h, "reason": r} for h, r in cand.items()]


def resolve_mdns(names: list[str] | None = None) -> list[dict]:
    out = []
    for n in names or MDNS_NAMES:
        try:
            ip = socket.gethostbyname(n)
            out.append({"host": ip, "reason": f"hostname {n} resolved (mDNS)"})
        except OSError:
            pass
    return out


def find_targets(iface_name: str | None = None, extra_hosts: list[str] | None = None, port: int = 22) -> dict[str, Any]:
    ifaces = discovery.usb_netifs()
    if iface_name:
        ifaces = [i for i in ifaces if i["name"] == iface_name]
    results = []
    for ifc in ifaces:
        cands = candidates_for(ifc) + resolve_mdns() + [{"host": h, "reason": "user-supplied"} for h in (extra_hosts or [])]
        seen, uniq = set(), []
        for c in cands:
            if c["host"] not in seen:
                seen.add(c["host"]); uniq.append(c)
        with ThreadPoolExecutor(max_workers=48) as ex:
            probes = list(ex.map(lambda c: probe_ssh(c["host"], port, 0.4), uniq))
        found = [{**p, "reason": c["reason"]} for p, c in zip(probes, uniq) if p["open"]]
        results.append({"interface": ifc, "candidates_checked": len(uniq), "ssh_hosts": found, "diagnostics": diagnose(ifc)})
    return {"interfaces": results, "note": "Only hosts that actually answered on the SSH port are listed."}


def diagnose(iface: dict) -> list[dict]:
    """Findings about the host side of the USB link, derived from facts only."""
    f = []
    if not iface.get("is_up"):
        f.append({"severity": "error", "text": f"Interface {iface['name']} is down. The device may still be booting, or the cable is power-only."})
    v4 = iface.get("ipv4", [])
    if not v4:
        f.append({"severity": "warn", "text": "No IPv4 address on the host side. Link-local (169.254.x.x) addressing can take ~30 s; if the device offers DHCP set the adapter to 'Obtain automatically'."})
    elif all(a["address"].startswith("169.254.") for a in v4):
        f.append({"severity": "info", "text": "Host has a link-local address: the device is expected to be link-local too. Use its mDNS name (e.g. raspberrypi.local) or the address from the neighbour table."})
    if iface.get("protocol") == "RNDIS" and platform.system() == "Windows":
        f.append({"severity": "info", "text": "RNDIS adapter on Windows: if the adapter shows 'Unidentified network' or a yellow warning in Device Manager, install the Remote NDIS-compatible device driver or use an ECM-based gadget."})
    if iface.get("protocol") == "RNDIS" and platform.system() == "Darwin":
        f.append({"severity": "warn", "text": "macOS has no built-in RNDIS driver; use a CDC-ECM/NCM gadget configuration."})
    if not f:
        f.append({"severity": "ok", "text": "Interface is up and addressed."})
    return f


def setup_instructions(board_id: str) -> dict[str, Any]:
    d = caps.get(board_id)
    if not d:
        raise KeyError(board_id)
    g = d["connections"]["usb_gadget_ethernet"]
    steps: list[str] = []
    if g["status"] == "unsupported":
        steps = [g["note"], "Use Ethernet or Wi-Fi + SSH, or a USB-UART serial console, to reach this device.", "PocketLink does not attempt gadget mode on devices whose hardware does not provide it."]
    elif board_id in ("rpi4", "rpi_zero", "rpi3"):
        steps = [
            "Use a USB cable that carries DATA (many cheap cables are power-only).",
            "Connect the cable to the device-mode port: Pi 4 = the USB-C power port; Pi Zero/Zero W/Zero 2 W = the micro-USB port labelled USB (not PWR IN).",
            "On the SD card boot partition (bootfs) edit config.txt and add under [all]:   dtoverlay=dwc2,dr_mode=peripheral",
            "Edit cmdline.txt (ONE line; add after 'rootwait'):   modules-load=dwc2,g_ether",
            "Create an empty file named 'ssh' in the boot partition, and a user via userconfig.txt (the OS Provisioning page can write all of this for you).",
            "Boot the Pi. The host should show a new USB network adapter (CDC-ECM / RNDIS). Open USB Direct Connect and press Find device.",
            "Newer Raspberry Pi OS releases may also provide an official USB-gadget helper package; check the Raspberry Pi documentation for your OS release.",
            "This is documented behaviour for these boards; PocketLink cannot verify it on your hardware until the interface appears.",
        ] if board_id != "rpi3" else ["Raspberry Pi 3: only the 3A+ has an OTG-capable port. " + g["note"], "If yours is a 3A+, follow the Pi Zero steps above."]
    elif board_id == "beaglebone_black":
        steps = ["Connect the mini-USB port to the host with a data cable and boot the official Debian image.", "The board normally presents usb0 (RNDIS/ECM) at 192.168.7.2 with host side 192.168.7.1 - PocketLink will probe it, not assume it.", "Log in with the credentials of your image."]
    elif board_id == "jetson":
        steps = ["Connect the device-mode USB port of the dev kit to the host.", "JetPack dev kits expose a USB network (l4tbr0) typically at 192.168.55.1 on the device; PocketLink probes it.", "Log in with the user you created during first boot."]
    else:
        steps = [g["note"]]
    return {"board": d["name"], "status": g["status"], "note": g["note"], "steps": steps, "basis": d["basis"]}
