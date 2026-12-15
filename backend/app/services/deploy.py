"""QNX deployment over SSH/SFTP with explicit step tracking and evidence capture."""
from __future__ import annotations

import json
import posixpath
import re
import shlex
import socket
import threading
import time
from pathlib import Path
from typing import Any

import paramiko

from ..config import EVIDENCE_DIR, ensure_dirs
from ..database import db
from ..toolchains.base import elf_info
from ..toolchains.qnx import ARCHES, QnxToolchain
from ..utils import events
from . import targets as tg

_REMOTE_DIR_OK = re.compile(r"^/[A-Za-z0-9_./-]+$")


class Steps:
    def __init__(self, kind: str, rid: int) -> None:
        self.kind, self.rid, self.items = kind, rid, []

    def add(self, name: str, status: str, detail: str = "") -> dict:
        s = {"name": name, "status": status, "detail": detail, "ts": time.time()}
        self.items.append(s)
        events.publish(f"{self.kind}.step", id=self.rid, step=s)
        return s


def remote_exec_capture(c: paramiko.SSHClient, cmd: str, timeout: float) -> dict[str, Any]:
    t0 = time.monotonic()
    chan = c.get_transport().open_session()
    chan.settimeout(1.0)
    chan.exec_command(cmd)
    out, err = bytearray(), bytearray()
    timed_out = False
    while True:
        got = False
        if chan.recv_ready():
            out += chan.recv(65536); got = True
        if chan.recv_stderr_ready():
            err += chan.recv_stderr(65536); got = True
        if chan.exit_status_ready() and not chan.recv_ready() and not chan.recv_stderr_ready():
            break
        if time.monotonic() - t0 > timeout:
            timed_out = True
            chan.close()
            break
        if not got:
            time.sleep(0.02)
    rc = None if timed_out else chan.recv_exit_status()
    return {"stdout": out.decode(errors="replace"), "stderr": err.decode(errors="replace"), "exit_code": rc, "timed_out": timed_out,
            "duration_s": round(time.monotonic() - t0, 4)}


def deploy_and_run(target_id: int, artifact: Path, args: list[str], remote_dir: str | None, timeout_s: float, expect_arch: str | None,
                   accept_host_key: bool, steps: Steps, fetch: list[str] | None = None, require_qnx_binary: bool = True) -> dict[str, Any]:
    """Core workflow (steps 1-9 of the spec). Returns a result dict; never raises for expected failures."""
    t = tg.get(target_id)
    res: dict[str, Any] = {"target": t.name if t else None, "success": False, "files": {}}
    if not t:
        steps.add("validate connection", "failed", "target not found")
        res["error"] = "target not found"
        return res
    rdir = remote_dir or t.remote_dir
    if not _REMOTE_DIR_OK.match(rdir) or ".." in rdir:
        steps.add("validate remote directory", "failed", f"unsafe remote directory {rdir!r}")
        res["error"] = "remote directory must be an absolute POSIX path of [A-Za-z0-9_./-]"
        return res
    # 1. connection
    try:
        c, hk = tg.connect(t, accept_host_key)
        steps.add("validate connection", "ok", f"SSH to {t.host}:{t.port} (host key {hk['fingerprint']})")
    except tg.HostKeyUnknown as e:
        steps.add("validate connection", "failed", f"host key not trusted yet ({e.fingerprint}); confirm it in Device Manager")
        res["error"] = "host key not trusted"
        return res
    except tg.HostKeyMismatch as e:
        steps.add("validate connection", "failed", "HOST KEY MISMATCH - refusing to connect")
        res["error"] = "host key mismatch"
        return res
    except Exception as e:  # noqa: BLE001
        steps.add("validate connection", "failed", f"{type(e).__name__}: {e}")
        res["error"] = f"connection failed: {e}"
        return res
    try:
        # 2. OS/arch
        sysname = tg.exec_cmd(c, "uname -s")["stdout"].strip()
        machine = tg.exec_cmd(c, "uname -m")["stdout"].strip()
        is_qnx = sysname.upper() == "QNX"
        res["remote"] = {"os": sysname or None, "machine": machine or None, "is_qnx": is_qnx}
        steps.add("verify target OS and architecture", "ok" if sysname else "failed", f"uname -s = {sysname or 'unavailable'}, uname -m = {machine or 'unavailable'}")
        if t.target_type.startswith("qnx") and not is_qnx:
            steps.add("verify QNX identity", "failed", f"registered as QNX but OS reports '{sysname}'. Refusing to deploy a QNX binary.")
            res["error"] = "target is not QNX"
            return res
        cand = tg._ARCH_MAP.get(machine.lower())
        if cand and expect_arch and expect_arch not in cand:
            steps.add("verify architecture", "failed", f"target arch {machine} does not match binary arch {expect_arch}")
            res["error"] = "architecture mismatch"
            return res
        # 3. artifact arch
        info = elf_info(artifact)
        if not info.get("is_elf"):
            steps.add("validate artifact", "failed", "artifact is not an ELF executable")
            res["error"] = "artifact is not ELF"
            return res
        if expect_arch and info["machine"] != ARCHES[expect_arch]["elf_machine"]:
            steps.add("validate artifact", "failed", f"ELF machine {info['machine_name']} != expected {expect_arch}")
            res["error"] = "artifact architecture mismatch"
            return res
        steps.add("validate artifact", "ok", f"ELF {info['machine_name']} {info['class']}-bit")
        # 4-5. upload + chmod
        sftp = c.open_sftp()
        try:
            sftp.stat(rdir)
        except IOError:
            tg.exec_cmd(c, f"mkdir -p {shlex.quote(rdir)}")
        remote_path = posixpath.join(rdir, artifact.name)
        # Upload under a temporary name and rename over the target: overwriting a program that is still running
        # fails on QNX ("OSError: Failure"), but a rename replaces it atomically and leaves the old process alone.
        tmp_path = remote_path + ".pl-new"
        sftp.put(str(artifact), tmp_path)
        sftp.chmod(tmp_path, 0o755)
        try:
            sftp.posix_rename(tmp_path, remote_path)
        except IOError:
            sftp.remove(tmp_path)
            raise
        steps.add("transfer binary (SFTP)", "ok", f"{artifact.name} -> {remote_path}")
        sftp.chmod(remote_path, 0o755)
        steps.add("set executable permission", "ok", "chmod 755")
        # 6-8. execute
        cmd = f"cd {shlex.quote(rdir)} && {shlex.quote(remote_path)} " + " ".join(shlex.quote(a) for a in args)
        steps.add("execute", "running", cmd)
        r = remote_exec_capture(c, cmd, timeout_s)
        res.update(stdout=r["stdout"], stderr=r["stderr"], exit_code=r["exit_code"], timed_out=r["timed_out"], duration_s=r["duration_s"], command=cmd)
        steps.add("capture output and exit status", "ok" if r["exit_code"] is not None else "failed",
                  f"exit status {r['exit_code']}" if not r["timed_out"] else f"timed out after {timeout_s}s")
        for rf in (fetch or []):
            local = EVIDENCE_DIR / f"fetched-{int(time.time()*1000)}-{posixpath.basename(rf)}"
            try:
                ensure_dirs()
                sftp.get(rf, str(local))
                res["files"][rf] = local.read_text(errors="replace")
                steps.add(f"fetch {posixpath.basename(rf)}", "ok", f"{local.stat().st_size} bytes")
            except IOError as e:
                steps.add(f"fetch {posixpath.basename(rf)}", "failed", str(e))
        res["success"] = r["exit_code"] == 0 and not r["timed_out"]
        sftp.close()
    except (paramiko.SSHException, OSError, EOFError) as e:
        steps.add("remote operation", "failed", f"{type(e).__name__}: {e}")
        res["error"] = str(e)
    finally:
        c.close()
    return res


def start_deploy(build_id: int, target_id: int, remote_dir: str | None, args: list[str], timeout_s: float, accept_host_key: bool) -> dict:
    b = db.get_record(build_id, "build")
    if not b:
        raise KeyError("build not found")
    d = b["data"]
    if b["status"] != "success" or not d.get("artifact_path"):
        raise ValueError("build did not succeed; nothing to deploy")
    if d.get("toolchain") != "qnx":
        raise ValueError(f"build used toolchain '{d.get('toolchain')}', not QNX qcc. Refusing to deploy a non-QNX binary to a QNX target.")
    rec = db.add_record("execution", {"build_id": build_id, "target_id": target_id, "args": args, "steps": [], "artifact": d["artifact_path"],
                                      "artifact_sha256": d.get("artifact_sha256"), "arch": d.get("arch")}, project_id=b["project_id"], status="running")
    threading.Thread(target=_deploy_job, args=(rec["id"], b, target_id, remote_dir, args, timeout_s, accept_host_key), daemon=True).start()
    return rec


def _deploy_job(rid: int, b: dict, target_id: int, remote_dir: str | None, args: list[str], timeout_s: float, accept: bool) -> None:
    steps = Steps("deploy", rid)
    d = b["data"]
    res = deploy_and_run(target_id, Path(d["artifact_path"]), args, remote_dir, timeout_s, d.get("arch"), accept, steps)
    prov = "qnx-device" if res.get("remote", {}).get("is_qnx") else ("remote-non-qnx" if res.get("remote") else "none")
    data = {**db.get_record(rid)["data"], **res, "steps": steps.items, "provenance": prov}
    status = "success" if res.get("success") else "failed"
    db.update_record(rid, data=data, status=status, provenance=prov)
    ensure_dirs()
    (EVIDENCE_DIR / f"execution-{rid}.json").write_text(json.dumps(db.get_record(rid), indent=2))
    events.publish("deploy.done", id=rid, status=status, provenance=prov)
