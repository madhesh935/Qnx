from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

from fastapi import APIRouter, HTTPException

from ..database import db
from ..engines import capability_mapper as cm
from ..engines import compatibility, migration
from ..models.schemas import CompareReq, MigrateApply, MigrateReq, ScanReq
from ..services import ai_assist, builds, targets
from ..services import workspace as ws
from ..toolchains import REGISTRY
from ..utils.paths import PathError, safe_join

router = APIRouter()


def _prof(pid: str) -> dict:
    p = cm.get_profile(pid)
    if not p:
        raise HTTPException(404, f"unknown hardware profile {pid}")
    return p


def _proj(pid: int):
    p = ws.get_project(pid)
    if not p:
        raise HTTPException(404, "project not found")
    return p


@router.get("/hardware/profiles")
def profiles():
    return cm.list_profiles()


@router.get("/hardware/profiles/{pid}")
def profile(pid: str):
    return _prof(pid)


@router.get("/hardware/capabilities")
def capability_labels():
    return cm.CAPABILITY_LABELS


@router.post("/hardware/compare")
def compare(body: CompareReq):
    _prof(body.profile_id)
    return cm.compare(body.profile_id, body.requirements)


@router.get("/hardware/runtime/{target_id}")
def runtime(target_id: int):
    t = targets.get(target_id)
    if not t:
        raise HTTPException(404, "target not found")
    lt = t.last_test or {}
    return {"target": t.name, "tested_at": lt.get("tested_at"), "evidence": lt.get("runtime_capabilities", {}), "authenticated": lt.get("authenticated", False),
            "note": "Evidence = device nodes seen over SSH on this target. Run Device Manager > Test to refresh."}


@router.post("/scan")
def scan(req: ScanReq):
    p, prof = _proj(req.project_id), _prof(req.profile_id)
    files = req.files or ws.source_files(p)
    root = ws.project_dir(p)
    try:
        for f in files:
            safe_join(root, f)
    except PathError as e:
        raise HTTPException(400, str(e))
    rt = None
    for t in targets.list_targets():
        if t.get("profile_id") == req.profile_id and t.get("last_test", {}) and t["last_test"].get("runtime_capabilities"):
            rt = t["last_test"]["runtime_capabilities"]
            break
    rep = compatibility.scan_project(root, files, prof, req.source_platform, rt)
    rec = db.add_record("scan", rep, project_id=p.id, status="done", provenance="static-analysis")
    return {"id": rec["id"], **rep}


@router.get("/scans")
def scans(project_id: int | None = None):
    return [{"id": r["id"], "created_at": r["created_at"], "board": r["data"]["board"], "score": r["data"]["score"]["score"], "findings": len(r["data"]["findings"])}
            for r in db.list_records("scan", project_id, 30)]


@router.get("/scans/{sid}")
def scan_get(sid: int):
    r = db.get_record(sid, "scan")
    if not r:
        raise HTTPException(404, "scan not found")
    return {"id": r["id"], **r["data"]}


@router.get("/migration/rules")
def rules():
    from ..engines import rules as R
    allr = R.all_rules()
    return {"count": len(allr), "rules": [{k: r[k] for k in ("api", "platform", "kind", "category", "strategy", "replacement", "status", "requires", "explanation", "manual_review")} for r in allr]}


def _read(req: MigrateReq):
    p = _proj(req.project_id)
    try:
        f = safe_join(ws.project_dir(p), req.file)
        return p, f.read_text(errors="replace")
    except PathError as e:
        raise HTTPException(400, str(e))
    except OSError:
        raise HTTPException(404, "file not found")


@router.post("/migrate/analyze")
def migrate_analyze(req: MigrateReq):
    prof = _prof(req.profile_id)
    _, src = _read(req)
    return migration.analyze(src, req.file, req.source_platform, prof, req.tick_rate_hz)


@router.post("/migrate/apply")
def migrate_apply(req: MigrateApply):
    prof = _prof(req.profile_id)
    p, src = _read(req)
    a = migration.analyze(src, req.file, req.source_platform, prof, req.tick_rate_hz)
    r = migration.apply(src, req.file, a, req.accepted, prof)
    out = {**r, "analysis_summary": {"changes": len(a["changes"]), "unresolved": len(a["unresolved"]), "notes": a["notes"]}}
    root = ws.project_dir(p)
    if req.save != "none":
        base = Path("migrated") if req.save == "new_dir" else Path(".")
        parent = Path(req.file).parent
        written = []
        for name, text in r["files"].items():
            rel = (base / parent / name) if name != "pl_hal.h" and name != "pl_hal_posix.c" else (base / name)
            if req.save == "overwrite" and name == r["main_file"]:
                rel = parent / name
            ws.write_file(p, str(rel).replace("\\", "/"), text)
            written.append(str(rel).replace("\\", "/"))
        out["written"] = written
    rec = db.add_record("migration", {"file": req.file, "source_platform": req.source_platform, "profile_id": req.profile_id, "applied": r["applied"],
                                       "skipped": r["skipped"], "helpers": r["helpers"], "unresolved_count": r["unresolved_count"], "diff": r["diff"],
                                       "tick_rate": r["tick_rate"], "written": out.get("written", []), "ai_generated": False}, project_id=p.id, status="done", provenance="static-analysis")
    out["record_id"] = rec["id"]
    return out


@router.post("/migrate/compile")
def migrate_compile(req: MigrateApply):
    """Compile the migrated source: QCC when the QNX SDP is available, else a host syntax check (clearly labelled)."""
    prof = _prof(req.profile_id)
    p, src = _read(req)
    a = migration.analyze(src, req.file, req.source_platform, prof, req.tick_rate_hz)
    r = migration.apply(src, req.file, a, req.accepted, prof)
    arch = prof.get("qnx_arch") or "x86_64"
    import shutil
    qnx = REGISTRY["qnx"].detect()
    td = Path(tempfile.mkdtemp(prefix="pl-mig-"))
    try:
        for n, t in r["files"].items():
            (td / n).write_text(t)
        cpp = r["main_file"].endswith((".cpp", ".cc"))
        sources = [r["main_file"]] + r["hal_sources"]
        manifest = {"name": "migrated", "platform": "qnx", "arch": arch, "language": "c++" if cpp else "c", "sources": sources, "include_dirs": ["."],
                    "libraries": [], "cflags": ["-Wall"], "ldflags": [], "output": "migrated_app", "build_config": "debug"}
        if qnx["found"] and qnx["arches"].get(arch, {}).get("installed"):
            res = REGISTRY["qnx"].build(td, manifest, arch=arch)
            res["method"] = "qcc"
            res["summary"] = f"QCC build {'succeeded' if res['success'] else 'FAILED'} (exit {res.get('exit_code')})"
            res.pop("output", None)
            return res
        # Fallback: host syntax check only. NOT a QNX compile.
        gxx = shutil.which("g++" if cpp else "gcc")
        if not gxx:
            return {"method": "none", "success": False, "summary": "No QNX SDP and no host compiler available - cannot validate by compilation.",
                    "qnx_available": False}
        cmd = [gxx, "-fsyntax-only", "-Wall", "-pthread", "-I", str(td), *[str(td / s) for s in sources]]
        pr = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        from ..engines.compiler_diag import parse_diagnostics
        lines = (pr.stdout + pr.stderr).splitlines()
        return {"method": "host-syntax-check", "success": pr.returncode == 0, "exit_code": pr.returncode, "command": cmd, "output": lines,
                "diagnostics": parse_diagnostics(lines), "qnx_available": False,
                "summary": ("Host syntax check passed" if pr.returncode == 0 else "Host syntax check FAILED") + " - QCC unavailable; this is NOT a QNX compile and does not verify QNX API availability.",
                "provenance": "host-linux"}
    finally:
        shutil.rmtree(td, ignore_errors=True)


@router.post("/migrate/ai-suggest")
def ai_suggest(body: dict):
    try:
        return ai_assist.suggest(str(body.get("snippet", ""))[:4000], str(body.get("api", "")), str(body.get("explanation", "")), str(body.get("board", "")))
    except PermissionError as e:
        raise HTTPException(400, str(e))
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"AI request failed: {e}")


@router.get("/migrate/ai-status")
def ai_status():
    return {"configured": ai_assist.configured()}
