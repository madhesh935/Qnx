"""systemd service management over SSH. Start/stop/restart need explicit confirmation and sudo (unless root)."""
from __future__ import annotations

import re
from typing import Any

from ..remote_access.ssh_manager import ssh
from ..utils import audit

UNIT = re.compile(r"^[A-Za-z0-9:_.@\\-]{1,100}\.service$")


class ServiceError(Exception):
    def __init__(self, status: int, msg: str):
        super().__init__(msg)
        self.status, self.msg = status, msg


def _unit(name: str) -> str:
    u = name if name.endswith(".service") else name + ".service"
    if not UNIT.fullmatch(u):
        raise ServiceError(400, "invalid service name")
    return u


def available(target_id: int) -> dict[str, Any]:
    r = ssh.exec(target_id, "command -v systemctl >/dev/null 2>&1 || { echo NOSYSTEMCTL; exit 0; }; [ -d /run/systemd/system ] && echo RUNNING || echo NOTRUNNING", timeout=10)
    out = r["stdout"].strip()
    return {"systemd": out == "RUNNING", "detail": {"NOSYSTEMCTL": "systemctl not installed (not a systemd system - e.g. QNX, BusyBox/OpenRC).", "NOTRUNNING": "systemctl exists but systemd is not the running init (e.g. a container)."}.get(out)}


def list_services(target_id: int) -> dict[str, Any]:
    a = available(target_id)
    if not a["systemd"]:
        return {**a, "services": []}
    r = ssh.exec(target_id, "systemctl list-units --type=service --all --no-legend --no-pager --plain", timeout=30)
    rows = []
    for ln in r["stdout"].splitlines():
        p = ln.split(None, 4)
        if len(p) >= 4 and p[0].endswith(".service"):
            rows.append({"unit": p[0], "load": p[1], "active": p[2], "sub": p[3], "description": p[4] if len(p) > 4 else ""})
    return {**a, "services": rows}


def action(target_id: int, name: str, act: str, confirm: bool, sudo_password: str | None, target_name: str = "") -> dict[str, Any]:
    if act not in ("start", "stop", "restart"):
        raise ServiceError(400, "action must be start, stop or restart")
    u = _unit(name)
    if not confirm:
        raise ServiceError(428, f"{act.title()} {u} changes the running system and needs your explicit approval.")
    r = ssh.exec(target_id, f"systemctl {act} {u} && systemctl is-active {u}", timeout=60, use_sudo=True, sudo_password=sudo_password)
    audit.log(f"service.{act}", target_name, unit=u, exit_code=r["exit_code"])
    if r.get("auth_required"):
        raise ServiceError(401, "sudo needs a (correct) password for this account")
    return {"unit": u, "action": act, "exit_code": r["exit_code"], "success": r["exit_code"] == 0, "output": (r["stdout"] + r["stderr"]).strip()}


def logs(target_id: int, name: str, lines: int = 200) -> dict[str, Any]:
    u = _unit(name)
    r = ssh.exec(target_id, f"journalctl -u {u} -n {max(10, min(int(lines), 2000))} --no-pager 2>&1", timeout=30)
    return {"unit": u, "log": r["stdout"] or r["stderr"], "note": "Reading the journal may need membership of the 'systemd-journal' group on the device." if "No journal files" in r["stdout"] or "not seeing messages" in r["stdout"] else None}
