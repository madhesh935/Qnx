"""Dual-pane file management over SFTP (Paramiko): browse, edit, transfer (with progress + cancel), search."""
from __future__ import annotations

import os
import posixpath
import shlex
import stat as st
import threading
import time
from pathlib import Path
from typing import Any

import paramiko

from .. import config
from ..database import db
from ..utils import audit, events
from .ssh_manager import SSHError, ssh

MAX_EDIT = 2 * 1024 * 1024
TRANSFERS: dict[int, dict[str, Any]] = {}
_tid = [0]
_cancel: dict[int, threading.Event] = {}


class FileError(Exception):
    def __init__(self, status: int, msg: str):
        super().__init__(msg)
        self.status, self.msg = status, msg


def _rpath(p: str) -> str:
    if not p or "\x00" in p or any(ord(ch) < 32 for ch in p):
        raise FileError(400, "invalid remote path")
    return posixpath.normpath(p) if p != "~" else "~"


def expand(s: paramiko.SFTPClient, path: str) -> str:
    """Expand a leading ~ against the remote user's home directory (SFTP does not do this itself)."""
    if path == "~" or path.startswith("~/"):
        home = s.normalize(".")
        return home if path == "~" else posixpath.join(home, path[2:])
    return path


def _sftp(target_id: int) -> paramiko.SFTPClient:
    try:
        return ssh.client(target_id).open_sftp()
    except SSHError:
        raise
    except (paramiko.SSHException, EOFError, OSError) as e:
        raise FileError(501, f"The device has no usable SFTP subsystem ({e}). On QNX/embedded images enable an sftp-server or use the terminal.")


def _map(e: Exception, p: str) -> FileError:
    if isinstance(e, PermissionError) or (isinstance(e, IOError) and getattr(e, "errno", None) == 13):
        return FileError(403, f"permission denied: {p}")
    if isinstance(e, FileNotFoundError) or (isinstance(e, IOError) and getattr(e, "errno", None) == 2):
        return FileError(404, f"not found: {p}")
    return FileError(500, f"{type(e).__name__}: {e}")


def local_roots() -> list[Path]:
    roots = [Path.home(), config.WORKSPACE_DIR, config.DATA_DIR]
    extra = db.get_setting("local_roots", [])
    roots += [Path(x) for x in extra if isinstance(x, str)]
    return [r.resolve() for r in roots if r.exists()]


def local_path(p: str) -> Path:
    """Local-pane paths must live under an allowed root (home, workspaces, data dir, or roots added in Settings)."""
    if not p or "\x00" in p:
        raise FileError(400, "invalid local path")
    rp = Path(p).expanduser().resolve()
    for r in local_roots():
        try:
            rp.relative_to(r)
            return rp
        except ValueError:
            continue
    raise FileError(403, f"local path is outside the allowed folders ({', '.join(str(r) for r in local_roots())}); add a folder in Settings")


def _entry(name: str, a: paramiko.SFTPAttributes) -> dict[str, Any]:
    mode = a.st_mode or 0
    return {"name": name, "type": "dir" if st.S_ISDIR(mode) else "link" if st.S_ISLNK(mode) else "file", "size": a.st_size, "mtime": a.st_mtime,
            "mode": st.filemode(mode) if mode else None, "octal": oct(mode & 0o7777) if mode else None, "uid": a.st_uid, "gid": a.st_gid}


def list_remote(target_id: int, path: str) -> dict[str, Any]:
    path = _rpath(path or "~")
    s = _sftp(target_id)
    try:
        if path == "~":
            path = s.normalize(".")
        items = [_entry(a.filename, a) for a in s.listdir_attr(path)]
        items.sort(key=lambda x: (x["type"] != "dir", x["name"].lower()))
        return {"path": path, "parent": posixpath.dirname(path) if path != "/" else None, "entries": items}
    except Exception as e:  # noqa: BLE001
        raise _map(e, path)
    finally:
        s.close()


def list_local(path: str | None) -> dict[str, Any]:
    p = local_path(path or str(Path.home()))
    if not p.is_dir():
        raise FileError(404, f"not a directory: {p}")
    items = []
    try:
        for c in p.iterdir():
            try:
                a = c.lstat()
            except OSError:
                continue
            items.append({"name": c.name, "type": "dir" if st.S_ISDIR(a.st_mode) else "link" if st.S_ISLNK(a.st_mode) else "file", "size": a.st_size, "mtime": a.st_mtime,
                          "mode": st.filemode(a.st_mode), "octal": oct(a.st_mode & 0o7777)})
    except PermissionError:
        raise FileError(403, f"permission denied: {p}")
    items.sort(key=lambda x: (x["type"] != "dir", x["name"].lower()))
    parent = str(p.parent) if any(p.parent == r or r in p.parent.parents for r in local_roots()) else None
    return {"path": str(p), "parent": parent, "entries": items, "roots": [str(r) for r in local_roots()]}


def properties(target_id: int, path: str) -> dict[str, Any]:
    path = _rpath(path)
    s = _sftp(target_id)
    try:
        a = s.lstat(path)
        e = _entry(posixpath.basename(path) or "/", a)
        e["path"] = path
        if st.S_ISLNK(a.st_mode or 0):
            try:
                e["link_target"] = s.readlink(path)
            except IOError:
                pass
        return e
    except Exception as ex:  # noqa: BLE001
        raise _map(ex, path)
    finally:
        s.close()


def mkdir(target_id: int, path: str) -> None:
    path = _rpath(path)
    s = _sftp(target_id)
    try:
        s.mkdir(path)
    except Exception as e:  # noqa: BLE001
        raise _map(e, path)
    finally:
        s.close()


def rename(target_id: int, src: str, dst: str) -> None:
    src, dst = _rpath(src), _rpath(dst)
    s = _sftp(target_id)
    try:
        try:
            s.stat(dst)
            raise FileError(409, f"destination exists: {dst}")
        except IOError:
            pass
        s.rename(src, dst)
    except FileError:
        raise
    except Exception as e:  # noqa: BLE001
        raise _map(e, src)
    finally:
        s.close()


def _rmtree(s: paramiko.SFTPClient, path: str) -> None:
    for a in s.listdir_attr(path):
        p = posixpath.join(path, a.filename)
        if st.S_ISDIR(a.st_mode or 0):
            _rmtree(s, p)
        else:
            s.remove(p)
    s.rmdir(path)


def delete(target_id: int, path: str, confirm: bool, name: str = "") -> None:
    path = _rpath(path)
    if not confirm:
        raise FileError(428, "deletion requires explicit confirmation")
    if path in ("/", "~", ".") or path.count("/") < 1:
        raise FileError(400, "refusing to delete a top-level path")
    s = _sftp(target_id)
    try:
        a = s.lstat(path)
        if st.S_ISDIR(a.st_mode or 0):
            _rmtree(s, path)
        else:
            s.remove(path)
        audit.log("file.delete", name or str(target_id), path=path)
    except Exception as e:  # noqa: BLE001
        raise _map(e, path)
    finally:
        s.close()


def read_text(target_id: int, path: str) -> dict[str, Any]:
    path = _rpath(path)
    s = _sftp(target_id)
    try:
        a = s.stat(path)
        if (a.st_size or 0) > MAX_EDIT:
            raise FileError(413, "file larger than 2 MiB is not opened in the editor")
        with s.open(path, "rb") as f:
            raw = f.read()
        if b"\x00" in raw[:4096]:
            return {"path": path, "binary": True, "content": "", "size": len(raw)}
        return {"path": path, "binary": False, "content": raw.decode("utf-8", errors="replace"), "size": len(raw), "mode": oct((a.st_mode or 0) & 0o7777)}
    except FileError:
        raise
    except Exception as e:  # noqa: BLE001
        raise _map(e, path)
    finally:
        s.close()


def write_text(target_id: int, path: str, content: str) -> dict[str, Any]:
    path = _rpath(path)
    s = _sftp(target_id)
    try:
        data = content.encode("utf-8")
        if len(data) > MAX_EDIT:
            raise FileError(413, "content too large")
        with s.open(path, "wb") as f:
            f.write(data)
        return {"path": path, "size": len(data)}
    except FileError:
        raise
    except Exception as e:  # noqa: BLE001
        raise _map(e, path)
    finally:
        s.close()


def chmod(target_id: int, path: str, mode: str) -> None:
    path = _rpath(path)
    try:
        m = int(mode, 8)
    except ValueError:
        raise FileError(400, "mode must be octal, e.g. 755")
    s = _sftp(target_id)
    try:
        s.chmod(path, m)
    except Exception as e:  # noqa: BLE001
        raise _map(e, path)
    finally:
        s.close()


def search(target_id: int, root: str, pattern: str, max_depth: int = 6) -> list[str]:
    root = _rpath(root or "~")
    if not pattern or "\x00" in pattern or len(pattern) > 100:
        raise FileError(400, "invalid search pattern")
    root_q = '"$HOME"' if root == "~" else shlex.quote(root)
    r = ssh.exec(target_id, f"find {root_q} -maxdepth {int(max_depth)} -iname {shlex.quote('*' + pattern + '*')} 2>/dev/null | head -300", timeout=30)
    return [x for x in r["stdout"].splitlines() if x]


# ------------------------------------------------------------------------------------- transfers
def _new(kind: str, target_id: int, src: str, dst: str) -> int:
    _tid[0] += 1
    i = _tid[0]
    TRANSFERS[i] = {"id": i, "kind": kind, "target_id": target_id, "src": src, "dst": dst, "status": "running", "bytes": 0, "total": 0, "files_done": 0, "files_total": 0,
                    "current": None, "started": time.time(), "error": None}
    _cancel[i] = threading.Event()
    return i


def _progress(i: int) -> Any:
    last = [0.0]

    def cb(done: int, total: int) -> None:
        t = TRANSFERS[i]
        t["_cur_done"] = done
        t["current_total"] = total
        now = time.monotonic()
        if now - last[0] > 0.25:
            last[0] = now
            events.publish("transfer.progress", id=i, bytes=t["bytes"] + done, total=t["total"], current=t["current"])
        if _cancel[i].is_set():
            raise InterruptedError("cancelled")
    return cb


def _local_files(p: Path) -> list[tuple[Path, str]]:
    if p.is_file():
        return [(p, p.name)]
    out = []
    for r, _, fs in os.walk(p):
        for f in fs:
            fp = Path(r) / f
            out.append((fp, str(fp.relative_to(p.parent)).replace("\\", "/")))
    return out


def start_transfer(kind: str, target_id: int, local: str, remote: str) -> dict[str, Any]:
    if kind not in ("upload", "download"):
        raise FileError(400, "kind must be upload or download")
    remote = _rpath(remote)
    lp = local_path(local)
    if kind == "upload" and not lp.exists():
        raise FileError(404, f"local path not found: {lp}")
    i = _new(kind, target_id, str(lp) if kind == "upload" else remote, remote if kind == "upload" else str(lp))
    threading.Thread(target=_run, args=(i, kind, target_id, lp, remote), daemon=True).start()
    audit.log(f"file.{kind}", str(target_id), local=str(lp), remote=remote)
    return TRANSFERS[i]


def _run(i: int, kind: str, target_id: int, lp: Path, remote: str) -> None:
    t = TRANSFERS[i]
    s = None
    try:
        s = ssh.client(target_id).open_sftp()
        if kind == "upload":
            files = _local_files(lp)
            t["files_total"], t["total"] = len(files), sum(f.stat().st_size for f, _ in files)
            base_is_dir = lp.is_dir()
            for fp, rel in files:
                if _cancel[i].is_set():
                    raise InterruptedError("cancelled")
                dest = posixpath.join(remote, rel) if base_is_dir else remote
                if base_is_dir:
                    d = posixpath.dirname(dest)
                    _mkdirs(s, d)
                t["current"] = rel
                s.put(str(fp), dest, callback=_progress(i))
                t["bytes"] += fp.stat().st_size
                t["files_done"] += 1
        else:
            a = s.stat(remote)
            if st.S_ISDIR(a.st_mode or 0):
                files = _remote_files(s, remote)
                t["files_total"], t["total"] = len(files), sum(sz for _, sz in files)
                lp.mkdir(parents=True, exist_ok=True)
                for rp, sz in files:
                    if _cancel[i].is_set():
                        raise InterruptedError("cancelled")
                    dest = lp / posixpath.relpath(rp, remote)
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    t["current"] = posixpath.relpath(rp, remote)
                    s.get(rp, str(dest), callback=_progress(i))
                    t["bytes"] += sz
                    t["files_done"] += 1
            else:
                t["files_total"], t["total"] = 1, a.st_size or 0
                dest = lp / posixpath.basename(remote) if lp.is_dir() else lp
                t["current"] = posixpath.basename(remote)
                s.get(remote, str(dest), callback=_progress(i))
                t["bytes"] = a.st_size or 0
                t["files_done"] = 1
        t["status"] = "done"
    except InterruptedError:
        t["status"] = "cancelled"
    except Exception as e:  # noqa: BLE001
        t["status"] = "failed"
        t["error"] = _map(e, remote).msg if not isinstance(e, FileError) else e.msg
    finally:
        if s:
            s.close()
        events.publish("transfer.done", id=i, status=t["status"], error=t["error"])


def _mkdirs(s: paramiko.SFTPClient, d: str) -> None:
    parts, cur = [], d
    while cur not in ("", "/"):
        try:
            s.stat(cur)
            break
        except IOError:
            parts.append(cur)
            cur = posixpath.dirname(cur)
    for p in reversed(parts):
        s.mkdir(p)


def _remote_files(s: paramiko.SFTPClient, path: str) -> list[tuple[str, int]]:
    out = []
    for a in s.listdir_attr(path):
        p = posixpath.join(path, a.filename)
        if st.S_ISDIR(a.st_mode or 0):
            out += _remote_files(s, p)
        elif st.S_ISREG(a.st_mode or 0):
            out.append((p, a.st_size or 0))
    return out


def cancel_transfer(i: int) -> bool:
    ev = _cancel.get(i)
    if ev and TRANSFERS.get(i, {}).get("status") == "running":
        ev.set()
        return True
    return False
