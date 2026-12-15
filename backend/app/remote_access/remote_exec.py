"""Streaming remote command execution (used by remote programming and package operations): live output, stop, logs."""
from __future__ import annotations

import posixpath
import shlex
import threading
import time
from pathlib import Path
from typing import Any

from .. import config
from ..database import db
from ..utils import audit, events
from . import sftp_manager as sm
from .ssh_manager import SSHError, ssh

JOBS: dict[int, dict[str, Any]] = {}
_chans: dict[int, Any] = {}
_ids = [0]
EXCLUDE = {"build", ".git", "node_modules", "__pycache__", "migrated", ".venv"}


def detect_toolchains(target_id: int) -> dict[str, Any]:
    names = ["gcc", "g++", "cc", "make", "cmake", "python3", "python", "bash", "sh", "node", "arm-none-eabi-gcc", "arduino-cli", "idf.py", "qcc", "git"]
    found = ssh.which(target_id, *names)
    arch = ssh.exec(target_id, "uname -m", timeout=8)["stdout"].strip()
    return {"tools": found, "arch": arch, "can_compile_c": bool(found.get("gcc") or found.get("cc") or found.get("qcc")), "can_compile_cpp": bool(found.get("g++")),
            "can_run_python": bool(found.get("python3") or found.get("python"))}


def sync_project(target_id: int, project_dir: Path, remote_dir: str, on_progress=None) -> dict[str, Any]:
    remote_dir = sm._rpath(remote_dir)
    c = ssh.client(target_id)
    s = c.open_sftp()
    n = size = 0
    try:
        remote_dir = sm.expand(s, remote_dir)
        sm._mkdirs(s, remote_dir)
        for p in sorted(project_dir.rglob("*")):
            rel = p.relative_to(project_dir)
            if any(x in EXCLUDE for x in rel.parts) or not p.is_file():
                continue
            dest = posixpath.join(remote_dir, *rel.parts)
            sm._mkdirs(s, posixpath.dirname(dest))
            s.put(str(p), dest)
            n += 1
            size += p.stat().st_size
            if on_progress:
                on_progress(str(rel))
    finally:
        s.close()
    return {"files": n, "bytes": size, "remote_dir": remote_dir}


def start(target_id: int, command: str, cwd: str, title: str = "", project_id: int | None = None, sudo_password: str | None = None, use_sudo: bool = False) -> dict[str, Any]:
    if not command.strip() or "\x00" in command:
        raise SSHError("bad_request", "empty command", 400)
    cwd = sm._rpath(cwd)
    _ids[0] += 1
    jid = _ids[0]
    rec = db.add_record("remote_exec", {"target_id": target_id, "command": command, "cwd": cwd, "title": title, "output": [], "exit_code": None}, project_id=project_id, status="running", provenance="device")
    JOBS[jid] = {"id": jid, "record_id": rec["id"], "target_id": target_id, "status": "running", "command": command, "lines": [], "exit_code": None, "started": time.time(), "pidfile": f"/tmp/pocketlink-run-{jid}.pid"}
    threading.Thread(target=_run, args=(jid, target_id, command, cwd, sudo_password, use_sudo), daemon=True).start()
    audit.log("remote.exec", str(target_id), command=command[:200], cwd=cwd)
    return JOBS[jid]


def _run(jid: int, target_id: int, command: str, cwd: str, sudo_password: str | None, use_sudo: bool) -> None:
    j = JOBS[jid]
    code = None
    try:
        c = ssh.client(target_id)
        chan = c.get_transport().open_session()
        chan.set_combine_stderr(True)
        _chans[jid] = chan
        q = shlex.quote
        cd = '"$HOME"' if cwd == "~" else f'"$HOME"/{q(cwd[2:])}' if cwd.startswith("~/") else q(cwd)
        inner = f"cd {cd} && echo $$ > {j['pidfile']} && exec sh -c {q(command)}"
        wrapped = f"sh -c {q(inner)}"
        stdin = None
        if use_sudo:
            wrapped = f"sudo -S -p '' sh -c {q(inner)}"
            stdin = (sudo_password or "") + "\n"
        chan.exec_command(wrapped)
        if stdin:
            chan.send(stdin)
        buf = b""
        chan.settimeout(0.5)
        while True:
            try:
                d = chan.recv(4096)
                if not d:
                    break
                buf += d
                while b"\n" in buf:
                    ln, buf = buf.split(b"\n", 1)
                    text = ln.decode(errors="replace").rstrip("\r")
                    j["lines"].append(text)
                    events.publish("exec.line", job=jid, line=text)
            except TimeoutError:
                if chan.exit_status_ready() and not chan.recv_ready():
                    break
            except OSError:
                break
        if buf:
            text = buf.decode(errors="replace")
            j["lines"].append(text)
            events.publish("exec.line", job=jid, line=text)
        code = chan.recv_exit_status() if chan.exit_status_ready() else None
        j["exit_code"] = code   # publish the exit code BEFORE the terminal status so pollers never see status without it
        j["status"] = "stopped" if j.get("stopping") else ("success" if code == 0 else "failed")
    except Exception as e:  # noqa: BLE001
        j["lines"].append(f"[pocketlink] {type(e).__name__}: {e}")
        j["status"] = "failed"
    finally:
        j["exit_code"] = code
        _chans.pop(jid, None)
        out = j["lines"][-5000:]
        db.update_record(j["record_id"], data={"target_id": target_id, "command": command, "cwd": cwd, "output": out, "exit_code": code, "duration_s": round(time.time() - j["started"], 2)}, status=j["status"])
        config.ensure_dirs()
        d = config.DATA_DIR / "sessions"
        d.mkdir(parents=True, exist_ok=True)
        (d / f"exec-{j['record_id']}.log").write_text("\n".join(out))
        events.publish("exec.done", job=jid, status=j["status"], exit_code=code)


def stop(jid: int) -> bool:
    j = JOBS.get(jid)
    if not j or j["status"] != "running":
        return False
    j["stopping"] = True
    try:
        ssh.exec(j["target_id"], f"kill -TERM $(cat {j['pidfile']}) 2>/dev/null; sleep 0.5; kill -KILL $(cat {j['pidfile']}) 2>/dev/null; rm -f {j['pidfile']}", timeout=10)
    except SSHError:
        pass
    ch = _chans.get(jid)
    if ch:
        try:
            ch.close()
        except Exception:  # noqa: BLE001
            pass
    return True
