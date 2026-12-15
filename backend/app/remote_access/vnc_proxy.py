"""Remote desktop: detect VNC/graphical availability over SSH and tunnel RFB to the browser (noVNC) through the backend.

The VNC port is never exposed: the backend opens an SSH direct-tcpip channel to 127.0.0.1:<port> *on the device* and
relays it over an authenticated localhost WebSocket. The VNC server's own password/authentication is still performed by noVNC."""
from __future__ import annotations

import asyncio
import re
import secrets
import threading
import time
from typing import Any

import paramiko

from ..utils import audit
from .ssh_manager import SSHError, ssh

SESSIONS: dict[str, dict[str, Any]] = {}

DETECT = r"""
echo '##LISTEN'; (ss -ltnH 2>/dev/null || netstat -ltn 2>/dev/null) | grep -E ':59[0-9]{2}\b';
for f in /proc/net/tcp /proc/net/tcp6; do [ -r $f ] && awk 'NR>1 && $4=="0A"{print substr($2,index($2,":")+1)}' $f; done | while read h; do printf ':%d\n' 0x$h; done | grep -E ':59[0-9]{2}$' ;
echo '##PROCS'; ps -eo comm,args 2>/dev/null | grep -E 'wayvnc|Xvnc|Xtigervnc|x11vnc|vncserver|vino-server|vncagent|rfbVncServer' | grep -v grep ;
echo '##GRAPHICAL'; ps -eo comm 2>/dev/null | grep -E '^(Xorg|Xvfb|Xwayland|labwc|wayfire|weston|sway|gnome-shell|kwin_wayland|kwin_x11|lxsession|xfce4-session|openbox|plasmashell)$' | sort -u ;
echo '##TARGET'; systemctl get-default 2>/dev/null ;
echo '##SESSIONTYPE'; loginctl list-sessions --no-legend 2>/dev/null | awk '{print $1}' | while read s; do loginctl show-session "$s" -p Type -p Active 2>/dev/null | tr '\n' ' '; echo; done ;
echo '##TOOLS'; for t in wayvnc x11vnc vncserver tigervncserver vncserver-virtual raspi-config; do p=$(command -v $t 2>/dev/null); [ -n "$p" ] && echo "$t=$p"; done ;
echo '##END'
"""


def detect(target_id: int) -> dict[str, Any]:
    r = ssh.exec(target_id, DETECT, timeout=20)
    sections: dict[str, list[str]] = {}
    cur = None
    for ln in r["stdout"].splitlines():
        if ln.startswith("##"):
            cur = ln[2:]
            sections[cur] = []
        elif cur:
            sections[cur].append(ln.rstrip())
    ports = sorted({int(m.group(1)) for ln in sections.get("LISTEN", []) for m in [re.search(r":(59\d\d)\b", ln)] if m})
    procs = sections.get("PROCS", [])
    graphical_procs = [x.strip() for x in sections.get("GRAPHICAL", []) if x.strip()]
    target = (sections.get("TARGET") or [""])[0].strip()
    sess = " ".join(sections.get("SESSIONTYPE", []))
    tools = dict(x.split("=", 1) for x in sections.get("TOOLS", []) if "=" in x)
    graphical = bool(graphical_procs) or "Type=x11" in sess or "Type=wayland" in sess
    headless_hint = target == "multi-user.target" and not graphical_procs
    server = next((n for n in ("wayvnc", "x11vnc", "Xtigervnc", "Xvnc", "vino-server") if any(n in p for p in procs)), None)
    state = "ready" if ports else ("no_vnc_server" if graphical else "no_graphical_session")
    instr: list[str] = []
    if state == "no_graphical_session":
        instr = ["No graphical session was detected" + (" (system default target is multi-user: Raspberry Pi OS Lite or a headless install)." if headless_hint else "."),
                 "Remote desktop needs a desktop environment. Options: install Raspberry Pi OS with desktop, or install a desktop (e.g. 'sudo apt install raspberrypi-ui-mods' on Raspberry Pi OS Lite) and boot into it.",
                 "Alternatively run a virtual desktop server (e.g. TigerVNC 'vncserver') to get a desktop without a monitor; PocketLink can tunnel it once it listens on port 5901+.",
                 "QNX targets and microcontrollers have no desktop by default - use the Terminal."]
    elif state == "no_vnc_server":
        instr = ["A graphical session is running but no VNC server is listening on ports 5900-5999.",
                 "Raspberry Pi OS Bookworm (Wayland/labwc): enable WayVNC - 'sudo raspi-config' > Interface Options > VNC, or 'sudo apt install wayvnc' and start it; set a password/authentication in its config.",
                 "X11 desktops: install x11vnc ('sudo apt install x11vnc') and run 'x11vnc -display :0 -auth guess -forever -usepw' (keeps it password protected).",
                 "PocketLink does not install packages for you: use Package Manager (explicit approval) or the terminal.",
                 "Never run a VNC server without a password; PocketLink only reaches it through the SSH tunnel but the server must still authenticate."]
    return {"state": state, "listening_ports": ports, "server": server, "graphical_session": graphical, "graphical_processes": graphical_procs, "default_target": target or None,
            "tools_installed": tools, "instructions": instr, "raw_processes": procs[:5]}


def create(target_id: int, port: int = 5900) -> dict[str, Any]:
    if not 5900 <= port <= 5999 and port not in (5800, 5801):
        raise SSHError("bad_request", "VNC port must be 5900-5999", 400)
    c = ssh.client(target_id)
    # verify the port is reachable on the device before handing out a session
    try:
        ch = c.get_transport().open_channel("direct-tcpip", ("127.0.0.1", port), ("127.0.0.1", 0), timeout=5)
        ch.close()
    except (paramiko.ChannelException, paramiko.SSHException, OSError) as e:
        raise SSHError("vnc_unreachable", f"nothing is listening on 127.0.0.1:{port} on the device ({e}). Run the detection for setup instructions.", 409)
    sid = secrets.token_urlsafe(18)
    SESSIONS[sid] = {"id": sid, "target_id": target_id, "port": port, "created": time.time(), "open": False, "bytes_up": 0, "bytes_down": 0}
    audit.log("vnc.create", str(target_id), port=port)
    return {"session_id": sid, "port": port}


def close(sid: str) -> bool:
    s = SESSIONS.pop(sid, None)
    if s and s.get("_closer"):
        try:
            s["_closer"]()
        except Exception:  # noqa: BLE001
            pass
    return bool(s)


async def serve(ws, sid: str) -> None:  # noqa: ANN001
    s = SESSIONS.get(sid)
    if not s or s["open"]:
        await ws.close(code=4404)
        return
    offered = ws.headers.get("sec-websocket-protocol", "")
    await ws.accept(subprotocol="binary" if "binary" in offered else None)
    s["open"] = True
    loop = asyncio.get_running_loop()
    q: asyncio.Queue = asyncio.Queue()
    stop = threading.Event()
    chan = None
    try:
        c = ssh.client(s["target_id"])
        chan = c.get_transport().open_channel("direct-tcpip", ("127.0.0.1", s["port"]), ("127.0.0.1", 0), timeout=8)
        chan.settimeout(0.3)
        s["_closer"] = chan.close

        def reader() -> None:
            while not stop.is_set():
                try:
                    d = chan.recv(65536)
                except TimeoutError:
                    continue
                except OSError:
                    break
                if not d:
                    break
                loop.call_soon_threadsafe(q.put_nowait, d)
            loop.call_soon_threadsafe(q.put_nowait, None)
        threading.Thread(target=reader, daemon=True).start()

        async def pump_out() -> None:
            while True:
                d = await q.get()
                if d is None:
                    await ws.close(code=1000)
                    return
                s["bytes_down"] += len(d)
                await ws.send_bytes(d)
        out_task = asyncio.create_task(pump_out())
        while not out_task.done():
            rx = asyncio.create_task(ws.receive_bytes())
            done, _ = await asyncio.wait({rx, out_task}, return_when=asyncio.FIRST_COMPLETED)
            if rx not in done:
                rx.cancel()
                break
            data = rx.result()
            s["bytes_up"] += len(data)
            await asyncio.to_thread(chan.sendall, data)
        out_task.cancel()
    except Exception:  # noqa: BLE001 - disconnects, tunnel failures
        pass
    finally:
        stop.set()
        try:
            chan and chan.close()
        except Exception:  # noqa: BLE001
            pass
        SESSIONS.pop(sid, None)
        audit.log("vnc.close", str(s["target_id"]), bytes_up=s["bytes_up"], bytes_down=s["bytes_down"])
