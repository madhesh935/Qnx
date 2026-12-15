"""Hardware PWM through the Linux sysfs PWM class (/sys/class/pwm). Requires a PWM dtoverlay/driver on the device."""
from __future__ import annotations

import re
from typing import Any

from ..remote_access.ssh_manager import ssh
from ..utils import audit


class PwmError(Exception):
    def __init__(self, status: int, msg: str):
        super().__init__(msg)
        self.status, self.msg = status, msg


def list_chips(target_id: int, root: str = "/sys/class/pwm") -> dict[str, Any]:
    r = ssh.exec(target_id, f"for c in {root}/pwmchip*; do [ -d \"$c\" ] || continue; echo \"CHIP $(basename $c) npwm=$(cat $c/npwm 2>/dev/null)\"; "
                            f"for p in $c/pwm[0-9]*; do [ -d \"$p\" ] && echo \"  CH $(basename $p) period=$(cat $p/period) duty=$(cat $p/duty_cycle) enable=$(cat $p/enable)\"; done; done", timeout=10)
    chips, cur = [], None
    for ln in r["stdout"].splitlines():
        m = re.match(r"CHIP (\S+) npwm=(\d*)", ln)
        if m:
            cur = {"chip": m.group(1), "npwm": int(m.group(2) or 0), "exported": []}
            chips.append(cur)
            continue
        m = re.match(r"\s+CH (\S+) period=(\d+) duty=(\d+) enable=(\d)", ln)
        if m and cur:
            period, duty = int(m.group(2)), int(m.group(3))
            cur["exported"].append({"channel": m.group(1), "period_ns": period, "duty_ns": duty, "enabled": m.group(4) == "1", "frequency_hz": round(1e9 / period, 3) if period else None, "duty_percent": round(100 * duty / period, 2) if period else None})
    return {"chips": chips, "supported": bool(chips), "note": None if chips else "No /sys/class/pwm chips. Enable hardware PWM with a dtoverlay (e.g. 'dtoverlay=pwm-2chan' on Raspberry Pi OS) and reboot."}


def configure(target_id: int, chip: str, channel: int, frequency_hz: float, duty_percent: float, enable: bool, confirm: bool, root: str = "/sys/class/pwm", target_name: str = "") -> dict[str, Any]:
    if not re.fullmatch(r"pwmchip\d+", chip):
        raise PwmError(400, "invalid chip name")
    if not 0 <= channel < 64:
        raise PwmError(400, "invalid channel")
    if not 1 <= frequency_hz <= 10_000_000:
        raise PwmError(400, "frequency must be within 1 Hz .. 10 MHz")
    if not 0 <= duty_percent <= 100:
        raise PwmError(400, "duty cycle must be 0..100 %")
    if enable and not confirm:
        raise PwmError(428, "Enabling PWM output can drive external hardware. Confirm.")
    period = int(round(1e9 / frequency_hz))
    duty = int(round(period * duty_percent / 100))
    base = f"{root}/{chip}"
    cmd = (f"set -e; [ -d {base}/pwm{channel} ] || echo {channel} > {base}/export; sleep 0.1; "
           f"echo 0 > {base}/pwm{channel}/enable 2>/dev/null || true; echo {period} > {base}/pwm{channel}/period; echo {duty} > {base}/pwm{channel}/duty_cycle; echo {1 if enable else 0} > {base}/pwm{channel}/enable")
    r = ssh.exec(target_id, cmd, timeout=10)
    audit.log("pwm.configure", target_name, chip=chip, channel=channel, freq=frequency_hz, duty=duty_percent, enable=enable, ok=r["exit_code"] == 0)
    if r["exit_code"] != 0:
        raise PwmError(502, f"sysfs write failed: {(r['stderr'] or r['stdout']).strip()[:200]}")
    return {"applied": {"period_ns": period, "duty_ns": duty, "frequency_hz": 1e9 / period, "duty_percent": 100 * duty / period, "enabled": enable}, "state": list_chips(target_id, root)}
