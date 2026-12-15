"""Interactive terminal sessions: SSH PTY (Paramiko) or serial console (PySerial) bridged to a WebSocket (xterm.js).

Authorization: a session is created through an authenticated REST call and receives a random id; the WebSocket accepts only
a live session id (plus the per-run token). Sessions are removed when the socket closes."""
from __future__ import annotations

import asyncio
import json
import secrets
import threading
import time
from pathlib import Path
from typing import Any

import serial

from .. import config
from ..utils import audit
from .ssh_manager import SSHError, ssh

SESSIONS: dict[str, dict[str, Any]] = {}


def list_shells(target_id: int) -> list[str]:
    try:
        r = ssh.exec(target_id, "cat /etc/shells 2>/dev/null | grep -v '^#'", timeout=8)
        return [x.strip() for x in r["stdout"].splitlines() if x.strip().startswith("/")]
    except SSHError:
        return []


def create(kind: str, target_id: int | None = None, port: str | None = None, baud: int = 115200, shell: str | None = None, cols: int = 100, rows: int = 30,
           log: bool = True, accept_host_key: bool = False) -> dict[str, Any]:
    if kind == "ssh":
        if target_id is None:
            raise SSHError("bad_request", "target_id required", 400)
        ssh.client(target_id, accept_host_key)  # fail fast (host key / auth / network) with a proper REST error
        if shell:
            allowed = list_shells(target_id)
            if allowed and shell not in allowed:
                raise SSHError("bad_shell", f"{shell} is not listed in /etc/shells", 400)
    elif kind == "serial":
        if not port:
            raise SSHError("bad_request", "port required", 400)
    else:
        raise SSHError("bad_request", "kind must be ssh or serial", 400)
    sid = secrets.token_urlsafe(18)
    logfile = None
    if log:
        d = config.DATA_DIR / "sessions"
        d.mkdir(parents=True, exist_ok=True)
        logfile = d / f"terminal-{time.strftime('%Y%m%d-%H%M%S')}-{sid[:6]}.log"
    SESSIONS[sid] = {"id": sid, "kind": kind, "target_id": target_id, "port": port, "baud": baud, "shell": shell, "cols": cols, "rows": rows, "log": str(logfile) if logfile else None,
                     "created": time.time(), "open": False}
    audit.log("terminal.create", str(target_id or port), kind=kind, shell=shell)
    return {"session_id": sid, "kind": kind, "log_file": str(logfile) if logfile else None}


def close(sid: str) -> bool:
    s = SESSIONS.pop(sid, None)
    if s and s.get("_closer"):
        try:
            s["_closer"]()
        except Exception:  # noqa: BLE001
            pass
    return bool(s)


def close_for_target(target_id: int) -> int:
    ids = [k for k, v in SESSIONS.items() if v.get("target_id") == target_id]
    for k in ids:
        close(k)
    return len(ids)


async def serve(ws, sid: str) -> None:  # noqa: ANN001
    s = SESSIONS.get(sid)
    if not s or s["open"]:
        await ws.close(code=4404)
        return
    await ws.accept()
    s["open"] = True
    loop = asyncio.get_running_loop()
    q: asyncio.Queue = asyncio.Queue()
    stop = threading.Event()
    logf = open(s["log"], "ab") if s["log"] else None
    if logf:
        try:
            Path(s["log"]).chmod(0o600)
        except OSError:
            pass
    chan = ser = None
    try:
        if s["kind"] == "ssh":
            c = ssh.client(s["target_id"])
            tr = c.get_transport()
            chan = tr.open_session()
            chan.get_pty(term="xterm-256color", width=s["cols"], height=s["rows"])
            if s["shell"]:
                chan.exec_command(s["shell"])
            else:
                chan.invoke_shell()
            chan.settimeout(0.2)
            s["_closer"] = chan.close

            def reader() -> None:
                while not stop.is_set():
                    try:
                        data = chan.recv(8192)
                    except TimeoutError:
                        continue
                    except OSError:
                        break
                    if not data:
                        break
                    loop.call_soon_threadsafe(q.put_nowait, data)
                loop.call_soon_threadsafe(q.put_nowait, None)
            writer = lambda b: chan.send(b)  # noqa: E731
            resize = lambda cols, rows: chan.resize_pty(width=cols, height=rows)  # noqa: E731
        else:
            ser = serial.Serial(s["port"], s["baud"], timeout=0.1)
            s["_closer"] = ser.close

            def reader() -> None:
                while not stop.is_set():
                    try:
                        data = ser.read(4096)
                    except (serial.SerialException, OSError):
                        break
                    if data:
                        loop.call_soon_threadsafe(q.put_nowait, data)
                loop.call_soon_threadsafe(q.put_nowait, None)
            writer = lambda b: ser.write(b)  # noqa: E731
            resize = lambda cols, rows: None  # noqa: E731
        await ws.send_text(json.dumps({"type": "ready", "kind": s["kind"], "log_file": s["log"]}))
        threading.Thread(target=reader, daemon=True).start()

        async def pump_out() -> None:
            while True:
                d = await q.get()
                try:
                    if d is None:
                        await ws.send_text(json.dumps({"type": "closed"}))
                        return
                    if logf:
                        logf.write(d)
                        logf.flush()
                    await ws.send_bytes(d)
                except Exception:  # noqa: BLE001 - client already gone
                    return

        out_task = asyncio.create_task(pump_out())
        while not out_task.done():
            rx = asyncio.create_task(ws.receive_text())
            done, _ = await asyncio.wait({rx, out_task}, return_when=asyncio.FIRST_COMPLETED)
            if rx not in done:
                rx.cancel()
                break
            try:
                m = json.loads(rx.result())
            except ValueError:
                continue
            if m.get("type") == "input":
                await asyncio.to_thread(writer, str(m.get("data", "")).encode())
            elif m.get("type") == "resize":
                await asyncio.to_thread(resize, int(m["cols"]), int(m["rows"]))
        out_task.cancel()
    except Exception as e:  # noqa: BLE001 - WebSocketDisconnect, SSH loss, serial errors
        try:
            await ws.send_text(json.dumps({"type": "error", "message": f"{type(e).__name__}: {e}"}))
        except Exception:  # noqa: BLE001
            pass
    finally:
        stop.set()
        if logf:
            logf.close()
        for obj in (chan, ser):
            try:
                obj and obj.close()
            except Exception:  # noqa: BLE001
                pass
        SESSIONS.pop(sid, None)
        audit.log("terminal.close", str(s.get("target_id") or s.get("port")))
