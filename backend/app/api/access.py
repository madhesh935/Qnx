"""Device access API: USB discovery/direct connect, sessions (terminal, VNC), files, Pi Connect, remote execution, audit."""
from __future__ import annotations

import time
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request, WebSocket
from pydantic import BaseModel, Field

from ..database import db
from ..devices import capability_detector as caps
from ..devices import connection_manager, device_registry, discovery
from ..remote_access import pi_connect, remote_exec, sftp_manager as sm, terminal_manager, usb_network, vnc_proxy
from ..remote_access.ssh_manager import SSHError, ssh
from ..adapters import adapter_for
from ..services import targets as tg
from ..services import workspace as ws
from ..utils import audit
from ..utils.wsauth import guard

router = APIRouter()


def _t(tid: int):
    t = tg.get(tid)
    if not t:
        raise HTTPException(404, "device not found")
    return t


# ---------------------------------------------------------------- USB discovery / direct connect
@router.get("/matrix")
def matrix():
    return caps.matrix()


@router.get("/usb/devices")
def usb_devices():
    return discovery.snapshot()


class FindReq(BaseModel):
    interface: str | None = None
    extra_hosts: list[str] = []
    port: int = 22


@router.post("/usb/find-targets")
def find_targets(r: FindReq):
    return usb_network.find_targets(r.interface, r.extra_hosts, r.port)


@router.get("/usb/probe")
def probe(host: str, port: int = 22):
    return usb_network.probe_ssh(host, port, 2.0)


@router.get("/usb/setup/{board_id}")
def usb_setup(board_id: str):
    try:
        return usb_network.setup_instructions(board_id)
    except KeyError:
        raise HTTPException(404, "unknown board")


# ---------------------------------------------------------------- dashboard / connection
@router.get("/dashboard")
def dashboard(probe: bool = True):
    return device_registry.dashboard(probe)


class ConnectReq(BaseModel):
    accept_host_key: bool = False


@router.post("/devices/{tid}/connect")
def connect(tid: int, r: ConnectReq = ConnectReq()):
    res = connection_manager.connect(tid, r.accept_host_key)
    device_registry.FACTS[tid] = res["facts"]
    return res


@router.post("/devices/{tid}/disconnect")
def disconnect(tid: int):
    n = terminal_manager.close_for_target(tid)
    res = connection_manager.disconnect(tid)
    return {**res, "terminal_sessions_closed": n}


@router.get("/devices/{tid}/status")
def dev_status(tid: int):
    return connection_manager.status(tid)


@router.get("/devices/{tid}/adapter")
def dev_adapter(tid: int):
    t = _t(tid)
    bid = t.board_id or device_registry._TYPE_TO_BOARD.get(t.target_type)
    ad = adapter_for(bid, t.target_type)
    return {**ad.describe(), "board_id": bid, "actions": ad.actions(), "monitor_platform": ad.monitor_platform}


class PowerReq(BaseModel):
    action: str
    confirm: bool = False
    sudo_password: str | None = None


@router.post("/devices/{tid}/power")
def power(tid: int, r: PowerReq):
    t = _t(tid)
    ad = adapter_for(t.board_id or device_registry._TYPE_TO_BOARD.get(t.target_type), t.target_type)
    cmd = ad.reboot_command() if r.action == "reboot" else ad.shutdown_command() if r.action == "shutdown" else None
    if r.action not in ("reboot", "shutdown"):
        raise HTTPException(400, "action must be reboot or shutdown")
    if not cmd:
        raise HTTPException(409, f"{r.action} is not supported for this device type")
    if not r.confirm:
        raise HTTPException(428, f"{r.action.title()} {t.name}? This interrupts anything running on the device. Confirm to proceed.")
    audit.log(f"device.{r.action}", t.name)
    res = ssh.exec(tid, cmd, timeout=15, use_sudo=True, sudo_password=r.sudo_password)
    if res.get("auth_required"):
        raise HTTPException(401, "sudo needs a (correct) password for this account")
    ssh.disconnect(tid)
    terminal_manager.close_for_target(tid)
    return {"requested": r.action, "exit_code": res["exit_code"], "note": "The connection normally drops as the device goes down."}


# ---------------------------------------------------------------- terminal / VNC sessions
class TermReq(BaseModel):
    kind: str = "ssh"
    target_id: int | None = None
    port: str | None = None
    baud: int = 115200
    shell: str | None = None
    cols: int = 100
    rows: int = 30
    log: bool = True
    accept_host_key: bool = False


@router.post("/sessions/terminal")
def term_create(r: TermReq):
    return terminal_manager.create(r.kind, r.target_id, r.port, r.baud, r.shell, r.cols, r.rows, r.log, r.accept_host_key)


@router.delete("/sessions/terminal/{sid}")
def term_close(sid: str):
    return {"closed": terminal_manager.close(sid)}


@router.get("/terminal/shells/{tid}")
def shells(tid: int):
    return {"shells": terminal_manager.list_shells(tid)}


@router.websocket("/ws/terminal/{sid}")
async def ws_terminal(ws_: WebSocket, sid: str):
    if not await guard(ws_):
        return
    await terminal_manager.serve(ws_, sid)


@router.get("/vnc/{tid}/detect")
def vnc_detect(tid: int):
    return vnc_proxy.detect(tid)


class VncReq(BaseModel):
    target_id: int
    port: int = 5900


@router.post("/sessions/vnc")
def vnc_create(r: VncReq):
    return vnc_proxy.create(r.target_id, r.port)


@router.delete("/sessions/vnc/{sid}")
def vnc_close(sid: str):
    return {"closed": vnc_proxy.close(sid)}


@router.get("/sessions")
def sessions():
    return {"terminal": [{k: v for k, v in s.items() if not k.startswith("_")} for s in terminal_manager.SESSIONS.values()],
            "vnc": [{k: v for k, v in s.items() if not k.startswith("_")} for s in vnc_proxy.SESSIONS.values()]}


@router.websocket("/ws/vnc/{sid}")
async def ws_vnc(ws_: WebSocket, sid: str):
    if not await guard(ws_):
        return
    await vnc_proxy.serve(ws_, sid)


# ---------------------------------------------------------------- files
@router.get("/files/local")
def files_local(path: str | None = None):
    return sm.list_local(path)


@router.get("/files/{tid}/list")
def files_list(tid: int, path: str = "~"):
    return sm.list_remote(tid, path)


@router.get("/files/{tid}/props")
def files_props(tid: int, path: str):
    return sm.properties(tid, path)


@router.get("/files/{tid}/read")
def files_read(tid: int, path: str):
    return sm.read_text(tid, path)


class WriteReq(BaseModel):
    path: str
    content: str


@router.put("/files/{tid}/write")
def files_write(tid: int, r: WriteReq):
    return sm.write_text(tid, r.path, r.content)


class PathReq(BaseModel):
    path: str
    new_path: str | None = None
    mode: str | None = None
    confirm: bool = False


@router.post("/files/{tid}/mkdir")
def files_mkdir(tid: int, r: PathReq):
    sm.mkdir(tid, r.path)
    return {"created": r.path}


@router.post("/files/{tid}/rename")
def files_rename(tid: int, r: PathReq):
    if not r.new_path:
        raise HTTPException(400, "new_path required")
    sm.rename(tid, r.path, r.new_path)
    return {"renamed": r.new_path}


@router.post("/files/{tid}/chmod")
def files_chmod(tid: int, r: PathReq):
    sm.chmod(tid, r.path, r.mode or "")
    return {"ok": True}


@router.post("/files/{tid}/delete")
def files_delete(tid: int, r: PathReq):
    sm.delete(tid, r.path, r.confirm, _t(tid).name)
    return {"deleted": r.path}


@router.get("/files/{tid}/search")
def files_search(tid: int, q: str, root: str = "~"):
    return {"results": sm.search(tid, root, q)}


class XferReq(BaseModel):
    kind: str
    local: str
    remote: str


@router.post("/files/{tid}/transfer", status_code=202)
def xfer(tid: int, r: XferReq):
    return sm.start_transfer(r.kind, tid, r.local, r.remote)


@router.get("/transfers")
def transfers():
    return [{k: v for k, v in t.items() if not k.startswith("_")} for t in sorted(sm.TRANSFERS.values(), key=lambda x: -x["id"])[:50]]


@router.post("/transfers/{i}/cancel")
def xfer_cancel(i: int):
    if not sm.cancel_transfer(i):
        raise HTTPException(409, "transfer is not running")
    return {"cancelling": i}


# ---------------------------------------------------------------- Raspberry Pi Connect
@router.get("/piconnect/{tid}")
def pic_status(tid: int):
    return {**pi_connect.status(tid), "troubleshooting": pi_connect.TROUBLESHOOTING}


@router.post("/piconnect/{tid}/{act}")
def pic_action(tid: int, act: str):
    try:
        return pi_connect.action(tid, act, _t(tid).name)
    except KeyError:
        raise HTTPException(400, "unknown action")


# ---------------------------------------------------------------- remote programming
@router.get("/exec/{tid}/toolchains")
def exec_tools(tid: int):
    return remote_exec.detect_toolchains(tid)


class SyncReq(BaseModel):
    project_id: int
    target_id: int
    remote_dir: str


@router.post("/exec/sync")
def exec_sync(r: SyncReq):
    p = ws.get_project(r.project_id)
    if not p:
        raise HTTPException(404, "project not found")
    return remote_exec.sync_project(r.target_id, ws.project_dir(p), r.remote_dir)


class RunReq(BaseModel):
    project_id: int | None = None
    target_id: int
    remote_dir: str
    action: str = "run"                # compile | run | compile_run | custom
    command: str | None = None
    sudo_password: str | None = None
    use_sudo: bool = False
    sync: bool = True


def _infer(p, man: dict, action: str, tools: dict) -> str:
    srcs = man.get("sources") or []
    first = srcs[0] if srcs else ""
    py = first.endswith(".py")
    sh = first.endswith(".sh")
    cpp = man.get("language") == "c++" or first.endswith((".cpp", ".cc"))
    cc = ("g++" if cpp else "gcc") if (tools.get("g++" if cpp else "gcc") or tools.get("cc")) else None
    out = f"build/{man.get('output', 'app')}"
    compile_cmd = None
    if not py and not sh:
        if not cc:
            raise HTTPException(409, "no C/C++ compiler found on the device (install build-essential/gcc) - or cross-compile on this computer")
        flags = " ".join(man.get("cflags", []))
        libs = " ".join(f"-l{l}" for l in man.get("libraries", []))
        compile_cmd = f"mkdir -p build && {cc} {flags} {' '.join(srcs)} -o {out} {libs}".replace("  ", " ")
    run_cmd = (f"python3 {first}" if py else f"sh {first}" if sh else f"./{out}")
    if py and not (tools.get("python3") or tools.get("python")):
        raise HTTPException(409, "no Python interpreter on the device")
    return {"compile": compile_cmd or "true", "run": run_cmd, "compile_run": f"{compile_cmd} && {run_cmd}" if compile_cmd else run_cmd}[action]


@router.post("/exec/run", status_code=202)
def exec_run(r: RunReq):
    cmd = r.command
    pid = r.project_id
    if r.action != "custom":
        p = ws.get_project(pid) if pid else None
        if not p:
            raise HTTPException(404, "project required")
        tools = remote_exec.detect_toolchains(r.target_id)["tools"]
        cmd = _infer(p, ws.read_manifest(p), r.action, tools)
        if r.sync:
            remote_exec.sync_project(r.target_id, ws.project_dir(p), r.remote_dir)
    if not cmd:
        raise HTTPException(400, "command required")
    j = remote_exec.start(r.target_id, cmd, r.remote_dir, title=r.action, project_id=pid, sudo_password=r.sudo_password, use_sudo=r.use_sudo)
    return {k: v for k, v in j.items() if k != "lines"} | {"command": cmd}


@router.get("/exec/jobs/{jid}")
def exec_job(jid: int, since: int = 0):
    j = remote_exec.JOBS.get(jid)
    if not j:
        raise HTTPException(404, "job not found")
    return {"id": jid, "status": j["status"], "exit_code": j["exit_code"], "command": j["command"], "lines": j["lines"][since:], "next": len(j["lines"]), "record_id": j["record_id"]}


@router.post("/exec/jobs/{jid}/stop")
def exec_stop(jid: int):
    if not remote_exec.stop(jid):
        raise HTTPException(409, "job is not running")
    return {"stopping": jid}


@router.get("/exec/history")
def exec_history(project_id: int | None = None):
    return db.list_records("remote_exec", project_id, 30)


# ---------------------------------------------------------------- audit
@router.get("/audit")
def audit_log(limit: int = 100):
    return [r["data"] for r in db.list_records("audit", None, min(limit, 500))]
