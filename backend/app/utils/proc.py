"""Streaming subprocess runner with cancellation and timing."""
from __future__ import annotations

import os
import signal
import subprocess
import threading
import time
from dataclasses import dataclass, field
from typing import Callable, Mapping, Sequence


@dataclass
class ProcResult:
    command: list[str]
    exit_code: int | None
    duration_s: float
    cancelled: bool = False
    timed_out: bool = False
    lines: list[str] = field(default_factory=list)
    started_at: float = 0.0
    error: str | None = None


def kill_tree(p: subprocess.Popen) -> None:
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True)
        else:
            os.killpg(os.getpgid(p.pid), signal.SIGTERM)
            try:
                p.wait(timeout=3)
            except subprocess.TimeoutExpired:
                os.killpg(os.getpgid(p.pid), signal.SIGKILL)
    except (ProcessLookupError, PermissionError, OSError):
        pass


def run_streaming(
    cmd: Sequence[str],
    cwd: str | None = None,
    env: Mapping[str, str] | None = None,
    on_line: Callable[[str, str], None] | None = None,
    cancel: threading.Event | None = None,
    timeout: float | None = None,
    stdin_text: str | None = None,
) -> ProcResult:
    """Run ``cmd`` (never via a shell), streaming merged stdout/stderr line by line.

    ``on_line(stream, line)`` is called with stream == "out". stdout and stderr are merged so
    that compiler diagnostics keep their relative order.
    """
    cmd = list(cmd)
    t0 = time.monotonic()
    res = ProcResult(command=cmd, exit_code=None, duration_s=0.0, started_at=time.time())
    kwargs: dict = {}
    if os.name == "nt":
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True
    try:
        p = subprocess.Popen(
            cmd, cwd=cwd, env=dict(env) if env is not None else None,
            stdin=subprocess.PIPE if stdin_text is not None else subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, errors="replace", bufsize=1, **kwargs,
        )
    except (FileNotFoundError, PermissionError, OSError) as e:
        res.error = f"{type(e).__name__}: {e}"
        res.duration_s = time.monotonic() - t0
        return res

    if stdin_text is not None and p.stdin:
        try:
            p.stdin.write(stdin_text)
            p.stdin.close()
        except OSError:
            pass

    def watchdog() -> None:
        while p.poll() is None:
            if cancel is not None and cancel.is_set():
                res.cancelled = True
                kill_tree(p)
                return
            if timeout is not None and time.monotonic() - t0 > timeout:
                res.timed_out = True
                kill_tree(p)
                return
            time.sleep(0.1)

    wd = threading.Thread(target=watchdog, daemon=True)
    wd.start()
    assert p.stdout is not None
    for raw in p.stdout:
        line = raw.rstrip("\r\n")
        res.lines.append(line)
        if on_line:
            on_line("out", line)
    res.exit_code = p.wait()
    wd.join(timeout=1)
    res.duration_s = time.monotonic() - t0
    return res
