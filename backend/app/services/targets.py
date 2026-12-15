"""Remote target registry and genuine SSH/SFTP access (Paramiko) with host-key pinning."""
from __future__ import annotations

import base64
import hashlib
import io
import re
import socket
import time
from typing import Any

import paramiko

from ..database import db
from ..utils import secrets as sec
from ..engines import capability_mapper as cm


class HostKeyUnknown(Exception):
    def __init__(self, fingerprint: str, key_type: str):
        super().__init__(f"unknown host key {fingerprint}")
        self.fingerprint, self.key_type = fingerprint, key_type


class HostKeyMismatch(Exception):
    def __init__(self, expected: str, got: str):
        super().__init__(f"HOST KEY CHANGED: expected {expected}, got {got}")
        self.expected, self.got = expected, got


def fingerprint(key: paramiko.PKey) -> str:
    return "SHA256:" + base64.b64encode(hashlib.sha256(key.asbytes()).digest()).decode().rstrip("=")


class _PinPolicy(paramiko.MissingHostKeyPolicy):
    def __init__(self, expected: str | None, accept: bool):
        self.expected, self.accept = expected, accept
        self.seen: tuple[str, str] | None = None

    def missing_host_key(self, client, hostname, key):  # noqa: ANN001
        fp = fingerprint(key)
        self.seen = (fp, key.get_name())
        if self.expected is None:
            if self.accept:
                return
            raise HostKeyUnknown(fp, key.get_name())
        if self.expected != fp:
            raise HostKeyMismatch(self.expected, fp)


def public(t: db.Target) -> dict[str, Any]:
    return {"id": t.id, "name": t.name, "host": t.host, "port": t.port, "username": t.username, "auth_method": t.auth_method,
            "key_path": t.key_path, "has_secret": bool(t.secret_enc), "expected_arch": t.expected_arch, "target_type": t.target_type,
            "profile_id": t.profile_id, "remote_dir": t.remote_dir, "host_key_fingerprint": t.host_key_fingerprint,
            "host_key_type": t.host_key_type, "last_test": t.last_test, "board_id": t.board_id, "connection_type": t.connection_type,
            "last_connected_at": t.last_connected_at, "created_at": t.created_at.isoformat()}


def list_targets() -> list[dict]:
    with db.session() as s:
        return [public(t) for t in s.query(db.Target).order_by(db.Target.id)]


def get(tid: int) -> db.Target | None:
    with db.session() as s:
        t = s.get(db.Target, tid)
        if t:
            s.expunge(t)
        return t


def save(data: dict, tid: int | None = None) -> dict:
    with db.session() as s:
        t = s.get(db.Target, tid) if tid else db.Target()
        if tid and not t:
            raise KeyError(tid)
        secret = data.pop("secret", None)
        old_endpoint = (t.host, t.port) if tid else None
        for k, v in data.items():
            if hasattr(t, k):
                setattr(t, k, v)
        if t.profile_id is None:
            t.profile_id = {"qnx_qemu": "qnx_x86_64", "qnx_rpi5": "qnx_raspberry_pi5"}.get(t.target_type)
        if secret:
            t.secret_enc = sec.encrypt(secret)
        if tid and old_endpoint != (t.host, t.port):
            t.host_key_fingerprint = None  # endpoint really changed: the pinned key no longer applies, re-confirm
            t.host_key_type = None
        if not tid:
            s.add(t)
        s.flush()
        return public(t)


def delete(tid: int) -> bool:
    with db.session() as s:
        t = s.get(db.Target, tid)
        if not t:
            return False
        s.delete(t)
        return True


def connect(t: db.Target, accept_host_key: bool = False, timeout: float = 10.0) -> tuple[paramiko.SSHClient, dict]:
    """Open an authenticated SSH connection. Raises HostKeyUnknown / HostKeyMismatch / paramiko errors."""
    pol = _PinPolicy(t.host_key_fingerprint, accept_host_key)
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(pol)
    kw: dict[str, Any] = {"hostname": t.host, "port": t.port, "username": t.username, "timeout": timeout, "banner_timeout": timeout,
                          "auth_timeout": timeout, "allow_agent": t.auth_method == "agent", "look_for_keys": False}
    secret = sec.decrypt(t.secret_enc)
    if t.auth_method == "password":
        kw["password"] = secret
    elif t.auth_method == "key":
        if not t.key_path:
            raise ValueError("key authentication selected but no key path is configured")
        kw["key_filename"] = t.key_path
        kw["passphrase"] = secret
    c.connect(**kw)
    info = {"fingerprint": pol.seen[0] if pol.seen else t.host_key_fingerprint, "key_type": pol.seen[1] if pol.seen else t.host_key_type}
    if t.host_key_fingerprint is None and info["fingerprint"]:
        with db.session() as s:
            row = s.get(db.Target, t.id)
            row.host_key_fingerprint, row.host_key_type = info["fingerprint"], info["key_type"]
        t.host_key_fingerprint, t.host_key_type = info["fingerprint"], info["key_type"]
    return c, info


def exec_cmd(c: paramiko.SSHClient, cmd: str, timeout: float = 15.0) -> dict[str, Any]:
    t0 = time.monotonic()
    stdin, out, err = c.exec_command(cmd, timeout=timeout)
    stdin.close()
    try:
        so = out.read().decode(errors="replace")
        se = err.read().decode(errors="replace")
        rc = out.channel.recv_exit_status()
    except socket.timeout:
        return {"stdout": "", "stderr": "timeout", "exit_code": None, "timed_out": True, "duration_s": time.monotonic() - t0}
    return {"stdout": so, "stderr": se, "exit_code": rc, "timed_out": False, "duration_s": time.monotonic() - t0}


_ARCH_MAP = {"x86pc": ["x86_64"], "x86_64": ["x86_64"], "amd64": ["x86_64"], "aarch64le": ["aarch64le"], "aarch64": ["aarch64le"], "arm64": ["aarch64le"]}


def test_target(tid: int, accept_host_key: bool = False) -> dict[str, Any]:
    t = get(tid)
    if not t:
        raise KeyError(tid)
    res: dict[str, Any] = {"tested_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "reachable": False, "authenticated": False, "host": f"{t.host}:{t.port}",
                           "host_key": None, "host_key_status": "unknown", "info": {}, "provenance": "device"}
    try:
        sock = socket.create_connection((t.host, t.port), timeout=5)
        sock.close()
        res["reachable"] = True
    except OSError as e:
        res["error"] = f"TCP connect failed: {e}"
        res["hint"] = "Check IP/port. SSH is not enabled in every QNX image: start sshd on the target (or use manual deployment)."
        return _store(tid, res)
    try:
        c, hk = connect(t, accept_host_key)
    except HostKeyUnknown as e:
        res.update(error="Host key not yet trusted", host_key={"fingerprint": e.fingerprint, "type": e.key_type}, host_key_status="unknown_needs_confirmation")
        return _store(tid, res, persist=False)
    except HostKeyMismatch as e:
        res.update(error="HOST KEY MISMATCH - refusing to connect (possible impersonation or re-imaged target)",
                   host_key={"expected": e.expected, "received": e.got}, host_key_status="mismatch")
        return _store(tid, res)
    except paramiko.AuthenticationException as e:
        res.update(error=f"Authentication failed: {e}", host_key_status="trusted" if t.host_key_fingerprint else "unknown")
        return _store(tid, res)
    except (paramiko.SSHException, OSError, ValueError) as e:
        res["error"] = f"SSH error: {type(e).__name__}: {e}"
        return _store(tid, res)
    res["authenticated"] = True
    res["host_key"] = {"fingerprint": hk["fingerprint"], "type": hk["key_type"]}
    res["host_key_status"] = "trusted"
    info: dict[str, Any] = {}
    try:
        for key, cmd in (("uname_a", "uname -a"), ("uname_m", "uname -m"), ("uname_s", "uname -s"), ("uname_r", "uname -r"), ("uname_v", "uname -v"),
                         ("pidin_info", "pidin info"), ("dev_listing", "ls /dev")):
            r = exec_cmd(c, cmd)
            ok = r["exit_code"] == 0 and r["stdout"].strip()
            info[key] = r["stdout"].strip() if ok else None
            if not ok:
                info.setdefault("unavailable", []).append(f"{cmd}: " + ((r["stderr"].strip() or f"exit {r['exit_code']}")[:120]))
    finally:
        c.close()
    sysname = (info.get("uname_s") or "").strip()
    pidin = info.get("pidin_info") or ""
    is_qnx = sysname.upper() == "QNX" or bool(re.search(r"\bQNX\b", info.get("uname_a") or "", re.I))
    qv = re.search(r"QNX\s*Neutrino\s*(\d+\.\d+(?:\.\d+)?)", pidin) or re.search(r"Release:\s*(\d+\.\d+(?:\.\d+)?)", pidin)
    raw_arch = info.get("uname_m")
    cand = _ARCH_MAP.get((raw_arch or "").lower())
    info.update(is_qnx=is_qnx, os_name=sysname or None,
                os_release=info.get("uname_r"), qnx_version=(qv.group(1) if qv else (info.get("uname_r") if is_qnx else None)),
                arch_raw=raw_arch, arch_mapped=cand[0] if cand else None,
                arch_note=("'x86pc' is QNX's uname -m for x86 PCs and does not distinguish 32/64-bit; the binary's ELF class is checked before deployment."
                           if (raw_arch or "").lower() == "x86pc" else None),
                arch_matches_expected=(t.expected_arch in cand) if cand else None)
    devs = [d for d in (info.get("dev_listing") or "").split() if d]
    info["dev_nodes"] = devs[:200]
    res["info"] = info
    res["runtime_capabilities"] = cm.runtime_overlay(devs)
    if t.target_type.startswith("qnx") and not is_qnx:
        res["warning"] = f"Target is registered as QNX but the remote OS identifies as '{sysname or 'unknown'}'. PocketLink will NOT label runs on it as QNX."
    return _store(tid, res)


def _store(tid: int, res: dict, persist: bool = True) -> dict:
    if persist:
        with db.session() as s:
            row = s.get(db.Target, tid)
            if row:
                row.last_test = res
    return res
