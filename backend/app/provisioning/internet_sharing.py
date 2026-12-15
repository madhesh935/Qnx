"""Optional USB internet sharing: diagnostics and guided setup. Never required for offline USB access; modifying host networking needs
administrator rights and an explicit confirmation."""
from __future__ import annotations

import platform
import shutil
import socket
import subprocess
from typing import Any

from ..devices import discovery
from ..remote_access.ssh_manager import ssh
from ..utils import audit


def _default_iface() -> str | None:
    if platform.system() == "Linux":
        try:
            for ln in open("/proc/net/route").read().splitlines()[1:]:
                p = ln.split()
                if p[1] == "00000000":
                    return p[0]
        except OSError:
            pass
    return None


def host_status() -> dict[str, Any]:
    usb = discovery.usb_netifs()
    try:
        socket.create_connection(("1.1.1.1", 443), timeout=2).close()
        online = True
    except OSError:
        online = False
    try:
        socket.gethostbyname("raspberrypi.com")
        dns = True
    except OSError:
        dns = False
    d = _default_iface()
    cands = [u for u in usb if u["name"] != d]
    return {"platform": platform.system(), "host_default_interface": d, "host_internet_reachable": online, "host_dns_ok": dns, "usb_interfaces": usb, "shareable_usb_interfaces": cands,
            "nmcli_available": bool(shutil.which("nmcli")), "instructions": instructions()}


def instructions() -> list[str]:
    s = platform.system()
    if s == "Windows":
        return ["Open Network Connections (ncpa.cpl) > right-click your internet adapter > Properties > Sharing.", "Tick 'Allow other network users to connect through this computer's Internet connection' and pick the USB/RNDIS adapter.",
                "Windows will assign 192.168.137.1 to the USB adapter; the device should obtain 192.168.137.x by DHCP. Administrator rights are required."]
    if s == "Darwin":
        return ["System Settings > General > Sharing > Internet Sharing: share your connection to the USB Ethernet interface.", "Administrator authentication is required."]
    return ["NetworkManager: 'nmcli connection modify <usb-connection> ipv4.method shared && nmcli connection up <usb-connection>' (PocketLink can run this for you after confirmation).",
            "Without NetworkManager use your distribution's documented NAT setup (nftables/iptables masquerade + dnsmasq) - not automated by PocketLink."]


def apply_nmcli(connection: str, confirm: bool) -> dict[str, Any]:
    if not confirm:
        return {"ok": False, "error": "confirmation required: this changes how this computer's network adapter is configured (administrator/polkit rights are needed)."}
    if not shutil.which("nmcli"):
        return {"ok": False, "error": "nmcli (NetworkManager) is not installed on this computer."}
    out = []
    for cmd in (["nmcli", "connection", "modify", connection, "ipv4.method", "shared"], ["nmcli", "connection", "up", connection]):
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        out.append({"cmd": " ".join(cmd), "exit": r.returncode, "out": (r.stdout + r.stderr).strip()})
        if r.returncode != 0:
            audit.log("internet_sharing.apply", connection, ok=False)
            return {"ok": False, "steps": out}
    audit.log("internet_sharing.apply", connection, ok=True)
    return {"ok": True, "steps": out}


def device_connectivity(target_id: int) -> dict[str, Any]:
    r = ssh.exec(target_id, "echo '##ROUTE'; ip route 2>/dev/null | head -5; echo '##DNS'; getent hosts raspberrypi.com 2>&1 | head -1; echo '##RESOLV'; grep -m3 nameserver /etc/resolv.conf 2>/dev/null; "
                            "echo '##PING'; ping -c1 -W3 1.1.1.1 2>&1 | tail -2; echo '##END'", timeout=25)
    sec: dict[str, list[str]] = {}
    cur = None
    for ln in r["stdout"].splitlines():
        if ln.startswith("##"):
            cur = ln[2:]
            sec[cur] = []
        elif cur:
            sec[cur].append(ln)
    ping_ok = any("1 received" in x or "1 packets received" in x for x in sec.get("PING", []))
    dns_ok = bool(sec.get("DNS") and sec["DNS"][0].strip())
    return {"default_route": next((x for x in sec.get("ROUTE", []) if x.startswith("default")), None), "dns_servers": sec.get("RESOLV", []), "dns_resolves": dns_ok, "internet_ping_ok": ping_ok,
            "diagnosis": ("Device has working internet access." if ping_ok and dns_ok else "Device reaches the internet by IP but DNS fails - check the DNS server (resolv.conf) that the sharing provides." if ping_ok else
                          "Device has no internet access. Check the sharing setup on this computer and that the device uses this computer as its default gateway.")}
