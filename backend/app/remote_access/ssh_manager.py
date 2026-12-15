"""Pooled, auto-reconnecting SSH connections per registered target (Paramiko), with host-key pinning and sudo helpers."""
from __future__ import annotations

import shlex
import socket
import threading
import time
from typing import Any

import paramiko
from fastapi import HTTPException

from ..database import db
from ..services import targets as tg


class SSHError(Exception):
    def __init__(self, code: str, message: str, status: int = 502, extra: dict | None = None):
        super().__init__(message)
        self.code, self.message, self.status, self.extra = code, message, status, extra or {}

    def http(self) -> HTTPException:
        return HTTPException(self.status, {"code": self.code, "message": self.message, **self.extra})


class SSHManager:
    def __init__(self) -> None:
        self._clients: dict[int, paramiko.SSHClient] = {}
        self._locks: dict[int, threading.Lock] = {}
        self._glock = threading.Lock()

    def _lock(self, tid: int) -> threading.Lock:
        with self._glock:
            return self._locks.setdefault(tid, threading.Lock())

    @staticmethod
    def _alive(c: paramiko.SSHClient | None) -> bool:
        t = c.get_transport() if c else None
        return bool(t and t.is_active())

    def client(self, target_id: int, accept_host_key: bool = False) -> paramiko.SSHClient:
        """Return a live client, (re)connecting if the previous one dropped. Raises SSHError."""
        with self._lock(target_id):
            c = self._clients.get(target_id)
            if self._alive(c):
                return c  # type: ignore[return-value]
            t = tg.get(target_id)
            if not t:
                raise SSHError("target_not_found", "target not found", 404)
            try:
                c, _ = tg.connect(t, accept_host_key, timeout=8)
            except tg.HostKeyUnknown as e:
                raise SSHError("host_key_unknown", "SSH host key not yet trusted", 409, {"fingerprint": e.fingerprint, "key_type": e.key_type})
            except tg.HostKeyMismatch as e:
                raise SSHError("host_key_mismatch", "HOST KEY CHANGED - refusing to connect", 409, {"expected": e.expected, "received": e.got})
            except paramiko.AuthenticationException as e:
                raise SSHError("auth_failed", f"SSH authentication failed: {e}", 401)
            except (socket.timeout, TimeoutError):
                raise SSHError("timeout", f"timed out connecting to {t.host}:{t.port}", 504)
            except (OSError, paramiko.SSHException, ValueError) as e:
                raise SSHError("connect_failed", f"{type(e).__name__}: {e}", 502)
            tr = c.get_transport()
            if tr:
                tr.set_keepalive(15)
            self._clients[target_id] = c
            with db.session() as s:
                row = s.get(db.Target, target_id)
                if row:
                    row.last_connected_at = time.strftime("%Y-%m-%dT%H:%M:%S%z")
            return c

    def is_connected(self, target_id: int) -> bool:
        return self._alive(self._clients.get(target_id))

    def disconnect(self, target_id: int) -> None:
        with self._lock(target_id):
            c = self._clients.pop(target_id, None)
            if c:
                try:
                    c.close()
                except Exception:  # noqa: BLE001
                    pass

    def disconnect_all(self) -> None:
        for tid in list(self._clients):
            self.disconnect(tid)

    # ---------------------------------------------------------------- command execution
    def exec(self, target_id: int, cmd: str, timeout: float = 20.0, sudo_password: str | None = None, use_sudo: bool = False,
             accept_host_key: bool = False) -> dict[str, Any]:
        """Run one command. With use_sudo the command runs through `sudo -S` (password via stdin, never in argv/logs);
        root logins run directly. Returns stdout/stderr/exit_code; raises SSHError for connection problems only."""
        c = self.client(target_id, accept_host_key)
        t = tg.get(target_id)
        stdin_data = None
        if use_sudo and t and t.username != "root":
            cmd = f"sudo -S -p '' sh -c {shlex.quote(cmd)}"
            stdin_data = (sudo_password or "") + "\n"
        t0 = time.monotonic()
        try:
            si, so, se = c.exec_command(cmd, timeout=timeout)
            if stdin_data is not None:
                si.write(stdin_data)
                si.flush()
            si.channel.shutdown_write()
            out = so.read().decode(errors="replace")
            err = se.read().decode(errors="replace")
            rc = so.channel.recv_exit_status()
        except socket.timeout:
            return {"stdout": "", "stderr": "command timed out", "exit_code": None, "timed_out": True, "duration_s": round(time.monotonic() - t0, 3)}
        except (paramiko.SSHException, EOFError, OSError) as e:
            self.disconnect(target_id)
            raise SSHError("connection_lost", f"connection lost: {e}", 502)
        if stdin_data is not None and "incorrect password" in err.lower() or "sudo: a password is required" in err.lower():
            return {"stdout": out, "stderr": err, "exit_code": rc, "timed_out": False, "duration_s": round(time.monotonic() - t0, 3), "auth_required": True}
        return {"stdout": out, "stderr": err, "exit_code": rc, "timed_out": False, "duration_s": round(time.monotonic() - t0, 3)}

    def which(self, target_id: int, *names: str) -> dict[str, str | None]:
        res = self.exec(target_id, "; ".join(f"printf '%s=' {shlex.quote(n)}; command -v {shlex.quote(n)} || echo" for n in names))
        out: dict[str, str | None] = {}
        for ln in res["stdout"].splitlines():
            if "=" in ln:
                k, v = ln.split("=", 1)
                out[k] = v.strip() or None
        return {n: out.get(n) for n in names}


ssh = SSHManager()
