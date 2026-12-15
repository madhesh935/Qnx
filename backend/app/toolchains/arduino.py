"""Arduino CLI adapter."""
from __future__ import annotations

import json
import shutil
import subprocess
import threading
from pathlib import Path
from typing import Any

from ..utils.proc import run_streaming
from ..utils.which import find_exe
from .base import Toolchain, now_iso


class ArduinoToolchain(Toolchain):
    id = "arduino"
    name = "Arduino CLI"

    def detect(self) -> dict[str, Any]:
        p = find_exe("arduino-cli")
        ver = None
        cores: list[str] = []
        if p:
            try:
                ver = subprocess.run([p, "version"], capture_output=True, text=True, timeout=15).stdout.strip()
                r = subprocess.run([p, "core", "list", "--format", "json"], capture_output=True, text=True, timeout=30)
                data = json.loads(r.stdout or "{}")
                plats = data.get("platforms", data) if isinstance(data, dict) else data
                cores = [x.get("id", "?") for x in plats if isinstance(x, dict)]
            except (subprocess.SubprocessError, OSError, ValueError):
                pass
        return {"id": self.id, "name": self.name, "found": bool(p), "path": p, "version": ver, "cores": cores,
                "issues": [] if p else ["arduino-cli not found on PATH"],
                "hints": [] if p else ["Install: https://arduino.github.io/arduino-cli/latest/installation/",
                                       "Then: arduino-cli core update-index && arduino-cli core install arduino:avr"]}

    def configure(self, project_dir: Path, manifest: dict) -> dict[str, Any]:
        errs = []
        if not manifest.get("fqbn"):
            errs.append("manifest.fqbn is required, e.g. arduino:avr:uno")
        if not list(project_dir.glob("*.ino")):
            errs.append("no .ino sketch found in the project root")
        return {"ok": not errs, "errors": errs, "warnings": []}

    def build(self, project_dir: Path, manifest: dict, on_line=None, cancel: threading.Event | None = None, **opts: Any) -> dict[str, Any]:
        result: dict[str, Any] = {"toolchain": self.id, "arch": manifest.get("fqbn"), "success": False, "started_at": now_iso(), "provenance": "toolchain"}
        conf = self.configure(project_dir, manifest)
        if not conf["ok"]:
            result.update(stage="configure", errors=conf["errors"])
            return result
        cli = find_exe("arduino-cli")
        if not cli:
            result.update(stage="detect", errors=["arduino-cli not found; install it (see Environment page)."])
            return result
        out = project_dir / "build" / "arduino"
        cmd = [cli, "compile", "--fqbn", manifest["fqbn"], "--output-dir", str(out), str(project_dir)]
        pr = run_streaming(cmd, cwd=str(project_dir), on_line=on_line, cancel=cancel, timeout=900)
        diag = self.process_output(pr.lines)
        arts = list(out.glob("*.hex")) + list(out.glob("*.bin")) if out.is_dir() else []
        result.update(command=cmd, exit_code=pr.exit_code, duration_s=round(pr.duration_s, 3), output=pr.lines, stage="compile",
                      artifact_path=str(arts[0]) if arts else None, **diag)
        result["success"] = bool(pr.exit_code == 0 and arts)
        return result

    def verify_artifact(self, artifact: Path, arch: str | None = None) -> dict[str, Any]:
        return {"exists": artifact.is_file(), "path": str(artifact), "arch_match": True}

    def deploy(self, project_dir: Path, port: str, fqbn: str, on_line=None, **k: Any) -> dict[str, Any]:
        cli = find_exe("arduino-cli")
        if not cli:
            return {"success": False, "errors": ["arduino-cli not found"]}
        pr = run_streaming([cli, "upload", "-p", port, "--fqbn", fqbn, str(project_dir)], on_line=on_line, timeout=300)
        return {"success": pr.exit_code == 0, "exit_code": pr.exit_code, "output": pr.lines}
