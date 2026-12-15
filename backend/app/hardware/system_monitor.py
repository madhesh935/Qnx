"""Real hardware telemetry from the device itself (Linux /proc + sysfs, Raspberry Pi vcgencmd, QNX pidin). Never simulated.

One SSH round trip per sample; CPU % and network throughput are computed inside the sample from two readings ~250 ms apart,
so the numbers are measurements of that interval. Anything the device does not expose is returned as null with a reason."""
from __future__ import annotations

import re
from typing import Any

from ..remote_access.ssh_manager import ssh

LINUX_SAMPLE = r"""
echo '##CPU1'; head -n1 /proc/stat; echo '##NET1'; cat /proc/net/dev; sleep 0.25;
echo '##CPU2'; head -n1 /proc/stat; echo '##NET2'; cat /proc/net/dev;
echo '##NCPU'; grep -c '^processor' /proc/cpuinfo 2>/dev/null
echo '##FREQ'; cat /sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq 2>/dev/null
echo '##TEMP'; cat /sys/class/thermal/thermal_zone0/temp 2>/dev/null; echo '##VCTEMP'; vcgencmd measure_temp 2>/dev/null
echo '##THROTTLED'; vcgencmd get_throttled 2>/dev/null
echo '##MEM'; grep -E '^(MemTotal|MemAvailable|MemFree|Buffers|Cached|SwapTotal|SwapFree):' /proc/meminfo
echo '##LOAD'; cat /proc/loadavg
echo '##UPTIME'; cut -d' ' -f1 /proc/uptime
echo '##DF'; df -P -k 2>/dev/null | tail -n +2
echo '##PS'; (ps -eo pid,user,pcpu,pmem,comm --sort=-pcpu 2>/dev/null || ps) | head -n 21
echo '##END'
"""

LINUX_INFO = r"""
echo '##OS'; (. /etc/os-release 2>/dev/null; echo "$PRETTY_NAME"); uname -srm
echo '##MODEL'; tr -d '\000' </proc/device-tree/model 2>/dev/null
echo '##CPUINFO'; grep -m1 -E 'model name|Model|Hardware' /proc/cpuinfo 2>/dev/null
echo '##IPS'; (ip -o -4 addr show 2>/dev/null || ifconfig 2>/dev/null) | head -n 20
echo '##USB'; lsusb 2>/dev/null
echo '##END'
"""


def _sections(text: str) -> dict[str, list[str]]:
    sec: dict[str, list[str]] = {}
    cur = None
    for ln in text.splitlines():
        if ln.startswith("##"):
            cur = ln[2:]
            sec[cur] = []
        elif cur is not None:
            sec[cur].append(ln.rstrip())
    return sec


def _cpu_pct(a: str, b: str) -> float | None:
    try:
        x = [int(v) for v in a.split()[1:9]]
        y = [int(v) for v in b.split()[1:9]]
    except (ValueError, IndexError):
        return None
    idle = (y[3] + y[4]) - (x[3] + x[4])
    total = sum(y) - sum(x)
    return round(100.0 * (total - idle) / total, 1) if total > 0 else None


def _net(lines: list[str]) -> dict[str, tuple[int, int]]:
    out = {}
    for ln in lines:
        if ":" in ln and not ln.strip().startswith(("Inter", "face")):
            name, rest = ln.split(":", 1)
            f = rest.split()
            if len(f) >= 9:
                out[name.strip()] = (int(f[0]), int(f[8]))
    return out


def linux_sample(target_id: int) -> dict[str, Any]:
    r = ssh.exec(target_id, LINUX_SAMPLE, timeout=25)
    s = _sections(r["stdout"])
    if "CPU1" not in s:
        return {"ok": False, "error": "device did not return /proc data (not a Linux system?)", "stderr": r["stderr"][:300]}
    mem = {}
    for ln in s.get("MEM", []):
        m = re.match(r"(\w+):\s+(\d+)", ln)
        if m:
            mem[m.group(1)] = int(m.group(2)) * 1024
    total, avail = mem.get("MemTotal"), mem.get("MemAvailable", mem.get("MemFree"))
    temp = None
    if s.get("TEMP") and s["TEMP"][0].strip().lstrip("-").isdigit():
        temp = int(s["TEMP"][0]) / 1000.0
    elif s.get("VCTEMP"):
        m = re.search(r"temp=([\d.]+)", " ".join(s["VCTEMP"]))
        temp = float(m.group(1)) if m else None
    freq = int(s["FREQ"][0]) / 1000.0 if s.get("FREQ") and s["FREQ"][0].strip().isdigit() else None
    n1, n2 = _net(s.get("NET1", [])), _net(s.get("NET2", []))
    interval = 0.25
    net = [{"interface": k, "rx_bytes": n2[k][0], "tx_bytes": n2[k][1], "rx_bps": max(0, (n2[k][0] - n1.get(k, n2[k])[0]) / interval), "tx_bps": max(0, (n2[k][1] - n1.get(k, n2[k])[1]) / interval)}
           for k in n2 if k != "lo"]
    disks = []
    for ln in s.get("DF", []):
        p = ln.split()
        if len(p) >= 6 and p[0].startswith("/") or (len(p) >= 6 and p[5] in ("/", "/boot", "/boot/firmware")):
            try:
                disks.append({"filesystem": p[0], "size_bytes": int(p[1]) * 1024, "used_bytes": int(p[2]) * 1024, "avail_bytes": int(p[3]) * 1024, "use_percent": int(p[4].rstrip("%")), "mount": p[5]})
            except ValueError:
                pass
    procs = []
    for ln in s.get("PS", [])[1:]:
        p = ln.split(None, 4)
        if len(p) == 5:
            try:
                procs.append({"pid": int(p[0]), "user": p[1], "cpu": float(p[2]), "mem": float(p[3]), "command": p[4]})
            except ValueError:
                pass
    load = s.get("LOAD", [""])[0].split()
    return {"ok": True, "platform": "linux", "cpu_percent": _cpu_pct(s["CPU1"][0], s["CPU2"][0]) if s.get("CPU2") else None, "cpu_cores": int(s["NCPU"][0]) if s.get("NCPU") and s["NCPU"][0].isdigit() else None,
            "cpu_freq_mhz": freq, "cpu_temp_c": temp, "throttled": " ".join(s.get("THROTTLED", [])).strip() or None,
            "mem_total": total, "mem_available": avail, "mem_used": (total - avail) if total and avail is not None else None,
            "mem_percent": round(100.0 * (total - avail) / total, 1) if total and avail is not None else None, "swap_total": mem.get("SwapTotal"), "swap_free": mem.get("SwapFree"),
            "load_avg": [float(x) for x in load[:3]] if len(load) >= 3 else None, "uptime_s": float(s["UPTIME"][0]) if s.get("UPTIME") and s["UPTIME"][0].replace(".", "").isdigit() else None,
            "disks": disks, "network": net, "processes": procs, "unavailable": [k for k, v in {"cpu_freq": freq, "cpu_temp": temp}.items() if v is None]}


def linux_info(target_id: int) -> dict[str, Any]:
    r = ssh.exec(target_id, LINUX_INFO, timeout=20)
    s = _sections(r["stdout"])
    os_lines = s.get("OS", [])
    usb = [ln for ln in s.get("USB", []) if ln.strip()]
    return {"os_pretty": os_lines[0] if os_lines else None, "kernel_arch": os_lines[1] if len(os_lines) > 1 else None, "model": (s.get("MODEL") or [None])[0] or None,
            "cpu_model": (s.get("CPUINFO") or [None])[0], "ip_addresses": [ln for ln in s.get("IPS", []) if ln.strip()], "usb_devices": usb,
            "usb_note": None if usb else "lsusb not installed or no USB devices reported (install usbutils for a listing)"}


def qnx_sample(target_id: int) -> dict[str, Any]:
    """QNX: parsed from `pidin info`, `pidin`, `df -k`, `uname`. Checked against QNX 8.0 x86-64 under QEMU; other QNX versions/boards are unverified."""
    r = ssh.exec(target_id, "echo '##INFO'; pidin info 2>&1 | head -n 12; echo '##DF'; df -k 2>&1 | tail -n +2; echo '##PIDIN'; pidin 2>&1 | head -n 60; echo '##UNAME'; uname -a; echo '##END'", timeout=25)
    s = _sections(r["stdout"])
    info = " ".join(s.get("INFO", []))
    m = re.search(r"FreeMem:\s*(\d+)\s*MB\s*/\s*(\d+)\s*MB", info, re.I)
    free_mb, total_mb = (int(m.group(1)), int(m.group(2))) if m else (None, None)
    procs, seen = [], set()
    for ln in s.get("PIDIN", [])[1:]:
        p = ln.split()
        if len(p) >= 5 and p[0].isdigit() and p[1].isdigit() and p[0] not in seen:
            seen.add(p[0])
            procs.append({"pid": int(p[0]), "name": p[2], "priority": p[3], "state": p[4]})
    disks = []
    for ln in s.get("DF", []):
        p = ln.split()
        if len(p) >= 6 and p[4].endswith("%"):
            try:
                disks.append({"filesystem": p[0], "size_bytes": int(p[1]) * 1024, "used_bytes": int(p[2]) * 1024, "avail_bytes": int(p[3]) * 1024, "use_percent": int(p[4].rstrip("%")), "mount": p[5]})
            except ValueError:
                pass
    return {"ok": bool(info or procs), "platform": "qnx", "cpu_percent": None, "cpu_note": "QNX does not expose /proc; per-CPU utilisation needs 'hogs'/'top' parsing which is not implemented.",
            "mem_total": total_mb * 1048576 if total_mb else None, "mem_available": free_mb * 1048576 if free_mb is not None else None,
            "mem_used": (total_mb - free_mb) * 1048576 if total_mb and free_mb is not None else None, "mem_percent": round(100.0 * (total_mb - free_mb) / total_mb, 1) if total_mb and free_mb is not None else None,
            "disks": disks, "processes": procs[:25], "raw_info": s.get("INFO", [])[:6], "uname": (s.get("UNAME") or [None])[0], "note": "Memory, filesystems and processes are parsed from pidin / df output; checked against a QNX 8.0 x86-64 target (QEMU). CPU utilisation, load and uptime are not reported."}


def sample(target_id: int, platform: str = "linux") -> dict[str, Any]:
    return qnx_sample(target_id) if platform == "qnx" else linux_sample(target_id)


def local_sample() -> dict[str, Any]:
    """Telemetry of THIS computer via psutil (real data; used for the 'This computer' device)."""
    import psutil
    vm = psutil.virtual_memory()
    temps = {}
    try:
        temps = psutil.sensors_temperatures()
    except Exception:  # noqa: BLE001 - not available on all platforms
        pass
    t = next((v[0].current for v in temps.values() if v), None)
    return {"ok": True, "platform": "local", "cpu_percent": psutil.cpu_percent(interval=0.25), "cpu_cores": psutil.cpu_count(), "cpu_freq_mhz": (psutil.cpu_freq().current if psutil.cpu_freq() else None),
            "cpu_temp_c": t, "mem_total": vm.total, "mem_used": vm.used, "mem_available": vm.available, "mem_percent": vm.percent, "load_avg": list(psutil.getloadavg()) if hasattr(psutil, "getloadavg") else None}
