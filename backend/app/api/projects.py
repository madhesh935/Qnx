from __future__ import annotations

from fastapi import APIRouter, HTTPException

from ..models.schemas import FileRename, FileWrite, Manifest, ProjectIn
from ..services import workspace as ws
from ..utils.paths import PathError

router = APIRouter()


def _p(pid: int):
    p = ws.get_project(pid)
    if not p:
        raise HTTPException(404, "project not found")
    return p


@router.get("/templates")
def templates():
    return ws.templates()


@router.get("/projects")
def projects():
    return ws.list_projects()


@router.post("/projects", status_code=201)
def create(body: ProjectIn):
    try:
        return ws.create_project(body.name, body.template, body.platform, body.arch)
    except (ValueError, FileNotFoundError) as e:
        raise HTTPException(400, str(e))


@router.delete("/projects/{pid}")
def delete(pid: int):
    if not ws.delete_project(pid):
        raise HTTPException(404, "project not found")
    return {"deleted": pid}


@router.get("/projects/{pid}/tree")
def tree(pid: int):
    return ws.tree(_p(pid))


@router.get("/projects/{pid}/sources")
def sources(pid: int):
    return ws.source_files(_p(pid))


@router.get("/projects/{pid}/manifest")
def get_manifest(pid: int):
    return ws.read_manifest(_p(pid))


@router.put("/projects/{pid}/manifest")
def put_manifest(pid: int, m: Manifest):
    try:
        return ws.write_manifest(_p(pid), m.model_dump())
    except PathError as e:
        raise HTTPException(400, str(e))


@router.get("/projects/{pid}/file")
def read_file(pid: int, path: str):
    try:
        return ws.read_file(_p(pid), path)
    except PathError as e:
        raise HTTPException(400, str(e))
    except FileNotFoundError:
        raise HTTPException(404, "file not found")
    except ValueError as e:
        raise HTTPException(413, str(e))


@router.put("/projects/{pid}/file")
def write_file(pid: int, body: FileWrite):
    try:
        return ws.write_file(_p(pid), body.path, body.content)
    except PathError as e:
        raise HTTPException(400, str(e))
    except ValueError as e:
        raise HTTPException(400, f"invalid content: {e}")


@router.delete("/projects/{pid}/file")
def delete_file(pid: int, path: str):
    try:
        ws.delete_file(_p(pid), path)
        return {"deleted": path}
    except PathError as e:
        raise HTTPException(400, str(e))
    except FileNotFoundError:
        raise HTTPException(404, "file not found")


@router.post("/projects/{pid}/rename")
def rename(pid: int, body: FileRename):
    try:
        return ws.rename_file(_p(pid), body.path, body.new_path)
    except PathError as e:
        raise HTTPException(400, str(e))
    except FileNotFoundError:
        raise HTTPException(404, "file not found")
    except ValueError as e:
        raise HTTPException(409, str(e))


@router.post("/projects/{pid}/mkdir")
def mkdir(pid: int, body: dict):
    try:
        ws.mkdir(_p(pid), body.get("path", ""))
        return {"created": body.get("path")}
    except PathError as e:
        raise HTTPException(400, str(e))
