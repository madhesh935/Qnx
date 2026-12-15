"""ESP-IDF adapter. Detection and command orchestration only; hardware flashing needs a real board."""
from __future__ import annotations

import os
import shutil
import subprocess
import threading
from pathlib import Path
from typing import Any

from ..database import db
from ..utils.proc import run_streaming
from .base import Toolchain, now_iso, sha256_file


class Esp32Toolchain(Toolchain):
    id = "esp32"
    name = "ESP-IDF"

    def idf_path(self) -> Path | None:
        p = db.get_setting("idf_path") or os.environ.get("IDF_PATH")
        return Path(p) if p and Path(p).is_dir() else None

    def detect(self) -> dict[str, Any]:
        idf = self.idf_path()
        idfpy = shutil.which("idf.py")
        ver = None
        if idfpy:
            try:
                r = subprocess.run([idfpy, "--version"], capture_output=True, text=True, timeout=30)
                ver = (r.stdout or r.stderr).strip().splitlines()[0] if (r.stdout or r.stderr) else None
            except (subprocess.SubprocessError, OSError):
                pass
        found = bool(idfpy or (idf and (idf / "tools" / "idf.py").is_file()))
        return {"id": self.id, "name": self.name, "found": found, "idf_path": str(idf) if idf else None,
                "path": idfpy, "version": ver, "issues": [] if found else ["ESP-IDF not found (IDF_PATH unset and idf.py not on PATH)"],
                "hints": [] if found else ["Install ESP-IDF: https://docs.espressif.com/projects/esp-idf/en/latest/esp32/get-started/",
                                           "Then run the export script (export.sh / export.ps1) or set IDF_PATH in Settings."]}

    def init_env(self) -> dict[str, str]:
        env = dict(os.environ)
        idf = self.idf_path()
        if idf and os.name != "nt" and (idf / "export.sh").is_file():
            try:
                out = subprocess.run(["bash", "-c", 'source "$1" >/dev/null 2>&1; env -0', "_", str(idf / "export.sh")],
                                     capture_output=True, timeout=120).stdout
                for rec in out.split(b"\0"):
                    if b"=" in rec:
                        k, v = rec.decode(errors="replace").split("=", 1)
                        env[k] = v
            except (subprocess.SubprocessError, OSError):
                pass
        return env

    def configure(self, project_dir: Path, manifest: dict) -> dict[str, Any]:
        errs = []
        if not (project_dir / "CMakeLists.txt").is_file():
            errs.append("ESP-IDF projects need a top-level CMakeLists.txt")
        return {"ok": not errs, "errors": errs, "warnings": []}

    def build(self, project_dir: Path, manifest: dict, on_line=None, cancel: threading.Event | None = None, **opts: Any) -> dict[str, Any]:
        result: dict[str, Any] = {"toolchain": self.id, "arch": "xtensa", "success": False, "started_at": now_iso(), "provenance": "toolchain"}
        conf = self.configure(project_dir, manifest)
        if not conf["ok"]:
            result.update(stage="configure", errors=conf["errors"])
            return result
        env = self.init_env()
        idfpy = shutil.which("idf.py", path=env.get("PATH"))
        if not idfpy:
            result.update(stage="detect", errors=["idf.py not found; install ESP-IDF (see Environment page)."])
            return result
        cmd = [idfpy, "-C", str(project_dir), "build"]
        pr = run_streaming(cmd, cwd=str(project_dir), env=env, on_line=on_line, cancel=cancel, timeout=1800)
        diag = self.process_output(pr.lines)
        art = project_dir / "build" / f"{manifest.get('output', 'app')}.bin"
        result.update(command=cmd, exit_code=pr.exit_code, duration_s=round(pr.duration_s, 3), output=pr.lines,
                      artifact_path=str(art), stage="compile", **diag)
        result["success"] = bool(pr.exit_code == 0 and art.is_file())
        if result["success"]:
            result["artifact_sha256"] = sha256_file(art)
        return result

    def verify_artifact(self, artifact: Path, arch: str | None = None) -> dict[str, Any]:
        return {"exists": artifact.is_file(), "path": str(artifact), "arch_match": True}

    def deploy(self, project_dir: Path, port: str, on_line=None, **k: Any) -> dict[str, Any]:
        env = self.init_env()
        idfpy = shutil.which("idf.py", path=env.get("PATH"))
        if not idfpy:
            return {"success": False, "errors": ["idf.py not found"]}
        pr = run_streaming([idfpy, "-C", str(project_dir), "-p", port, "flash"], cwd=str(project_dir), env=env, on_line=on_line, timeout=600)
        return {"success": pr.exit_code == 0, "exit_code": pr.exit_code, "output": pr.lines}
