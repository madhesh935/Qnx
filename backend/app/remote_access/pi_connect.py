"""Raspberry Pi Connect (official service) - status, install guidance and the documented `rpi-connect` CLI.

PocketLink never touches Raspberry Pi account credentials and never uses private APIs: sign-in is performed by the device's own
`rpi-connect signin` flow in the user's browser; remote desktop/shell sessions are opened in the OFFICIAL web interface
(https://connect.raspberrypi.com) in the system browser. This is internet-based access and is independent of USB/offline access."""
from __future__ import annotations

import re
from typing import Any

from ..utils import audit
from .ssh_manager import ssh

OFFICIAL_URL = "https://connect.raspberrypi.com"
DOCS_URL = "https://www.raspberrypi.com/documentation/services/connect.html"
ACTIONS = {"on": "rpi-connect on", "off": "rpi-connect off", "signin": "rpi-connect signin", "signout": "rpi-connect signout", "doctor": "rpi-connect doctor",
           "screenshare_on": "rpi-connect screenshare on", "screenshare_off": "rpi-connect screenshare off", "shell_on": "rpi-connect shell on", "shell_off": "rpi-connect shell off"}


def status(target_id: int) -> dict[str, Any]:
    r = ssh.exec(target_id, "command -v rpi-connect; echo '##STATUS'; rpi-connect status 2>&1; echo '##PKG'; dpkg-query -W -f='${Package} ${Version}\\n' 'rpi-connect*' 2>/dev/null; "
                            "echo '##DESKTOP'; ps -eo comm | grep -cE '^(wayfire|labwc|Xorg|lxsession)$'", timeout=20)
    sec: dict[str, list[str]] = {"BIN": []}
    cur = "BIN"
    for ln in r["stdout"].splitlines():
        if ln.startswith("##"):
            cur = ln[2:]
            sec[cur] = []
        else:
            sec[cur].append(ln)
    binary = (sec["BIN"] or [""])[0].strip() or None
    pkgs = [p for p in sec.get("PKG", []) if p.strip()]
    desktop = int((sec.get("DESKTOP") or ["0"])[0].strip() or 0) > 0
    out = "\n".join(sec.get("STATUS", [])).strip()
    return {"installed": bool(binary), "binary": binary, "packages": pkgs, "raw_status": out if binary else None, "graphical_session": desktop,
            "signed_in_hint": bool(re.search(r"signed in|connected", out, re.I)) if binary else None,
            "install_guidance": [] if binary else [
                "Raspberry Pi Connect is an official Raspberry Pi service for internet-based remote desktop and shell. It is optional; USB/LAN access works without it.",
                f"Desktop images: 'sudo apt update && sudo apt install rpi-connect'   |   Lite images: 'sudo apt install rpi-connect-lite' (shell only, no screen sharing).",
                "Then press Sign in below, open the printed link in your browser and authenticate with your own Raspberry Pi ID.",
                "Requires Raspberry Pi OS Bookworm or newer and an internet connection on the device.", f"Documentation: {DOCS_URL}"],
            "official_url": OFFICIAL_URL, "docs_url": DOCS_URL,
            "access_scope": "internet via Raspberry Pi Connect (relay/peer-to-peer); NOT the local USB link"}


def action(target_id: int, name: str, target_name: str = "") -> dict[str, Any]:
    if name not in ACTIONS:
        raise KeyError(name)
    r = ssh.exec(target_id, ACTIONS[name], timeout=30)
    text = (r["stdout"] + "\n" + r["stderr"]).strip()
    urls = re.findall(r"https?://\S+", text)
    audit.log("piconnect." + name, target_name, exit_code=r["exit_code"])
    return {"action": name, "exit_code": r["exit_code"], "output": text, "urls": urls, "hint": "Open the link in your browser and sign in with your own Raspberry Pi ID." if urls else None}


TROUBLESHOOTING = [
    "Run 'doctor' to let the device check its own configuration and connectivity.",
    "The device needs outbound internet access; it must reach connect.raspberrypi.com.",
    "Screen sharing requires a Wayland desktop session (Bookworm 'labwc'/'wayfire'); Lite images support remote shell only.",
    "If 'on' fails, the user service may need a login session: log in once on the device (or enable lingering) so the user service can run.",
    "Local USB access (Terminal, Remote Desktop, Files) is unaffected by Raspberry Pi Connect and works offline.",
]
