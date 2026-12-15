"""Build orchestration: runs a toolchain adapter in a background thread, streams output, persists results."""
from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

from ..database import db
from ..toolchains import REGISTRY
from ..utils import events
from . import workspace as ws

_cancel: dict[int, threading.Event] = {}


def toolchain_for(manifest: dict, override: str | None) -> str:
    if override:
        return override
    return {"qnx": "qnx", "esp32": "esp32", "arduino": "arduino", "generic": "gcc"}.get(manifest.get("platform", "qnx"), "qnx")


def start_build(project_id: int, toolchain: str | None = None, arch: str | None = None, build_config: str | None = None,
                manifest_override: dict | None = None, project_dir_override: Path | None = None, label: str = "") -> dict:
    p = ws.get_project(project_id)
    if not p:
        raise KeyError(project_id)
    manifest = {**ws.read_manifest(p), **(manifest_override or {})}
    tc_id = toolchain_for(manifest, toolchain)
    rec = db.add_record("build", {"toolchain": tc_id, "arch": arch or manifest.get("arch"), "build_config": build_config or manifest.get("build_config"),
                                  "label": label, "output": [], "stage": "queued"}, project_id=project_id, status="running")
    bid = rec["id"]
    ev = threading.Event()
    _cancel[bid] = ev
    threading.Thread(target=_run, args=(bid, p, tc_id, manifest, arch, build_config, ev, project_dir_override), daemon=True).start()
    return rec


def _run(bid: int, p: db.Project, tc_id: str, manifest: dict, arch: str | None, cfg: str | None, cancel: threading.Event, pdir: Path | None) -> None:
    tc = REGISTRY[tc_id]
    d = pdir or ws.project_dir(p)
    events.publish("build.start", build_id=bid, project=p.name, toolchain=tc_id)
    lines: list[str] = []

    def on_line(_s: str, line: str) -> None:
        lines.append(line)
        events.publish("build.line", build_id=bid, line=line)

    try:
        res = tc.build(d, manifest, on_line=on_line, cancel=cancel, arch=arch, build_config=cfg)
    except Exception as e:  # noqa: BLE001
        res = {"success": False, "stage": "internal", "errors": [f"{type(e).__name__}: {e}"], "toolchain": tc_id}
    res.setdefault("output", lines)
    res["build_id"] = bid
    if res.get("success") and res.get("artifact_path"):
        mf = {"build_id": bid, "toolchain": tc_id, "compiler_version": res.get("compiler_version"), "target_architecture": res.get("arch"),
              "variant": res.get("variant"), "command": res.get("command"), "timestamp": res.get("started_at"), "source_hashes": res.get("source_hashes"),
              "artifact": res.get("artifact_path"), "artifact_sha256": res.get("artifact_sha256"), "exit_code": res.get("exit_code"),
              "duration_s": res.get("duration_s"), "verification": res.get("verification")}
        mp = Path(res["artifact_path"]).parent / "build-manifest.json"
        mp.write_text(json.dumps(mf, indent=2))
        res["manifest_path"] = str(mp)
        res["manifest"] = mf
    status = "cancelled" if res.get("cancelled") else ("success" if res.get("success") else "failed")
    db.update_record(bid, data=res, status=status)
    with db.session() as s:
        r = s.get(db.Record, bid)
        r.provenance = res.get("provenance", "")
    _cancel.pop(bid, None)
    events.publish("build.done", build_id=bid, status=status, project=p.name, duration_s=res.get("duration_s"),
                   errors=res.get("errors") if isinstance(res.get("errors"), list) else [], diagnostics=res.get("diagnostics", [])[:200])


def cancel_build(bid: int) -> bool:
    ev = _cancel.get(bid)
    if ev:
        ev.set()
        return True
    return False
