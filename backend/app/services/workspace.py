"""Project workspaces: safe file handling, manifests and templates."""
from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

from ..config import EXAMPLES_DIR, WORKSPACE_DIR, ensure_dirs
from ..database import db
from ..utils.paths import PathError, safe_join, slugify

MANIFEST = "pocketlink.json"
MAX_READ = 2 * 1024 * 1024
HIDDEN = {".git", "__pycache__", "node_modules"}
DEFAULT_MANIFEST = {"platform": "qnx", "arch": "x86_64", "language": "c", "sources": [], "include_dirs": [], "libraries": [],
                    "cflags": ["-Wall"], "ldflags": [], "output": "app", "build_config": "debug", "target_id": None}


def project_dir(p: db.Project) -> Path:
    return WORKSPACE_DIR / p.slug


def get_project(pid: int) -> db.Project | None:
    with db.session() as s:
        p = s.get(db.Project, pid)
        if p:
            s.expunge(p)
        return p


def _public(p: db.Project) -> dict:
    d = project_dir(p)
    return {"id": p.id, "name": p.name, "slug": p.slug, "path": str(d), "created_at": p.created_at.isoformat(),
            "manifest": read_manifest(p) if d.is_dir() else None}


def list_projects() -> list[dict]:
    with db.session() as s:
        return [_public(p) for p in s.query(db.Project).order_by(db.Project.id)]


def templates() -> list[dict]:
    out = []
    root = EXAMPLES_DIR / "templates"
    if root.is_dir():
        for d in sorted(root.iterdir()):
            j = d / "template.json"
            if j.is_file():
                out.append(json.loads(j.read_text()))
    return out


def create_project(name: str, template: str | None, platform: str, arch: str) -> dict:
    ensure_dirs()
    slug = slugify(name)
    with db.session() as s:
        if s.query(db.Project).filter((db.Project.slug == slug) | (db.Project.name == name)).first():
            raise ValueError(f"a project named '{name}' already exists")
        p = db.Project(name=name, slug=slug)
        s.add(p)
        s.flush()
        s.expunge(p)
    d = project_dir(p)
    d.mkdir(parents=True, exist_ok=False)
    manifest = {**DEFAULT_MANIFEST, "name": name, "platform": platform, "arch": arch}
    if template:
        tdir = EXAMPLES_DIR / "templates" / template
        meta = json.loads((tdir / "template.json").read_text())
        for f in (tdir / "files").rglob("*"):
            if f.is_file():
                rel = str(f.relative_to(tdir / "files")).replace("__NAME__", slug)
                dest = d / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(f.read_text().replace("__NAME__", slug))
        manifest.update({k: v for k, v in meta.items() if k not in ("id", "name", "description")})
        manifest["sources"] = [x.replace("__NAME__", slug) for x in manifest.get("sources", [])]
        manifest["name"] = name
        if platform == "qnx" or template.startswith("qnx"):
            manifest["arch"] = arch
    write_manifest(p, manifest)
    return _public(p)


def delete_project(pid: int) -> bool:
    p = get_project(pid)
    if not p:
        return False
    d = project_dir(p).resolve()
    if d.parent == WORKSPACE_DIR.resolve() and d.is_dir():
        shutil.rmtree(d)
    with db.session() as s:
        row = s.get(db.Project, pid)
        if row:
            s.delete(row)
    return True


def read_manifest(p: db.Project) -> dict:
    f = project_dir(p) / MANIFEST
    if f.is_file():
        try:
            return {**DEFAULT_MANIFEST, **json.loads(f.read_text())}
        except ValueError:
            pass
    return {**DEFAULT_MANIFEST, "name": p.name}


def write_manifest(p: db.Project, m: dict) -> dict:
    from ..models.schemas import Manifest
    mm = Manifest(**{**DEFAULT_MANIFEST, **m}).model_dump()
    d = project_dir(p)
    for s_ in mm["sources"]:
        safe_join(d, s_)  # validates path stays inside the project
    for inc in mm["include_dirs"]:
        if not inc.startswith(("-", "/")):
            safe_join(d, inc)
    (d / MANIFEST).write_text(json.dumps(mm, indent=2))
    return mm


def tree(p: db.Project) -> list[dict]:
    root = project_dir(p)

    def walk(d: Path) -> list[dict]:
        items = []
        for c in sorted(d.iterdir(), key=lambda x: (x.is_file(), x.name.lower())):
            if c.name in HIDDEN or c.is_symlink():
                continue
            rel = str(c.relative_to(root)).replace("\\", "/")
            if c.is_dir():
                items.append({"name": c.name, "path": rel, "type": "dir", "children": walk(c)})
            else:
                items.append({"name": c.name, "path": rel, "type": "file", "size": c.stat().st_size})
        return items
    return walk(root)


def read_file(p: db.Project, rel: str) -> dict:
    f = safe_join(project_dir(p), rel)
    if not f.is_file():
        raise FileNotFoundError(rel)
    if f.stat().st_size > MAX_READ:
        raise ValueError("file too large to edit (>2 MiB)")
    raw = f.read_bytes()
    if b"\x00" in raw[:4096]:
        return {"path": rel, "binary": True, "content": "", "size": len(raw)}
    return {"path": rel, "binary": False, "content": raw.decode("utf-8", errors="replace"), "size": len(raw)}


def write_file(p: db.Project, rel: str, content: str) -> dict:
    if rel == MANIFEST:
        json.loads(content)  # manifest must stay valid JSON
    f = safe_join(project_dir(p), rel)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(content, encoding="utf-8")
    return {"path": rel, "size": f.stat().st_size}


def delete_file(p: db.Project, rel: str) -> None:
    f = safe_join(project_dir(p), rel)
    if rel == MANIFEST:
        raise PathError("the manifest cannot be deleted")
    if f.is_dir():
        shutil.rmtree(f)
    elif f.is_file():
        f.unlink()
    else:
        raise FileNotFoundError(rel)


def rename_file(p: db.Project, rel: str, new_rel: str) -> dict:
    a, b = safe_join(project_dir(p), rel), safe_join(project_dir(p), new_rel)
    if not a.exists():
        raise FileNotFoundError(rel)
    if b.exists():
        raise ValueError("destination already exists")
    b.parent.mkdir(parents=True, exist_ok=True)
    a.rename(b)
    m = read_manifest(p)
    if rel in m.get("sources", []):
        m["sources"] = [new_rel if x == rel else x for x in m["sources"]]
        write_manifest(p, m)
    return {"path": new_rel}


def mkdir(p: db.Project, rel: str) -> None:
    safe_join(project_dir(p), rel).mkdir(parents=True, exist_ok=True)


def source_files(p: db.Project) -> list[str]:
    root = project_dir(p)
    out = []
    for f in root.rglob("*"):
        if f.is_file() and f.suffix.lower() in (".c", ".cpp", ".cc", ".h", ".hpp", ".ino") and not any(x in f.parts for x in ("build", "migrated")) :
            out.append(str(f.relative_to(root)).replace("\\", "/"))
    return sorted(out)


def ensure_benchmark_project() -> db.Project:
    """System project holding the PocketLink benchmark sources (copied from qnx/)."""
    from ..config import QNX_SRC_DIR
    with db.session() as s:
        row = s.query(db.Project).filter_by(slug="pocketlink-benchmarks").first()
        if row:
            s.expunge(row)
            return row
    for name in ("latency_analyzer.c", "ipc_benchmark.c", "system_probe.c", "hello_qnx.c"):
        pass
    created = create_project("pocketlink-benchmarks", None, "qnx", "x86_64")
    p = get_project(created["id"])
    assert p
    d = project_dir(p)
    for name in ("latency_analyzer.c", "ipc_benchmark.c", "system_probe.c", "hello_qnx.c"):
        shutil.copy(QNX_SRC_DIR / name, d / name)
    m = read_manifest(p)
    m["sources"] = ["latency_analyzer.c"]
    write_manifest(p, m)
    return p
