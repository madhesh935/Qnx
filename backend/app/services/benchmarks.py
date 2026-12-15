"""Run the latency / IPC benchmarks on a QNX target (SSH) or on the host (pipeline test only) and analyse the results."""
from __future__ import annotations

import shlex
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

from ..database import db
from ..engines import deadline_analyzer as da
from ..toolchains import REGISTRY
from ..utils import events
from . import targets as tg
from . import workspace as ws
from .deploy import Steps, deploy_and_run

SRC = {"latency": ("latency_analyzer.c", "latency_analyzer", "rt_run"), "ipc": ("ipc_benchmark.c", "ipc_benchmark", "ipc_run")}


def _args(kind: str, params: dict, out: str) -> list[str]:
    if kind == "latency":
        a = ["--period-us", str(params["period_us"]), "--iterations", str(params["iterations"]), "--workload-us", str(params["workload_us"]),
             "--policy", params["policy"], "--priority", str(params["priority"]), "--out", out]
        if params.get("deadline_us"):
            a += ["--deadline-us", str(params["deadline_us"])]
        return a
    return ["--iterations", str(params["iterations"]), "--size", str(params["msg_size"]), "--out", out]


def _analyze(kind: str, csv_text: str, params: dict) -> dict:
    if kind == "latency":
        return da.analyze_csv(csv_text, params.get("period_us"), params.get("deadline_us"))
    return da.analyze_ipc_csv(csv_text)


def start(kind: str, mode: str, target_id: int | None, params: dict, arch: str | None = None) -> dict:
    if kind not in SRC:
        raise ValueError("unknown benchmark")
    if mode == "target" and not target_id:
        raise ValueError("target_id is required for mode=target")
    rec = db.add_record(SRC[kind][2], {"mode": mode, "target_id": target_id, "params": params, "steps": []}, status="running",
                        provenance="pending")
    threading.Thread(target=_job, args=(rec["id"], kind, mode, target_id, params, arch), daemon=True).start()
    return rec


def _finish(rid: int, kind: str, data: dict, status: str, prov: str) -> None:
    db.update_record(rid, data=data, status=status)
    with db.session() as s:
        s.get(db.Record, rid).provenance = prov
    events.publish("bench.done", id=rid, bench=kind, status=status, provenance=prov)


def _job(rid: int, kind: str, mode: str, target_id: int | None, params: dict, arch: str | None) -> None:
    kk = SRC[kind][2]
    steps = Steps("bench", rid)
    base = db.get_record(rid)["data"]
    src, out_name, _ = SRC[kind]
    try:
        p = ws.ensure_benchmark_project()
        pdir = ws.project_dir(p)
        t = tg.get(target_id) if (mode == "target" and target_id) else None
        if mode == "target" and not t:
            raise RuntimeError("target not found")
        a = arch or (t.expected_arch if t else "x86_64")
        manifest = {**ws.read_manifest(p), "sources": [src], "output": out_name, "build_config": "release", "arch": a, "cflags": ["-Wall"]}
        if mode == "target":
            tc = REGISTRY["qnx"]
            steps.add("build with QNX qcc", "running", f"arch={a}")
            res = tc.build(pdir, manifest, on_line=lambda s, l: events.publish("build.line", build_id=rid, line=l), arch=a, build_config="release")
            brec = db.add_record("build", res, project_id=p.id, status="success" if res.get("success") else "failed", provenance="toolchain")
            if not res.get("success"):
                steps.add("build with QNX qcc", "failed", "; ".join(res.get("errors") or []) or f"exit {res.get('exit_code')}")
                _finish(rid, kind, {**base, "steps": steps.items, "error": "QNX build failed or QNX SDP unavailable - no target measurement was made",
                                    "build_id": brec["id"], "build_errors": res.get("errors"), "diagnostics": res.get("diagnostics")}, "failed", "none")
                return
            steps.add("build with QNX qcc", "ok", f"artifact {res['artifact_path']}")
            remote_csv = f"{(t.remote_dir or '/tmp/pocketlink').rstrip('/')}/{out_name}.csv"
            r = deploy_and_run(target_id, Path(res["artifact_path"]), _args(kind, params, remote_csv), None, max(60, params.get("iterations", 1000) * params.get("period_us", 1000) / 1e6 * 2 + 30),
                               a, False, steps, fetch=[remote_csv])
            data = {**base, "steps": steps.items, "build_id": brec["id"], "remote": r.get("remote"), "stdout": r.get("stdout"), "stderr": r.get("stderr"),
                    "exit_code": r.get("exit_code"), "run_duration_s": r.get("duration_s")}
            if not r.get("success") or remote_csv not in r.get("files", {}):
                data["error"] = r.get("error") or "benchmark did not complete or result file was not retrieved"
                _finish(rid, kind, data, "failed", "qnx-device" if (r.get("remote") or {}).get("is_qnx") else "none")
                return
            csv_text = r["files"][remote_csv]
            analysis = _analyze(kind, csv_text, params)
            qnx_ok = bool((r.get("remote") or {}).get("is_qnx")) and analysis["meta"].get("compiled_for") == "QNX"
            prov = "qnx-device" if qnx_ok else "remote-non-qnx"
            data.update(analysis=analysis, csv=csv_text[:2_000_000], provenance=prov,
                        label="Measured on a genuine QNX target" if qnx_ok else "Measured on a remote host that did NOT identify as QNX")
            steps.add("analyse results", "ok", f"{analysis['iterations']} samples")
            data["steps"] = steps.items
            _finish(rid, kind, data, "success", prov)
        else:  # host mode: pipeline test on the machine running PocketLink
            steps.add("build with host GCC", "running", "NOT a QNX build")
            gm = {**manifest, "ldflags": ["-pthread"]}
            res = REGISTRY["gcc"].build(pdir, gm, on_line=lambda s, l: events.publish("build.line", build_id=rid, line=l), build_config="release")
            brec = db.add_record("build", res, project_id=p.id, status="success" if res.get("success") else "failed", provenance="host-linux")
            if not res.get("success"):
                steps.add("build with host GCC", "failed", "; ".join(res.get("errors") or []) or f"exit {res.get('exit_code')}")
                _finish(rid, kind, {**base, "steps": steps.items, "error": "host build failed", "diagnostics": res.get("diagnostics"), "build_id": brec["id"]}, "failed", "none")
                return
            steps.add("build with host GCC", "ok", res["artifact_path"])
            with tempfile.TemporaryDirectory() as td:
                out = str(Path(td) / "out.csv")
                cmd = [res["artifact_path"], *_args(kind, params, out)]
                steps.add("run on host", "running", " ".join(shlex.quote(c) for c in cmd))
                t0 = time.monotonic()
                try:
                    pr = subprocess.run(cmd, capture_output=True, text=True, timeout=max(30, params.get("iterations", 1000) * params.get("period_us", 1000) / 1e6 * 2 + 20))
                except subprocess.TimeoutExpired:
                    steps.add("run on host", "failed", "timeout")
                    _finish(rid, kind, {**base, "steps": steps.items, "error": "host run timed out"}, "failed", "none")
                    return
                dur = time.monotonic() - t0
                data = {**base, "steps": steps.items, "build_id": brec["id"], "stdout": pr.stdout, "stderr": pr.stderr, "exit_code": pr.returncode, "run_duration_s": dur}
                if pr.returncode != 0 or not Path(out).is_file():
                    data["error"] = f"benchmark exited with {pr.returncode}"
                    _finish(rid, kind, data, "failed", "host-linux")
                    return
                csv_text = Path(out).read_text()
            analysis = _analyze(kind, csv_text, params)
            data.update(analysis=analysis, csv=csv_text[:2_000_000], provenance="host-linux",
                        label="HOST measurement (not QNX). Use only to validate the analysis pipeline - these numbers say nothing about QNX.")
            steps.add("analyse results", "ok", f"{analysis['iterations']} samples")
            data["steps"] = steps.items
            _finish(rid, kind, data, "success", "host-linux")
    except Exception as e:  # noqa: BLE001
        steps.add("internal error", "failed", f"{type(e).__name__}: {e}")
        _finish(rid, kind, {**base, "steps": steps.items, "error": f"{type(e).__name__}: {e}"}, "failed", "none")
