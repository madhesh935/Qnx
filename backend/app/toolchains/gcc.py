"""Generic host GCC adapter. Builds run on the HOST (e.g. Linux) — never QNX targets."""
from __future__ import annotations

import shutil
import subprocess
import threading
from pathlib import Path
from typing import Any

from ..utils.proc import run_streaming
from .base import Toolchain, elf_info, now_iso, sha256_file, source_hashes, validate_flags


class GccToolchain(Toolchain):
    id = "gcc"
    name = "Host GCC (generic)"

    def detect(self) -> dict[str, Any]:
        gcc, gpp = shutil.which("gcc") or shutil.which("cc"), shutil.which("g++")
        ver = None
        if gcc:
            try:
                ver = subprocess.run([gcc, "--version"], capture_output=True, text=True, timeout=15).stdout.splitlines()[0]
            except (subprocess.SubprocessError, OSError, IndexError):
                pass
        return {"id": self.id, "name": self.name, "found": bool(gcc), "path": gcc, "gpp": gpp, "version": ver,
                "issues": [] if gcc else ["gcc not found"], "hints": [] if gcc else ["Install build-essential (Linux) or MinGW-w64 (Windows)."]}

    def configure(self, project_dir: Path, manifest: dict) -> dict[str, Any]:
        errs = []
        for s in manifest.get("sources", []):
            if not (project_dir / s).is_file():
                errs.append(f"source file not found: {s}")
        errs += validate_flags(manifest.get("cflags", []) + manifest.get("ldflags", []))
        if not manifest.get("sources"):
            errs.append("manifest has no sources")
        return {"ok": not errs, "errors": errs, "warnings": []}

    def build(self, project_dir: Path, manifest: dict, on_line=None, cancel: threading.Event | None = None, **opts: Any) -> dict[str, Any]:
        cfg = opts.get("build_config") or manifest.get("build_config", "debug")
        result: dict[str, Any] = {"toolchain": self.id, "arch": "host", "build_config": cfg, "success": False,
                                  "started_at": now_iso(), "provenance": "host-linux"}
        conf = self.configure(project_dir, manifest)
        if not conf["ok"]:
            result.update(stage="configure", errors=conf["errors"])
            return result
        det = self.detect()
        cpp = manifest.get("language") == "c++"
        comp = det["gpp"] if cpp else det["path"]
        if not comp:
            result.update(stage="detect", errors=["host compiler not found"])
            return result
        out_dir = project_dir / "build" / f"host-{cfg}"
        out_dir.mkdir(parents=True, exist_ok=True)
        artifact = out_dir / manifest.get("output", "app")
        if artifact.exists():
            artifact.unlink()
        flags = ["-g", "-O0"] if cfg == "debug" else ["-O2", "-DNDEBUG"]
        cmd = [comp, *flags, *manifest.get("cflags", []), *[f"-I{d}" for d in manifest.get("include_dirs", [])],
               *manifest["sources"], "-o", str(artifact), *[f"-l{l}" for l in manifest.get("libraries", [])], *manifest.get("ldflags", [])]
        pr = run_streaming(cmd, cwd=str(project_dir), on_line=on_line, cancel=cancel, timeout=opts.get("timeout", 300))
        diag = self.process_output(pr.lines)
        ver = self.verify_artifact(artifact) if pr.exit_code == 0 else {"exists": False}
        result.update(command=cmd, exit_code=pr.exit_code, duration_s=round(pr.duration_s, 3), cancelled=pr.cancelled,
                      output=pr.lines, compiler_version=det.get("version"), sources=manifest["sources"],
                      source_hashes=source_hashes(project_dir, manifest["sources"]), artifact_path=str(artifact),
                      verification=ver, stage="compile", **diag)
        result["success"] = bool(pr.exit_code == 0 and ver.get("exists"))
        if result["success"]:
            result["artifact_sha256"] = sha256_file(artifact)
        return result

    def verify_artifact(self, artifact: Path, arch: str | None = None) -> dict[str, Any]:
        return {"exists": artifact.is_file(), "path": str(artifact), "elf": elf_info(artifact) if artifact.is_file() else None, "arch_match": True}
