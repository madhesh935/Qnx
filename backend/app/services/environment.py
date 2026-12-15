"""Environment diagnostics: detects what is *actually* installed; never assumes."""
from __future__ import annotations

import os
import platform
import shutil
import subprocess
import sys
from typing import Any

from ..config import APP_VERSION, DATA_DIR
from ..toolchains import REGISTRY
from ..utils.which import find_exe


def _run_version(cmd: list[str], timeout: float = 10) -> str | None:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        out = ((r.stdout or "") + (r.stderr or "")).strip().splitlines()
        return out[0].strip() if out else None
    except (subprocess.SubprocessError, OSError):
        return None


def _tool(id_: str, name: str, exe: str, ver_cmd: list[str] | None, needed_for: str, install: str, required: bool = False,
          extra_dirs: list[str] | None = None) -> dict[str, Any]:
    path = find_exe(exe, extra_dirs)
    return {"id": id_, "name": name, "found": bool(path), "path": path,
            "version": (None if exe.startswith("mkqnximage") else _run_version([path, *(ver_cmd or ["--version"])])) if path else None,  # needs the SDP environment
            "needed_for": needed_for, "required": required, "install_hint": None if path else install}


def _sdp_tool_dirs() -> list[str]:
    try:
        found = REGISTRY["qnx"].find_root()
        return [str(found[1] / "host" / "common" / "bin")] if found else []
    except Exception:  # noqa: BLE001
        return []


def diagnostics() -> dict[str, Any]:
    tools = [
        _tool("node", "Node.js", "node", ["--version"], "Desktop UI (Electron/Vite)", "Install Node.js 20+ from https://nodejs.org", True),
        _tool("npm", "npm", "npm", ["--version"], "Frontend dependencies", "Installed with Node.js", True),
        _tool("git", "Git", "git", ["--version"], "Source control", "https://git-scm.com/downloads"),
        _tool("gcc", "GCC (host)", "gcc", ["--version"], "Host builds, syntax checks, pipeline tests", "Linux: apt install build-essential; Windows: install MinGW-w64"),
        _tool("make", "Make", "make", ["--version"], "QNX sample Makefile", "apt install make / MSYS2"),
        _tool("cmake", "CMake", "cmake", ["--version"], "CMake based projects / ESP-IDF", "https://cmake.org/download/"),
        _tool("ssh", "OpenSSH client", "ssh", ["-V"], "Optional (PocketLink uses Paramiko internally)", "apt install openssh-client"),
        _tool("qemu_x86_64", "QEMU x86-64", "qemu-system-x86_64", ["--version"], "Virtual Lab (QNX x86-64 target)", "Linux: apt install qemu-system-x86; Windows: https://www.qemu.org/download/"),
        _tool("qemu_aarch64", "QEMU AArch64", "qemu-system-aarch64", ["--version"], "Virtual Lab (QNX ARM64 target)", "apt install qemu-system-arm"),
        _tool("mkqnximage", "mkqnximage (QNX)", "mkqnximage.bat" if os.name == "nt" else "mkqnximage", None, "Creating QNX QEMU images", "Provided by the QNX SDP (source qnxsdp-env first)",
              extra_dirs=_sdp_tool_dirs()),
        _tool("arduino_cli", "Arduino CLI", "arduino-cli", ["version"], "Arduino builds/uploads", "https://arduino.github.io/arduino-cli/latest/installation/"),
        _tool("esptool", "esptool", "esptool.py", ["version"], "ESP32 flashing (optional)", "pip install esptool"),
    ]
    tc = {k: v.detect() for k, v in REGISTRY.items()}
    ports: list[Any] = []
    try:
        from serial.tools import list_ports
        ports = [p.device for p in list_ports.comports()]
    except Exception:  # noqa: BLE001
        pass
    from ..engines import source_parser
    qnx = tc["qnx"]
    blockers = []
    if not qnx["found"]:
        blockers.append({"id": "qnx_sdp", "severity": "high", "message": "QNX SDP 8.0 (qcc) not found - QNX builds are unavailable.", "hints": qnx["hints"]})
    elif not any(a["installed"] for a in qnx["arches"].values()):
        blockers.append({"id": "qnx_variant", "severity": "high", "message": "qcc found but no supported architecture variant is installed.", "hints": ["Run 'qcc -V' to list variants."]})
    if not any(t["id"].startswith("qemu") and t["found"] for t in tools):
        blockers.append({"id": "qemu", "severity": "medium", "message": "QEMU not found - the Virtual Lab cannot launch a virtual QNX target.", "hints": ["Install QEMU (see tool list)."]})
    return {
        "app_version": APP_VERSION,
        "os": {"system": platform.system(), "release": platform.release(), "machine": platform.machine(), "platform": platform.platform()},
        "python": {"version": sys.version.split()[0], "executable": sys.executable},
        "tools": tools,
        "toolchains": tc,
        "qnx_env": {"QNX_HOST": os.environ.get("QNX_HOST"), "QNX_TARGET": os.environ.get("QNX_TARGET"), "QNX_CONFIGURATION_EXCLUSIVE": os.environ.get("QNX_CONFIGURATION_EXCLUSIVE")},
        "serial_ports": ports,
        "parser": "tree-sitter" if source_parser.HAVE_TS else "regex (tree-sitter unavailable)",
        "data_dir": str(DATA_DIR),
        "blockers": blockers,
    }
