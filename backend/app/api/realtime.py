from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from ..database import db
from ..engines import deadline_analyzer as da
from ..models.schemas import IpcRunReq, RtAnalyzeReq, RtRunReq
from ..services import benchmarks

router = APIRouter()


@router.post("/realtime/run", status_code=202)
def rt_run(req: RtRunReq):
    try:
        return benchmarks.start("latency", req.mode, req.target_id, req.params.model_dump(), req.arch)
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.get("/realtime/runs")
def rt_runs():
    return [{"id": r["id"], "status": r["status"], "provenance": r["provenance"], "created_at": r["created_at"], "mode": r["data"].get("mode"),
             "params": r["data"].get("params"), "error": r["data"].get("error"),
             "summary": ({"p99_us": r["data"]["analysis"]["latency_us"]["p99"], "max_us": r["data"]["analysis"]["latency_us"]["max"],
                          "misses": r["data"]["analysis"]["deadline"]["misses"]} if r["data"].get("analysis") else None)}
            for r in db.list_records("rt_run", None, 50)]


@router.get("/realtime/runs/{rid}")
def rt_get(rid: int):
    r = db.get_record(rid, "rt_run")
    if not r:
        raise HTTPException(404, "run not found")
    return r


@router.post("/realtime/analyze")
def rt_analyze(req: RtAnalyzeReq):
    """Analyse a CSV produced by latency_analyzer (e.g. run manually on a target). Provenance is whatever the file's own metadata says."""
    try:
        a = da.analyze_csv(req.csv, req.period_us, req.deadline_us)
    except (ValueError, KeyError) as e:
        raise HTTPException(400, f"cannot parse measurement file: {e}")
    prov = "qnx-device-claimed" if a["meta"].get("compiled_for") == "QNX" else "not-qnx"
    rec = db.add_record("rt_run", {"mode": "imported", "params": {}, "analysis": a, "steps": [], "label": "Imported CSV - origin not verified by PocketLink"}, status="success", provenance=prov)
    return rec


class Task(BaseModel):
    name: str
    C_us: float
    T_us: float
    D_us: float | None = None
    priority: int = 0


class SchedReq(BaseModel):
    tasks: list[Task]


@router.post("/realtime/schedulability")
def schedulability(req: SchedReq):
    try:
        return da.response_time_analysis([t.model_dump() for t in req.tasks])
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.post("/ipc/run", status_code=202)
def ipc_run(req: IpcRunReq):
    try:
        return benchmarks.start("ipc", req.mode, req.target_id, req.params.model_dump())
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.get("/ipc/runs")
def ipc_runs():
    return [{"id": r["id"], "status": r["status"], "provenance": r["provenance"], "created_at": r["created_at"], "mode": r["data"].get("mode"), "params": r["data"].get("params"),
             "error": r["data"].get("error"), "summary": ({"mean_us": r["data"]["analysis"]["rtt_us"]["mean"], "p99_us": r["data"]["analysis"]["rtt_us"]["p99"]} if r["data"].get("analysis") else None)}
            for r in db.list_records("ipc_run", None, 50)]


@router.get("/ipc/runs/{rid}")
def ipc_get(rid: int):
    r = db.get_record(rid, "ipc_run")
    if not r:
        raise HTTPException(404, "run not found")
    return r
