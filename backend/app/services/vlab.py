"""Virtual Lab: launches QEMU with a user-provided QNX image. PocketLink ships no QNX images."""
from __future__ import annotations

import os
import shutil
import threading
import time
from pathlib import Path
from typing import Any

from ..utils import events
from ..utils.proc import kill_tree
from ..utils.which import find_exe

_state: dict[str, Any] = {"proc": None, "cmd": None, "lines": [], "started": None, "arch": None, "ssh_port": None}
_lock = threading.Lock()


def qemu_binary(arch: str) -> str | None:
    return find_exe({"x86_64": "qemu-system-x86_64", "aarch64le": "qemu-system-aarch64"}[arch])


def _mkqnximage() -> str | None:
    try:
        from ..toolchains.qnx import QnxToolchain
        found = QnxToolchain().find_root()
        extra = [str(found[1] / "host" / "common" / "bin")] if found else []
    except Exception:  # noqa: BLE001
        extra = []
    return find_exe("mkqnximage.bat" if os.name == "nt" else "mkqnximage", extra)


def status() -> dict[str, Any]:
    p = _state["proc"]
    running = bool(p and p.poll() is None)
    return {"running": running, "pid": p.pid if running else None, "command": _state["cmd"], "arch": _state["arch"], "ssh_host_port": _state["ssh_port"],
            "started_at": _state["started"], "exit_code": (p.poll() if p and not running else None), "console": _state["lines"][-300:],
            "qemu": {"x86_64": qemu_binary("x86_64"), "aarch64le": qemu_binary("aarch64le")},
            "mkqnximage": _mkqnximage(),
            "instructions": [
                "1. Install QNX SDP 8.0 and source qnxsdp-env.sh / qnxsdp-env.bat.",
                "2. Create an image with the SDK tool, e.g.: mkqnximage --type=qemu --arch=x86_64 --sshd=yes --ssh-ident=<your public key> --build (see QNX docs for the exact options of your SDP).",
                "3. Point 'Image path' below at the generated bootable disk image (or IFS when using kernel boot).",
                "4. After boot, register 127.0.0.1:<forwarded port> in Device Manager as a QNX x86-64 target and run the connection test.",
                "PocketLink does not ship or generate QNX images and does not assume SSH is enabled in yours.",
            ]}


def start(arch: str, image_path: str, image_kind: str, memory_mb: int, ssh_host_port: int, extra_args: list[str]) -> dict[str, Any]:
    with _lock:
        if _state["proc"] and _state["proc"].poll() is None:
            raise RuntimeError("a virtual target is already running; stop it first")
        qemu = qemu_binary(arch)
        if not qemu:
            raise FileNotFoundError(f"qemu-system-{'x86_64' if arch == 'x86_64' else 'aarch64'} not found on PATH (see Environment page for install hints)")
        img = Path(image_path)
        if not img.is_file():
            raise FileNotFoundError(f"image not found: {image_path}")
        import re
        bad = [a for a in extra_args if not re.match(r"^[A-Za-z0-9_=,.:/\\-]+$", a)]
        if bad:
            raise ValueError(f"unsupported characters in extra QEMU args: {bad}")
        cmd = [qemu, "-m", str(memory_mb), "-nographic", "-smp", "2",
               "-netdev", f"user,id=net0,hostfwd=tcp:127.0.0.1:{ssh_host_port}-:22", "-device", "e1000,netdev=net0" if arch == "x86_64" else "virtio-net-device,netdev=net0"]
        if arch == "aarch64le":
            cmd += ["-machine", "virt", "-cpu", "cortex-a57"]
        if image_kind == "kernel":
            cmd += ["-kernel", str(img)]
        elif arch == "x86_64":
            cmd += ["-drive", f"file={img},if=ide,format=raw"]
        else:
            cmd += ["-drive", f"file={img},if=none,id=d0,format=raw", "-device", "virtio-blk-device,drive=d0"]
        cmd += extra_args
        import subprocess
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, text=True, errors="replace", bufsize=1,
                             start_new_session=(os.name != "nt"))
        _state.update(proc=p, cmd=cmd, lines=[], started=time.strftime("%Y-%m-%dT%H:%M:%S%z"), arch=arch, ssh_port=ssh_host_port)

        def pump() -> None:
            assert p.stdout
            for ln in p.stdout:
                ln = ln.rstrip("\r\n")
                _state["lines"].append(ln)
                del _state["lines"][:-2000]
                events.publish("vlab.line", line=ln)
            events.publish("vlab.exit", code=p.wait())
        threading.Thread(target=pump, daemon=True).start()
    time.sleep(0.5)
    return status()


def stop() -> dict[str, Any]:
    p = _state["proc"]
    if p and p.poll() is None:
        kill_tree(p)
        try:
            p.wait(timeout=5)
        except Exception:  # noqa: BLE001
            pass
    return status()
