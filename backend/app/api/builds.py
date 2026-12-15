from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, HTTPException

from ..database import db
from ..models.schemas import BuildReq, DeployReq, FlashReq
from ..services import builds, deploy, flash, targets
from ..services import workspace as ws
from ..toolchains import REGISTRY
from ..toolchains.qnx import QnxToolchain

router = APIRouter()


@router.post("/build", status_code=202)
def build(req: BuildReq):
    try:
        return builds.start_build(req.project_id, req.toolchain, req.arch, req.build_config)
    except KeyError:
        raise HTTPException(404, "project not found")


@router.get("/builds")
def list_builds(project_id: int | None = None):
    out = []
    for r in db.list_records("build", project_id, 50):
        d = r["data"]
        out.append({"id": r["id"], "status": r["status"], "created_at": r["created_at"], "project_id": r["project_id"], "toolchain": d.get("toolchain"),
                    "arch": d.get("arch"), "build_config": d.get("build_config"), "exit_code": d.get("exit_code"), "duration_s": d.get("duration_s"),
                    "artifact_path": d.get("artifact_path"), "artifact_sha256": d.get("artifact_sha256"), "errors": d.get("errors", []) if isinstance(d.get("errors"), list) else [],
                    "diag_count": len(d.get("diagnostics", []) or [])})
    return out


@router.get("/builds/{bid}")
def get_build(bid: int):
    r = db.get_record(bid, "build")
    if not r:
        raise HTTPException(404, "build not found")
    return r


@router.post("/builds/{bid}/cancel")
def cancel(bid: int):
    if not builds.cancel_build(bid):
        raise HTTPException(409, "build is not running")
    return {"cancelling": bid}


@router.post("/deploy", status_code=202)
def deploy_req(req: DeployReq):
    try:
        return deploy.start_deploy(req.build_id, req.target_id, req.remote_dir, req.args, req.timeout_s, req.accept_host_key)
    except KeyError as e:
        raise HTTPException(404, str(e))
    except ValueError as e:
        raise HTTPException(409, str(e))


@router.get("/executions")
def executions(project_id: int | None = None):
    return db.list_records("execution", project_id, 50)


@router.get("/executions/{eid}")
def execution(eid: int):
    r = db.get_record(eid, "execution")
    if not r:
        raise HTTPException(404, "execution not found")
    return r


@router.post("/executions/manual")
def manual_evidence(body: dict):
    """Record output the user captured manually on a target (SSH unavailable). Labelled as manually supplied."""
    rec = db.add_record("execution", {"manual": True, "stdout": str(body.get("stdout", ""))[:200000], "exit_code": body.get("exit_code"), "target": body.get("target"),
                                      "build_id": body.get("build_id"), "steps": [{"name": "manually supplied by user", "status": "ok", "detail": "not verified by PocketLink"}]},
                        project_id=body.get("project_id"), status="success", provenance="manual-unverified")
    return rec


@router.get("/deploy/manual")
def manual(build_id: int, target_id: int | None = None):
    b = db.get_record(build_id, "build")
    if not b:
        raise HTTPException(404, "build not found")
    t = targets.get(target_id) if target_id else None
    art = Path(b["data"].get("artifact_path") or "app").name
    return {"instructions": QnxToolchain().manual_deploy_instructions(art, t.host if t else None, t.username if t else None, (t.remote_dir if t else "/tmp/pocketlink"))}


@router.post("/flash", status_code=202)
def flash_board(req: FlashReq):
    """Flash an Arduino/ESP-IDF build to a USB-serial board, then capture the board's own serial output."""
    try:
        return flash.start(req.build_id, req.port, req.baud, req.read_s, req.confirm)
    except flash.FlashError as e:
        raise HTTPException(e.status, e.msg)


@router.get("/flash/{fid}")
def get_flash(fid: int):
    r = db.get_record(fid, "flash")
    if not r:
        raise HTTPException(404, "flash record not found")
    return r


@router.get("/flashes")
def list_flashes(project_id: int | None = None):
    return db.list_records("flash", project_id, 50)
