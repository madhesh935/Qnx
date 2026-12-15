"""Extensible toolchain adapter interface."""
from __future__ import annotations

import abc
import hashlib
import threading
import time
from pathlib import Path
from typing import Any, Callable

OnLine = Callable[[str, str], None]


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def elf_info(p: Path) -> dict[str, Any]:
    """Minimal ELF header inspection. Returns machine id/name, class and endianness."""
    machines = {0x3E: "x86_64", 0xB7: "aarch64", 0x28: "arm", 0x03: "x86", 0xF3: "riscv", 0x5E: "xtensa"}
    try:
        with open(p, "rb") as f:
            hdr = f.read(64)
    except OSError as e:
        return {"is_elf": False, "error": str(e)}
    if hdr[:4] != b"\x7fELF" or len(hdr) < 20:
        return {"is_elf": False}
    le = hdr[5] == 1
    machine = int.from_bytes(hdr[18:20], "little" if le else "big")
    return {"is_elf": True, "class": 64 if hdr[4] == 2 else 32, "little_endian": le,
            "machine": machine, "machine_name": machines.get(machine, f"0x{machine:x}"),
            "osabi": hdr[7]}


def looks_like_qnx_binary(p: Path) -> bool:
    """Heuristic: QNX executables request the QNX dynamic loader (ldqnx-*.so) as their ELF interpreter.
    Verified against real qcc 8.0 output (x86_64 and aarch64le). Not a cryptographic proof."""
    try:
        data = p.read_bytes()
    except OSError:
        return False
    return b"/usr/lib/ldqnx" in data or b"QNX_info" in data


class Toolchain(abc.ABC):
    id: str = "base"
    name: str = "Base"

    @abc.abstractmethod
    def detect(self) -> dict[str, Any]:
        """Return {found, version, path, issues[], hints[]...} — never guess."""

    def version(self) -> str | None:
        return self.detect().get("version")

    def init_env(self) -> dict[str, str]:
        """Return the environment (full mapping) subprocesses should inherit."""
        import os
        return dict(os.environ)

    @abc.abstractmethod
    def configure(self, project_dir: Path, manifest: dict) -> dict[str, Any]:
        """Validate manifest for this toolchain; return {ok, errors[], warnings[]}."""

    @abc.abstractmethod
    def build(self, project_dir: Path, manifest: dict, on_line: OnLine | None = None,
              cancel: threading.Event | None = None, **opts: Any) -> dict[str, Any]:
        """Compile. Must not claim success unless the exit code is 0 and artifact exists."""

    @abc.abstractmethod
    def verify_artifact(self, artifact: Path, arch: str | None = None) -> dict[str, Any]:
        """Check an artifact exists and has the right architecture."""

    def deploy(self, *a: Any, **k: Any) -> dict[str, Any]:
        raise NotImplementedError(f"{self.name} adapter has no deploy implementation")

    def execute(self, *a: Any, **k: Any) -> dict[str, Any]:
        raise NotImplementedError(f"{self.name} adapter has no execute implementation")

    def process_output(self, lines: list[str]) -> dict[str, Any]:
        from ..engines.compiler_diag import parse_diagnostics
        diags = parse_diagnostics(lines)
        return {"diagnostics": diags,
                "error_count": sum(d["severity"] == "error" for d in diags),
                "warning_count": sum(d["severity"] == "warning" for d in diags)}


FLAG_BLOCK = {"-o", "-wrapper", "-specs", "-B", "-Xlinker", "-Xassembler", "-fplugin", "-###"}


def validate_flags(flags: list[str]) -> list[str]:
    """Return a list of problems with compiler flags (empty when OK). Commands never run via a shell,
    but we still reject flags that would redirect output, load plugins or inject wrappers."""
    import re
    errs = []
    for f in flags:
        if not isinstance(f, str) or not f:
            errs.append("empty flag")
        elif not f.startswith("-"):
            errs.append(f"flag must start with '-': {f!r}")
        elif f.split("=")[0] in FLAG_BLOCK or f.startswith(("-wrapper", "-fplugin", "@")):
            errs.append(f"flag not allowed: {f}")
        elif not re.match(r"^-[A-Za-z0-9_=,+\-./:\"']+$", f):
            errs.append(f"flag contains unsupported characters: {f!r}")
    return errs


def source_hashes(project_dir: Path, sources: list[str]) -> dict[str, str]:
    out = {}
    for s in sources:
        p = (project_dir / s)
        if p.is_file():
            out[s] = sha256_file(p)
    return out


def now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")
