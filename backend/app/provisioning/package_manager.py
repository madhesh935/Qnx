"""Remote package management through the device's OWN package manager. Install/remove need explicit confirmation and (if not root) a sudo password."""
from __future__ import annotations

import re
import shlex
from typing import Any

from ..remote_access.ssh_manager import ssh
from ..utils import audit

PKG = re.compile(r"^[A-Za-z0-9][A-Za-z0-9+.\-_:]{0,100}$")
MANAGERS = ["apt-get", "dnf", "yum", "pacman", "opkg", "apk"]


class PkgError(Exception):
    def __init__(self, status: int, msg: str):
        super().__init__(msg)
        self.status, self.msg = status, msg


def detect(target_id: int) -> str | None:
    w = ssh.which(target_id, *MANAGERS)
    return next((m for m in MANAGERS if w.get(m)), None)


def _need(target_id: int) -> str:
    m = detect(target_id)
    if not m:
        raise PkgError(409, "No supported package manager found (apt, dnf, yum, pacman, opkg, apk). QNX and microcontroller targets are not managed here.")
    return m


def installed(target_id: int, limit: int = 3000) -> dict[str, Any]:
    m = _need(target_id)
    cmd = {"apt-get": "dpkg-query -W -f='${Package}\\t${Version}\\t${Status}\\n' | grep 'install ok installed' | cut -f1,2", "dnf": "rpm -qa --qf '%{NAME}\\t%{VERSION}-%{RELEASE}\\n'",
           "yum": "rpm -qa --qf '%{NAME}\\t%{VERSION}-%{RELEASE}\\n'", "pacman": "pacman -Q | tr ' ' '\\t'", "opkg": "opkg list-installed | sed 's/ - /\\t/'", "apk": "apk info -v | sed 's/-\\([0-9]\\)/\\t\\1/'"}[m]
    r = ssh.exec(target_id, cmd, timeout=60)
    rows = [{"name": p[0], "version": p[1] if len(p) > 1 else ""} for p in (ln.split("\t") for ln in r["stdout"].splitlines()) if p and p[0]]
    return {"manager": m, "count": len(rows), "packages": rows[:limit]}


def search(target_id: int, query: str) -> dict[str, Any]:
    m = _need(target_id)
    if not re.fullmatch(r"[A-Za-z0-9+.\-_ ]{2,60}", query):
        raise PkgError(400, "search query must be 2-60 characters (letters, digits, + . - _ space)")
    q = shlex.quote(query)
    cmd = {"apt-get": f"apt-cache search {q} | head -n 100", "dnf": f"dnf -q search {q} | head -n 100", "yum": f"yum -q search {q} | head -n 100", "pacman": f"pacman -Ss {q} | head -n 200",
           "opkg": f"opkg find {q} | head -n 100", "apk": f"apk search -v {q} | head -n 100"}[m]
    r = ssh.exec(target_id, cmd, timeout=60)
    return {"manager": m, "query": query, "results": [ln for ln in r["stdout"].splitlines() if ln.strip()], "stderr": r["stderr"][:300] if r["exit_code"] else ""}


def operation(target_id: int, op: str, packages: list[str], confirm: bool, sudo_password: str | None, target_name: str = "") -> dict[str, Any]:
    m = _need(target_id)
    if op not in ("install", "remove"):
        raise PkgError(400, "op must be install or remove")
    if not packages or not all(PKG.fullmatch(p) for p in packages):
        raise PkgError(400, "invalid package name")
    if not confirm:
        raise PkgError(428, f"{op.title()} of {', '.join(packages)} changes the device and needs your explicit approval.")
    pk = " ".join(shlex.quote(p) for p in packages)
    cmd = {"apt-get": f"DEBIAN_FRONTEND=noninteractive apt-get {op} -y {pk}", "dnf": f"dnf {op} -y {pk}", "yum": f"yum {op} -y {pk}", "pacman": f"pacman -{'S' if op == 'install' else 'R'} --noconfirm {pk}",
           "opkg": f"opkg {op} {pk}", "apk": f"apk {'add' if op == 'install' else 'del'} {pk}"}[m]
    r = ssh.exec(target_id, cmd, timeout=900, use_sudo=True, sudo_password=sudo_password)
    audit.log(f"package.{op}", target_name, packages=packages, manager=m, exit_code=r["exit_code"])
    if r.get("auth_required"):
        raise PkgError(401, "sudo needs a (correct) password for this account")
    return {"manager": m, "op": op, "packages": packages, "exit_code": r["exit_code"], "success": r["exit_code"] == 0, "output": (r["stdout"] + r["stderr"])[-12000:], "command": cmd}
