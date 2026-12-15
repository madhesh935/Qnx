from __future__ import annotations

import asyncio
import os
import time

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import BaseModel

from .. import config
from ..database import db
from ..services import environment
from ..toolchains import REGISTRY
from ..utils import events, secrets as sec
from ..utils.wsauth import guard

router = APIRouter()
START = time.time()


@router.get("/health")
def health():
    return {"status": "ok", "version": config.APP_VERSION, "pid": os.getpid(), "uptime_s": round(time.time() - START, 2),
            "data_dir": str(config.DATA_DIR), "resources": str(config.RESOURCE_ROOT)}


@router.get("/environment")
def env():
    return environment.diagnostics()


@router.get("/toolchains")
def toolchains():
    return {k: v.detect() for k, v in REGISTRY.items()}


class SettingsIn(BaseModel):
    qnx_sdp_dir: str | None = None
    idf_path: str | None = None
    default_remote_dir: str | None = None
    ai_api_key: str | None = None
    ai_model: str | None = None
    local_roots: list[str] | None = None


@router.get("/settings")
def get_settings():
    return {"qnx_sdp_dir": db.get_setting("qnx_sdp_dir", ""), "idf_path": db.get_setting("idf_path", ""),
            "default_remote_dir": db.get_setting("default_remote_dir", "/tmp/pocketlink"),
            "local_roots": db.get_setting("local_roots", []), "ai_api_key_set": bool(db.get_setting("ai_api_key_enc")), "ai_model": db.get_setting("ai_model", "claude-sonnet-5-5")}


@router.put("/settings")
def put_settings(s: SettingsIn):
    for k in ("qnx_sdp_dir", "idf_path", "default_remote_dir", "ai_model"):
        v = getattr(s, k)
        if v is not None:
            if k in ("qnx_sdp_dir", "idf_path") and v and not os.path.isdir(v):
                raise HTTPException(400, f"{k}: directory does not exist: {v}")
            db.set_setting(k, v)
    if s.local_roots is not None:
        bad = [r for r in s.local_roots if not os.path.isdir(r)]
        if bad:
            raise HTTPException(400, f"not a directory: {bad[0]}")
        db.set_setting("local_roots", [os.path.realpath(r) for r in s.local_roots])
    if s.ai_api_key is not None:
        db.set_setting("ai_api_key_enc", sec.encrypt(s.ai_api_key) if s.ai_api_key else "")
    REGISTRY["qnx"]._env_cache = None
    return get_settings()


@router.websocket("/ws/events")
async def ws_events(ws: WebSocket):
    if not await guard(ws):
        return
    await ws.accept()
    q, hist = events.subscribe(asyncio.get_running_loop())
    # A receive task notices client disconnects (and server shutdown) so this handler can never hang the process.
    recv = asyncio.create_task(ws.receive_text())
    try:
        for e in hist:
            await ws.send_json(e)
        while True:
            get = asyncio.create_task(q.get())
            done, _ = await asyncio.wait({get, recv}, return_when=asyncio.FIRST_COMPLETED)
            if recv in done:
                get.cancel()
                break
            await ws.send_json(get.result())
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        recv.cancel()
        events.unsubscribe(q)
