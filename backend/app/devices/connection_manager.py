"""High-level connect/disconnect for a registered device: verifies SSH, gathers facts, identifies the board, audits."""
from __future__ import annotations

import time
from typing import Any

from ..database import db
from ..remote_access.ssh_manager import SSHError, ssh
from ..services import targets as tg
from ..utils import audit
from . import capability_detector as caps

FACTS_CMD = ("printf 'UNAME_S=%s\\n' \"$(uname -s 2>/dev/null)\"; printf 'UNAME_M=%s\\n' \"$(uname -m 2>/dev/null)\"; printf 'UNAME_R=%s\\n' \"$(uname -r 2>/dev/null)\"; "
             "printf 'HOSTNAME=%s\\n' \"$(hostname 2>/dev/null)\"; printf 'MODEL=%s\\n' \"$(tr -d '\\000' </proc/device-tree/model 2>/dev/null)\"; "
             "printf 'OSREL=%s\\n' \"$(. /etc/os-release 2>/dev/null; echo $PRETTY_NAME)\"; printf 'USER=%s\\n' \"$(id -un 2>/dev/null)\"; printf 'UID=%s\\n' \"$(id -u 2>/dev/null)\"; "
             "printf 'PIDIN=%s\\n' \"$(pidin info 2>/dev/null | head -1)\"")


def gather_facts(target_id: int) -> dict[str, Any]:
    r = ssh.exec(target_id, FACTS_CMD, timeout=15)
    f = {}
    for ln in r["stdout"].splitlines():
        if "=" in ln:
            k, v = ln.split("=", 1)
            f[k] = v.strip()
    ident = caps.identify_from_runtime(f.get("MODEL"), f.get("UNAME_M"), f.get("PIDIN") or f.get("OSREL"))
    if f.get("UNAME_S", "").upper() == "QNX" and not ident:
        ident = {"board_id": "qnx8", "model": None, "basis": "uname -s reports QNX"}
    return {"os": f.get("UNAME_S") or None, "arch": f.get("UNAME_M") or None, "kernel": f.get("UNAME_R") or None, "hostname": f.get("HOSTNAME") or None, "model": f.get("MODEL") or None,
            "os_release": f.get("OSREL") or None, "user": f.get("USER") or None, "uid": f.get("UID") or None, "is_qnx": f.get("UNAME_S", "").upper() == "QNX", "identified": ident}


def connect(target_id: int, accept_host_key: bool = False) -> dict[str, Any]:
    t = tg.get(target_id)
    if not t:
        raise SSHError("target_not_found", "target not found", 404)
    try:
        ssh.client(target_id, accept_host_key)
    except SSHError as e:
        audit.log("device.connect", t.name, ok=False, code=e.code)
        raise
    facts = gather_facts(target_id)
    if facts["identified"] and not t.board_id:  # remember what the device itself told us
        with db.session() as s:
            row = s.get(db.Target, target_id)
            row.board_id = facts["identified"]["board_id"]
    audit.log("device.connect", t.name, host=t.host, os=facts["os"])
    return {"connected": True, "facts": facts, "connected_at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}


def disconnect(target_id: int) -> dict[str, Any]:
    t = tg.get(target_id)
    ssh.disconnect(target_id)
    audit.log("device.disconnect", t.name if t else str(target_id))
    return {"connected": False}


def status(target_id: int) -> dict[str, Any]:
    return {"target_id": target_id, "connected": ssh.is_connected(target_id)}
