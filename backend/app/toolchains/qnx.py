"""QNX SDP 8.0 toolchain adapter (qcc / q++).

Everything here is detection + orchestration of the *user's own* licensed QNX SDP. No QNX
components are bundled. Nothing in this module fabricates compiler output: builds are executed
through the real ``qcc``/``q++`` found via the QNX environment scripts.
"""
from __future__ import annotations

import glob
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

from ..database import db
from ..utils.proc import run_streaming
from .base import (Toolchain, elf_info, looks_like_qnx_binary, now_iso, sha256_file,
                   source_hashes, validate_flags)

ARCHES: dict[str, dict[str, Any]] = {
    "x86_64": {"variant": "gcc_ntox86_64", "elf_machine": 0x3E, "label": "x86-64", "elf_name": "x86_64"},
    "aarch64le": {"variant": "gcc_ntoaarch64le", "elf_machine": 0xB7, "label": "ARM64 little-endian", "elf_name": "aarch64"},
}

IS_WIN = os.name == "nt"


def _is_sdp_root(p: Path) -> Path | None:
    # The SDP ships both scripts on Windows; use the one the host shell can actually run.
    for n in (("qnxsdp-env.bat", "qnxsdp-env.sh") if IS_WIN else ("qnxsdp-env.sh", "qnxsdp-env.bat")):
        if (p / n).is_file():
            return p / n
    return None


class QnxToolchain(Toolchain):
    id = "qnx"
    name = "QNX SDP 8.0"

    def __init__(self) -> None:
        self._env_cache: tuple[str, dict[str, str]] | None = None

    # ---------------------------------------------------------------- detection ----
    def candidate_roots(self) -> list[tuple[str, Path]]:
        c: list[tuple[str, Path]] = []
        cfg = db.get_setting("qnx_sdp_dir")
        if cfg:
            c.append(("settings", Path(cfg)))
        qt, qh = os.environ.get("QNX_TARGET"), os.environ.get("QNX_HOST")
        if qt:
            c.append(("QNX_TARGET", Path(qt).parent.parent))
        if qh:
            c.append(("QNX_HOST", Path(qh).parents[2]) if len(Path(qh).parents) > 2 else ("QNX_HOST", Path(qh)))
        q = shutil.which("qcc")
        if q:
            qp = Path(q).resolve()
            if len(qp.parents) > 5:
                c.append(("PATH", qp.parents[5]))
        home = Path.home()
        defaults = [home / "qnx800", home / "qnx", Path("/opt/qnx800"), Path("/opt/qnx"), Path("/usr/local/qnx800")]
        if IS_WIN:
            defaults += [Path(r"C:\qnx800"), Path(r"C:\QNX\qnx800")]
        for g in glob.glob(str(home / "qnx*")) + glob.glob("/opt/qnx*") + glob.glob(str(home / "QNX*" / "qnx*")):
            defaults.append(Path(g))
        for d in defaults:
            c.append(("default-location", d))
        seen, out = set(), []
        for src, p in c:
            if str(p) not in seen:
                seen.add(str(p))
                out.append((src, p))
        return out

    def find_root(self) -> tuple[str, Path, Path] | None:
        for src, p in self.candidate_roots():
            try:
                if p.is_dir():
                    s = _is_sdp_root(p)
                    if s:
                        return src, p, s
            except OSError:
                continue
        return None

    def init_env(self) -> dict[str, str]:
        """Source the QNX environment script in a subshell and capture the resulting environment."""
        found = self.find_root()
        if not found:
            # Fall back to an already-initialized shell (QNX_HOST/QNX_TARGET + qcc in PATH).
            return dict(os.environ)
        _, root, script = found
        key = f"{script}:{script.stat().st_mtime}"
        if self._env_cache and self._env_cache[0] == key:
            return dict(self._env_cache[1])
        env: dict[str, str] = {}
        try:
            if script.suffix == ".bat":
                with tempfile.NamedTemporaryFile("w", suffix=".bat", delete=False) as t:
                    t.write(f'@echo off\r\ncall "{script}" >nul 2>&1\r\nset\r\n')
                    bat = t.name
                try:
                    out = subprocess.run(["cmd.exe", "/d", "/c", bat], capture_output=True, text=True, timeout=60).stdout
                finally:
                    os.unlink(bat)
                for ln in out.splitlines():
                    if "=" in ln:
                        k, v = ln.split("=", 1)
                        env[k] = v
            else:
                out = subprocess.run(
                    ["bash", "-c", 'source "$1" >/dev/null 2>&1; env -0', "_", str(script)],
                    capture_output=True, timeout=60).stdout
                for rec in out.split(b"\0"):
                    if b"=" in rec:
                        k, v = rec.decode(errors="replace").split("=", 1)
                        env[k] = v
        except (subprocess.SubprocessError, OSError):
            return dict(os.environ)
        if "QNX_HOST" not in env:
            return dict(os.environ)
        # Windows names the variable "Path"; normalise so env.get("PATH") works on every platform.
        for k in [k for k in env if k.lower() == "path" and k != "PATH"]:
            env["PATH"] = env.pop(k)
        self._env_cache = (key, env)
        return dict(env)

    def _tool(self, name: str, env: dict[str, str]) -> str | None:
        path = env.get("PATH") or next((v for k, v in env.items() if k.lower() == "path"), None)
        return shutil.which(name, path=path)

    def variants(self, env: dict[str, str] | None = None) -> list[str]:
        env = env or self.init_env()
        qcc = self._tool("qcc", env)
        if not qcc:
            return []
        try:
            r = subprocess.run([qcc, "-V"], capture_output=True, text=True, timeout=30, env=env)
        except (subprocess.SubprocessError, OSError):
            return []
        txt = (r.stdout or "") + (r.stderr or "")
        return sorted(set(re.findall(r"gcc_nto[A-Za-z0-9_]+", txt)))

    def detect(self) -> dict[str, Any]:
        res: dict[str, Any] = {
            "id": self.id, "name": self.name, "found": False, "sdp_root": None, "detected_via": None,
            "env_script": None, "qnx_host": os.environ.get("QNX_HOST"), "qnx_target": os.environ.get("QNX_TARGET"),
            "qcc": None, "qpp": None, "version": None, "sdp_version": None, "sdp_version_hint": None, "variants": [],
            "arches": {}, "issues": [], "hints": [], "verified": False,
            "searched": [f"{s}: {p}" for s, p in self.candidate_roots()],
        }
        found = self.find_root()
        env = self.init_env()
        if found:
            src, root, script = found
            res.update(sdp_root=str(root), detected_via=src, env_script=str(script))
            # The compiler's target triple names the real QNX release (e.g. .../gcc/x86_64-pc-nto-qnx8.0.0/12.2.0).
            for tri in sorted(root.glob("host/*/*/usr/lib/gcc/*-nto-qnx*")):
                mt = re.search(r"nto-qnx(\d+(?:\.\d+)+)", tri.name)
                if mt:
                    res["sdp_version"] = mt.group(1)
                    break
            m = re.search(r"(\d+\.\d+)", root.name)
            if m:
                res["sdp_version_hint"] = f"{m.group(1)} (from directory name '{root.name}'; heuristic)"
        res["qnx_host"] = env.get("QNX_HOST") or res["qnx_host"]
        res["qnx_target"] = env.get("QNX_TARGET") or res["qnx_target"]
        qcc, qpp = self._tool("qcc", env), self._tool("q++", env)
        res["qcc"], res["qpp"] = qcc, qpp
        if qcc:
            try:
                r = subprocess.run([qcc, "--version"], capture_output=True, text=True, timeout=30, env=env)
                first = ((r.stdout or "") + (r.stderr or "")).strip().splitlines()
                res["version"] = first[0] if first else None
            except (subprocess.SubprocessError, OSError) as e:
                res["issues"].append(f"qcc --version failed: {e}")
            res["variants"] = self.variants(env)
            res["found"] = True
            res["verified"] = bool(res["version"])
        for k, a in ARCHES.items():
            res["arches"][k] = {"variant": a["variant"], "label": a["label"],
                                "installed": any(v == a["variant"] or v.startswith(a["variant"] + "_") for v in res["variants"])}
        if not qcc:
            res["issues"].append("qcc not found: QNX SDP 8.0 is not installed or its environment is not initialised.")
            res["hints"] += [
                "Install QNX SDP 8.0 from the QNX Software Center (free non-commercial license available at qnx.com).",
                "Linux: source ~/qnx800/qnxsdp-env.sh   |   Windows: call C:\\Users\\<you>\\qnx800\\qnxsdp-env.bat",
                "Or set the SDP directory under Settings > QNX SDP directory (PocketLink will source the env script itself).",
                "Without the SDP, PocketLink still provides QNX target registration, analysis and migration; builds are unavailable.",
            ]
        elif not any(v["installed"] for v in res["arches"].values()):
            res["issues"].append("qcc found but neither gcc_ntox86_64 nor gcc_ntoaarch64le variant is listed by 'qcc -V'.")
        return res

    # ---------------------------------------------------------------- configure/build ----
    def configure(self, project_dir: Path, manifest: dict) -> dict[str, Any]:
        errs, warns = [], []
        arch = manifest.get("arch", "x86_64")
        if arch not in ARCHES:
            errs.append(f"unsupported arch {arch!r}")
        srcs = manifest.get("sources") or []
        if not srcs:
            errs.append("manifest has no sources")
        for s in srcs:
            if not (project_dir / s).is_file():
                errs.append(f"source file not found: {s}")
        errs += validate_flags(manifest.get("cflags", []) + manifest.get("ldflags", []))
        for lib in manifest.get("libraries", []):
            if not re.match(r"^[A-Za-z0-9_+.-]+$", lib):
                errs.append(f"invalid library name: {lib!r}")
        for d in manifest.get("include_dirs", []):
            if d.startswith(("/", "\\")) or ".." in Path(d).parts:
                warns.append(f"include dir outside project: {d}")
        return {"ok": not errs, "errors": errs, "warnings": warns}

    def compiler_for(self, manifest: dict, arch: str, env: dict[str, str]) -> tuple[str | None, str, list[str]]:
        """Pick qcc or q++ and the -V variant. Returns (compiler path, variant, available variants)."""
        cpp = manifest.get("language") == "c++" or any(str(s).endswith((".cpp", ".cc", ".cxx")) for s in manifest.get("sources", []))
        avail = self.variants(env)
        base = ARCHES[arch]["variant"]
        variant = base
        if cpp:
            # QNX 8.0 ships C++ library variants such as gcc_ntox86_64_cxx; prefer one when installed.
            for v in avail:
                if v == base + "_cxx":
                    variant = v
        return self._tool("q++" if cpp else "qcc", env), variant, avail

    def build(self, project_dir: Path, manifest: dict, on_line=None, cancel: threading.Event | None = None,
              **opts: Any) -> dict[str, Any]:
        arch = opts.get("arch") or manifest.get("arch", "x86_64")
        cfg = opts.get("build_config") or manifest.get("build_config", "debug")
        result: dict[str, Any] = {"toolchain": self.id, "arch": arch, "build_config": cfg, "success": False,
                                  "started_at": now_iso(), "provenance": "toolchain"}
        conf = self.configure(project_dir, manifest | {"arch": arch})
        if not conf["ok"]:
            result.update(stage="configure", errors=conf["errors"], exit_code=None)
            return result
        env = self.init_env()
        compiler, variant, avail = self.compiler_for(manifest, arch, env)
        if not compiler:
            result.update(stage="detect", exit_code=None, errors=[
                "qcc/q++ not found. Install QNX SDP 8.0 and set its directory in Settings (see Environment page)."])
            return result
        if not any(v == variant or v.startswith(ARCHES[arch]["variant"]) for v in avail):
            result.update(stage="variant", exit_code=None, errors=[
                f"Requested compiler variant {ARCHES[arch]['variant']} is not installed. 'qcc -V' lists: {avail or 'nothing'}"])
            return result
        out_dir = project_dir / "build" / f"{arch}-{cfg}"
        out_dir.mkdir(parents=True, exist_ok=True)
        artifact = out_dir / manifest.get("output", "app")
        if artifact.exists():
            artifact.unlink()
        flags = ["-g", "-O0"] if cfg == "debug" else ["-O2", "-DNDEBUG"]
        cmd = [compiler, f"-V{variant}", *flags, *manifest.get("cflags", [])]
        cmd += [f"-I{d}" for d in manifest.get("include_dirs", [])]
        cmd += list(manifest["sources"]) + ["-o", str(artifact)]
        cmd += [f"-l{l}" for l in manifest.get("libraries", [])] + list(manifest.get("ldflags", []))
        ver = None
        try:
            vr = subprocess.run([self._tool("qcc", env) or compiler, "--version"], capture_output=True, text=True, timeout=30, env=env)
            ver = ((vr.stdout or "") + (vr.stderr or "")).strip().splitlines()[0]
        except (subprocess.SubprocessError, OSError, IndexError):
            pass
        pr = run_streaming(cmd, cwd=str(project_dir), env=env, on_line=on_line, cancel=cancel, timeout=opts.get("timeout", 600))
        diag = self.process_output(pr.lines)
        result.update(command=cmd, exit_code=pr.exit_code, duration_s=round(pr.duration_s, 3), cancelled=pr.cancelled,
                      timed_out=pr.timed_out, output=pr.lines, compiler_version=ver, variant=variant,
                      sources=manifest["sources"], source_hashes=source_hashes(project_dir, manifest["sources"]),
                      artifact_path=str(artifact), stage="compile", **diag)
        if pr.error:
            result["errors"] = [pr.error]
        ver_res = self.verify_artifact(artifact, arch) if pr.exit_code == 0 else {"exists": False}
        result["verification"] = ver_res
        result["success"] = bool(pr.exit_code == 0 and ver_res.get("exists") and ver_res.get("arch_match"))
        if pr.exit_code == 0 and not result["success"]:
            result["errors"] = [f"compiler exited 0 but artifact verification failed: {ver_res}"]
        if result["success"]:
            result["artifact_sha256"] = sha256_file(artifact)
            result["artifact_size"] = artifact.stat().st_size
            if not ver_res.get("qnx_note_present"):
                result["warnings"] = ["Artifact has the right ELF architecture but no QNX dynamic-loader reference was found; "
                                      "it may not be a QNX binary (heuristic check)."]
        return result

    def verify_artifact(self, artifact: Path, arch: str | None = None) -> dict[str, Any]:
        r: dict[str, Any] = {"exists": artifact.is_file(), "path": str(artifact)}
        if not r["exists"]:
            return r
        info = elf_info(artifact)
        r["elf"] = info
        r["qnx_note_present"] = looks_like_qnx_binary(artifact)
        r["qnx_note_present_basis"] = "heuristic: ELF interpreter is the QNX loader (ldqnx)"
        if arch:
            r["arch_match"] = bool(info.get("is_elf") and info["machine"] == ARCHES[arch]["elf_machine"])
        else:
            r["arch_match"] = True
        return r

    def manual_deploy_instructions(self, artifact_name: str, host: str | None, user: str | None, remote_dir: str) -> list[str]:
        h = host or "<target-ip>"
        u = user or "root"
        return [
            f"1. Copy the binary to the target using any available method:",
            f"   scp build/<arch>-<config>/{artifact_name} {u}@{h}:{remote_dir}/{artifact_name}   (needs sshd on the target)",
            f"   or: mount a shared disk image / use 'qnx-tftp' / USB stick and copy it to {remote_dir}",
            f"2. On the target shell (serial console or QEMU console):",
            f"   chmod +x {remote_dir}/{artifact_name} && {remote_dir}/{artifact_name}",
            "3. Paste the output into the Execution Evidence form to record it (marked 'manually supplied').",
            "Note: SSH is not enabled in every QNX image. Add sshd to your image's build file or start it with 'sshd' / 'ssh-keygen -A' if installed.",
        ]
