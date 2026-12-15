from __future__ import annotations

from fastapi import APIRouter, HTTPException
from fastapi.responses import PlainTextResponse, HTMLResponse

from ..database import db
from ..models.schemas import ReportReq, VlabStart
from ..services import reports, vlab

router = APIRouter()


@router.get("/vlab/status")
def vstatus():
    return vlab.status()


@router.post("/vlab/start")
def vstart(req: VlabStart):
    try:
        return vlab.start(req.arch, req.image_path, req.image_kind, req.memory_mb, req.ssh_host_port, req.extra_args)
    except FileNotFoundError as e:
        raise HTTPException(409, str(e))
    except (RuntimeError, ValueError) as e:
        raise HTTPException(400, str(e))


@router.post("/vlab/stop")
def vstop():
    return vlab.stop()


@router.post("/reports", status_code=201)
def make_report(req: ReportReq):
    r = reports.generate(req.project_id, req.title)
    return {"id": r["id"], "title": r["data"]["title"], "created_at": r["created_at"]}


@router.get("/reports")
def list_reports():
    return [{"id": r["id"], "title": r["data"]["title"], "project": r["data"].get("project"), "created_at": r["created_at"]} for r in db.list_records("report", None, 50)]


@router.get("/reports/{rid}")
def get_report(rid: int):
    r = db.get_record(rid, "report")
    if not r:
        raise HTTPException(404, "report not found")
    return {"id": r["id"], "title": r["data"]["title"], "markdown": r["data"]["markdown"], "created_at": r["created_at"]}


@router.get("/reports/{rid}/download")
def dl(rid: int, format: str = "md"):
    r = db.get_record(rid, "report")
    if not r:
        raise HTTPException(404, "report not found")
    if format == "html":
        return HTMLResponse(r["data"]["html"], headers={"Content-Disposition": f"attachment; filename=pocketlink-report-{rid}.html"})
    return PlainTextResponse(r["data"]["markdown"], headers={"Content-Disposition": f"attachment; filename=pocketlink-report-{rid}.md"})
